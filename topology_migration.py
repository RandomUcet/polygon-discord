"""CYLAB 3.0.1 — Reversible, ID-bound community topology, ACL & onboarding migration.

Production migration engine for the existing CYLAB Discord guild (NOT a fresh installer):
- Consolidates 28 installer public channels into 17 primary public channels + 11
  non-destructive read-only archive/redirect channels (zero deletions).
- Aligns Community Manager (Moderator + event management, strictly no platform admin)
  and Moderator role permissions by mapped ID only.
- Reconciles Discord native Onboarding: removes Community / staff / ACL self-assignment
  and retargets archived channel IDs before any verification gate can be enabled.
- Audits the 94-role catalog, runtime dependencies, private channel isolation, and
  unknown/unmanaged objects.
- Enforces owner confirmation, fresh-state hash match, atomic 0o600 pre-change backup,
  readback verification, partial-failure reconciliation, and deterministic rollback.
"""
import asyncio
import hashlib
import json
import os
import tempfile
import sys
from datetime import datetime, timezone
from pathlib import Path
import discord

from core import PUBLISH, CHANNEL_KEYS, GUILD, load_install, snowflake
from community_roles import ALLOWED as PROFILE_ALLOWED, COMPACT_ALLOWED
from recognition import SOURCE_KEYS as RECOGNITION_SOURCE_KEYS
from verification_grant import GrantPolicy, VIEW as GRANT_VIEW_BIT

# Canonical 17-channel public topology (matches docs/COMMUNITY_REFORM.md & scripts/community_reform.py).
PUBLIC_LAYOUT = {
    '00 / VSTUP': ('welcome', 'rules', 'directory', 'news'),
    '01 / KOMUNITA': ('general', 'help', 'suggestions', 'lobby'),
    '02 / VZDĚLÁVÁNÍ': ('archive', 'challenges', 'brief', 'security'),
    '03 / LAB & NETWORK': ('projects', 'journal', 'labaccess', 'opportunities', 'events'),
}
KEEP = frozenset(k for group in PUBLIC_LAYOUT.values() for k in group)

# 11 non-destructive archive/redirect candidates — never deleted, history preserved read-only.
REDIRECTS = {
    'intro': 'general',
    'discussion': 'general',
    'off': 'general',
    'show': 'projects',
    'after': 'lobby',
    'talks': 'lobby',
    'development': 'projects',
    'workroom': 'lobby',
    'schools': 'opportunities',
    'cct': 'projects',
    'support': 'panel',
}

# Compact launch topology (~9–12 primary visible verified channels; entry-only welcome hidden after verification).
COMPACT_PRIMARY_LAYOUT = {
    '00 / INFO': ('rules', 'directory', 'news'),
    '01 / KOMUNITA': ('general', 'help', 'lobby'),
    '02 / VZDĚLÁVÁNÍ': ('archive', 'challenges', 'brief', 'security'),
    '03 / PROJEKTY & AKCE': ('projects', 'events'),
}
COMPACT_KEEP = frozenset(k for group in COMPACT_PRIMARY_LAYOUT.values() for k in group)
ENTRY_ONLY_KEYS = frozenset(('welcome',))
ALWAYS_ACCESSIBLE_KEYS = frozenset(('rules',))
PAUSED_BY_DEFAULT_KEYS = frozenset(('labaccess',))
SECONDARY_SERVICE_KEYS = frozenset(('suggestions', 'journal', 'opportunities'))

# Canonical 39-role physically consolidated catalog (matches installer/roles.json; zero decorative separators).
ACTIVE_ROLE_CATALOG = frozenset((
    # Governance (5)
    'Founder', 'Directorate', 'Administrator', 'Community Manager', 'Moderator',
    # Functional Teams (3)
    'Education Team', 'Events Team', 'Infrastructure',
    # Recognition (3)
    'Honorary Member', 'Mentor', 'Contributor',
    # Core profile & subscriptions (21, matches COMPACT_ALLOWED)
    *COMPACT_ALLOWED,
    # System & project ACL (7)
    'Community', 'ACL · Editorial', 'ACL · Internal', 'ACL · CYLAB', 'ACL · CYRIS', 'ACL · EXCON', 'ACL · Beta Testing',
))

# Compact, Czech-first presentation. Stable IDs and existing ACLs remain authoritative.
CHANNEL_STYLE_NAMES={
    'info':'00 / CYLAB','commons':'01 / KOMUNITA','knowledge':'02 / VZDĚLÁVÁNÍ',
    'lab':'03 / PROJEKTY A AKCE','network':'04 / PŘÍLEŽITOSTI',
    'feedback':'05 / PODPORA','welcome':'začni-zde','rules':'pravidla',
    'directory':'rozcestník','news':'oznámení','general':'komunita',
    'help':'poradna','archive':'znalostní-báze','challenges':'výzvy',
    'brief':'observatory','security':'security-radar','projects':'projekty',
    'events':'akce','opportunities':'příležitosti','lobby':'Atrium',
}
def style_plan(channel_map,state_map,channels):
    changes=[]
    for key,name in CHANNEL_STYLE_NAMES.items():
        ch=channels.get(channel_map.get(key))
        if ch is not None and ch.name!=name:
            changes.append({'key':key,'id':ch.id,'before_name':ch.name,'after_name':name,
                            'acl':_norm_overwrites(ch)})
    # The canonical ticket panel is a runtime object; do not adopt by name.
    ch=channels.get(state_map.get('panel'))
    if ch is not None and ch.name!='community-desk':
        changes.append({'key':'panel','id':ch.id,'before_name':ch.name,'after_name':'community-desk',
                        'acl':_norm_overwrites(ch)})
    return changes

def effective_bits(guild_id,role_ids,roles,overwrites,member_id=None):
    """Discord role aggregation and channel overwrite precedence (non-owner projection)."""
    bits=roles[guild_id].permissions.value
    for rid in role_ids:bits|=roles[rid].permissions.value
    if discord.Permissions(bits).administrator:return discord.Permissions.all().value
    everyone=next((x for x in overwrites if x['type']=='role' and x['id']==guild_id),None)
    if everyone:bits=(bits&~everyone['deny'])|everyone['allow']
    allow=deny=0
    for x in overwrites:
        if x['type']=='role' and x['id'] in role_ids and x['id']!=guild_id:
            allow|=x['allow'];deny|=x['deny']
    bits=(bits&~deny)|allow
    for x in overwrites:
        if x['type']=='member' and x['id']==member_id:bits=(bits&~x['deny'])|x['allow']
    return bits

def permission_projection(guild_id,role_map,channel_map,state_map,roles,channels,plan):
    """Representative role combinations, not actual member enumeration or approval."""
    if guild_id not in roles:return {'available':False,'rows':[],'findings':['missing_everyone_role']}
    from types import SimpleNamespace
    projected=dict(roles)
    for x in plan['role_changes']:
        projected[x['id']]=SimpleNamespace(permissions=discord.Permissions(x['after_mask']))
    changed={x['id']:x['after_overwrites'] for x in plan['channel_changes']}
    scenarios={'New member':(), 'Community':('Community',),'Moderator':('Community','Moderator'),
               'Community Manager':('Community','Community Manager'),'Administrator':('Community','Administrator'),
               'CYRIS project member':('Community','ACL · CYRIS')}
    rows=[];findings=[]
    view=_perm_mask(('view_channel',))
    hidden={x['id']:x['key'] for x in plan['channel_changes'] if x['kind'] in ('archive_hidden','secondary_hidden','pause_hide_open_lab')}
    # Include already-hidden endpoints too, so repeat previews cannot lose the audit.
    if plan['compact']:
        hidden.update({channel_map[k]:k for k in REDIRECTS if channel_map.get(k) in channels})
        if not plan['lab_enabled'] and channel_map.get('labaccess') in channels:hidden[channel_map['labaccess']]='labaccess'
    for label,keys in scenarios.items():
        ids={role_map[k] for k in keys if k in role_map and role_map[k] in projected}
        missing=[k for k in keys if role_map.get(k) not in projected]
        if missing:
            rows.append({'scenario':label,'available':False,'missing_roles':missing});continue
        row={'scenario':label,'available':True,'channels':{}}
        for key,cid in {**{k:channel_map.get(k) for k in sorted(KEEP|PRIVATE_KEYS|set(REDIRECTS))},'panel':state_map.get('panel')}.items():
            if cid not in channels:continue
            acl=changed.get(cid,_norm_overwrites(channels[cid]))
            before=discord.Permissions(effective_bits(guild_id,ids,roles,_norm_overwrites(channels[cid])))
            after=discord.Permissions(effective_bits(guild_id,ids,projected,acl))
            row['channels'][key]={'before_view':before.view_channel,'view':after.view_channel,
                'send':after.view_channel and after.send_messages,'connect':after.view_channel and after.connect,
                'manage_messages':after.view_channel and after.manage_messages}
            if label in ('New member','Community'):
                if cid in hidden and after.view_channel:findings.append(f'{label}:archive_visible:{key}')
                if key in ('rules','panel') and not after.view_channel:findings.append(f'{label}:support_or_rules_hidden:{key}')
                if key in PRIVATE_KEYS and after.view_channel:findings.append(f'{label}:private_visible:{key}')
        rows.append(row)
    staff_ids={role_map[k] for k in ('Founder','Directorate','Administrator','Community Manager','Moderator','Core Team','Community Staff') if k in role_map}
    for cid,key in hidden.items():
        # Preserve deliberate staff and publisher access, but flag every other allow.
        exceptions=staff_ids|{role_map[k] for k in PUBLISH.get(key,('',0,()))[2] if k in role_map}
        for ow in changed.get(cid,_norm_overwrites(channels[cid])):
            if ow['allow']&view and (ow['type']=='member' or ow['id'] not in exceptions):
                findings.append(f'archive_allow_exception:{key}:{ow["type"]}:{ow["id"]}')
    return {'available':True,'rows':rows,'findings':sorted(set(findings))}

# High-contrast, readable organizational colors on Discord dark theme (#313338).
# No dark graphite usernames, no rainbow styling, neutral (None/0) on all profile/interest roles.
ROLE_COLOR_POLICY = {
    'Founder': 0xF16521,
    'Directorate': 0xE07A4F,
    'Administrator': 0xE05252,
    'Community Manager': 0xE5A54B,
    'Moderator': 0x4FB69A,
    'Core Team': 0xD99B52,
    'Community Staff': 0x6EC4AC,
    'Education Team': 0x6AA9E8,
    'Events Team': 0x7FAFD6,
    'Honorary Member': 0xD6B97A,
    'Mentor': 0x76C7A3,
    'Contributor': 0x8FB4D9,
    'Polygon Fellow': 0xB5A6D6,
}

# Private operations, project and runtime channels: never exposed, never mixed with public/profile roles.
PRIVATE_KEYS = frozenset((
    'staff', 'staff-chat', 'modlog', 'discordupdates', 'editorial', 'staffvoice',
    'internal', 'internal-chat', 'cylab', 'cyris', 'excon', 'beta',
))
PROTECTED_RUNTIME_KEYS = frozenset((
    'panel', 'cases', 'cases_archive', 'ticketlog',
    'live', 'members', 'online',
    'voice_category', 'voice_entry', 'audit_category',
))
PRIVATE_RUNTIME_KEYS = frozenset(('cases', 'cases_archive', 'ticketlog', 'audit_category'))

# Additive forum tags to preserve discoverability of consolidated discussions.
CONSOLIDATION_TAGS = {
    'projects': ('Showcase', 'Vývoj', 'CzechCybertron'),
    'opportunities': ('Školy a spolupráce',),
}

# Governance permission policy (matches installer/roles.json & scripts/community_reform.py).
BASE_MOD = frozenset((
    'view_audit_log', 'manage_messages', 'manage_threads', 'moderate_members',
    'manage_nicknames', 'mute_members', 'deafen_members', 'move_members',
    'kick_members', 'ban_members',
))
MANAGER = BASE_MOD | frozenset(('manage_events', 'create_events'))
NEVER_MANAGER = frozenset((
    'administrator', 'manage_roles', 'manage_channels', 'manage_guild', 'manage_webhooks',
))

# Roles that must NEVER be assignable via native Discord Onboarding or self-role menus.
PROTECTED_ROLES = frozenset((
    'Founder', 'Directorate', 'Administrator', 'Community Manager', 'Moderator',
    'Core Team', 'Community Staff', 'Infrastructure', 'Engineering', 'Research',
    'Education Team', 'Events Team', 'Media & Design', 'Partnerships',
    'Partner', 'School Representative', 'Industry Representative',
    'Community', 'SYS · Linked Account',
    'ACL · CYLAB', 'ACL · CYRIS', 'ACL · EXCON', 'ACL · Beta Testing',
    'ACL · Editorial', 'ACL · Internal',
))

# Read-only archive deny bits (preserve view_channel & read_message_history so links stay intact).
ARCHIVE_TEXT_DENY = (
    'send_messages', 'send_messages_in_threads', 'create_public_threads',
    'create_private_threads', 'add_reactions',
)
ARCHIVE_VOICE_DENY = ('connect', 'speak', 'stream')

# Role catalog review hints (non-destructive audit of the 94-role installer catalog).
OVERLAPPING_SPECIALIZATIONS = {
    'Cybersecurity': ('Red Team', 'Blue Team', 'Threat Intelligence', 'OSINT', 'DFIR', 'Cryptography', 'Digital Privacy', 'GRC & Compliance'),
    'Software Development': ('Web Development', 'Game Development'),
    'Artificial Intelligence': ('Machine Learning', 'Data Science', 'Data Engineering'),
    'Hardware': ('Robotics', 'Electronics & IoT'),
    'Linux': ('System Administration', 'Virtualization', 'DevOps & Cloud', 'Homelab'),
    'Networking': ('Telecommunications',),
}
TANGENTIAL_SPECIALIZATIONS = frozenset(('Technology Law', 'Technology Policy', 'Space Technology', 'Project Management'))
DUPLICATE_SUBSCRIPTIONS = (
    ('Notify · Workshops & Talks', 'Notify · Community Events'),
)
OBSOLETE_CHANNEL_SUBSCRIPTIONS = {'Notify · CzechCybertron': 'cct'}
NOVELTY_ROLES = frozenset(('Pizza Division',))


def _perm_mask(names):
    p = discord.Permissions.none()
    for name in names:
        setattr(p, name, True)
    return p.value


def _perm_names(mask_value):
    p = discord.Permissions(int(mask_value))
    return sorted(name for name, enabled in p if enabled)


def _norm_overwrites(channel):
    """Canonical sorted list of raw overwrites: [{'id': int, 'type': 'role'|'member', 'allow': int, 'deny': int}]."""
    out = []
    raw=getattr(channel,'_overwrites',None)
    if raw is not None:
        seen=set()
        for ow in raw:
            kind='role' if ow.is_role() else 'member' if ow.is_member() else None
            if kind is None or (kind,ow.id) in seen:raise ValueError('Neplatný nebo duplicitní ACL záznam.')
            seen.add((kind,ow.id))
            out.append({'id':int(ow.id),'type':kind,'allow':int(ow.allow),'deny':int(ow.deny)})
        return sorted(out,key=lambda x:(x['type'],x['id']))
    # Explicit model/test adapters may expose PermissionOverwrite pairs.
    for target, ow in getattr(channel, 'overwrites', {}).items():
        allow, deny = ow.pair()
        kind = 'member' if isinstance(target, (discord.Member, discord.User)) or getattr(target, 'type', None) == discord.Member else 'role'
        out.append({'id': int(target.id), 'type': kind, 'allow': int(allow.value), 'deny': int(deny.value)})
    return sorted(out, key=lambda x: (x['type'], x['id']))


def _write_private(path, data, *, initial=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.topology-migration-')
    try:
        os.chmod(tmp, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        if initial:
            # Atomic create-only: never overwrite the sole rollback baseline.
            os.link(tmp,path)
        else:os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _plan_hash(plan_body):
    blob = json.dumps(plan_body, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(blob).hexdigest()


def redirect_notice(source_key, target_key, target_id):
    """Concise CYLAB redirect notice posted optionally in archived channels (never deletes history)."""
    target_ref = f'<#{target_id}>'
    reasons = {
        'intro': f'Představení i běžná konverzace nově probíhají v {target_ref}.',
        'discussion': f'Technologické diskuse se přesunuly do {target_ref}.',
        'off': f'Neformální komunitní debata probíhá v {target_ref}.',
        'show': f'Ukázky projektů a tvorby nově sdílej v {target_ref} se štítkem **Showcase**.',
        'after': f'Hlasové místnosti se sjednotily v {target_ref} a přes Dynamic Voice.',
        'talks': f'Hlasové akce a workshopy probíhají v {target_ref} a přes Dynamic Voice.',
        'development': f'Vývojové diskuse a open source se přesunuly do {target_ref} se štítkem **Vývoj**.',
        'workroom': f'Pracovní hlasové místnosti najdeš v {target_ref} a přes Dynamic Voice.',
        'schools': f'Školní spolupráce a programy nově najdeš v {target_ref} se štítkem **Školy a spolupráce**.',
        'cct': f'Veřejné informace k CzechCybertronu se přesunuly do {target_ref} se štítkem **CzechCybertron**.',
        'support': f'Soukromou podporu, hlášení a kontakt s týmem najdeš přímo v {target_ref}.',
    }
    msg = reasons.get(source_key, f'Toto téma nově pokračuje v {target_ref}.')
    return (
        f'**CYLAB · Přesměrování kanálu**\n'
        f'{msg}\n'
        f'-# Tento kanál je uzavřen pouze pro čtení. Původní zprávy a odkazy zůstávají zachovány.'
    )


def audit_role_catalog(role_map, roles, channels, catalog_path=None):
    """Non-destructive review of the 94-role installer catalog against live guild state."""
    if catalog_path is None:
        catalog_path = Path(__file__).resolve().parent / 'installer' / 'roles.json'
    catalog_rows = []
    if Path(catalog_path).is_file():
        catalog_rows = json.loads(Path(catalog_path).read_text(encoding='utf-8')).get('roles', [])

    separators = []
    legacy_names = []
    novelty = []
    tangential = []
    missing_from_guild = []
    self_assign_community = False

    for row in catalog_rows:
        name = row['name']
        if row.get('assignment') == 'never' or (name.startswith('──') and name.endswith('──')):
            separators.append({'name': name, 'id': role_map.get(name), 'action': 'review_decorative_separator'})
        if name == 'Community' and row.get('assignment') == 'self':
            self_assign_community = True
        if 'Polygon' in name:
            legacy_names.append({'name': name, 'id': role_map.get(name), 'recommended': name.replace('Polygon', 'CYLAB')})
        if name in NOVELTY_ROLES:
            novelty.append({'name': name, 'id': role_map.get(name), 'action': 'review_novelty'})
        if name in TANGENTIAL_SPECIALIZATIONS:
            tangential.append({'name': name, 'id': role_map.get(name), 'action': 'review_low_relevance'})
        rid = role_map.get(name)
        if rid is not None and rid not in roles:
            missing_from_guild.append({'name': name, 'id': rid})

    mapped_ids = set(role_map.values())
    unknown_live_roles = sorted(
        [{'id': r.id, 'name': r.name, 'managed': bool(getattr(r, 'managed', False))}
         for r in roles.values()
         if r.id not in mapped_ids
         and not getattr(r, 'is_default', lambda: False)()
         and not (getattr(r, 'position', -1) == 0 and getattr(r, 'name', '') == '@everyone')],
        key=lambda x: x['id'],
    )

    # Check profile roles for dangerous permissions or overwrites.
    profile_drift = []
    for key in sorted(PROFILE_ALLOWED | {'Community'}):
        rid = role_map.get(key)
        if rid is None:
            continue
        r = roles.get(rid)
        if r is None:
            profile_drift.append({'role': key, 'id': rid, 'issues': ['missing']})
            continue
        issues = []
        if r.permissions.value:
            issues.append('nonzero_global_permissions')
        if getattr(r, 'managed', False):
            issues.append('managed_role')
        affected = sorted(
            c.id for c in channels.values()
            if any(
                int(target.id) == rid and any(p.value for p in ow.pair())
                for target, ow in getattr(c, 'overwrites', {}).items()
            )
        )
        if affected and key != 'Community':
            issues.append('channel_overwrites')
        if issues:
            profile_drift.append({'role': key, 'id': rid, 'issues': issues, 'channel_ids': affected})

    return {
        'catalog_total': len(catalog_rows),
        'live_role_total': len(roles),
        'decorative_separators': separators,
        'overlapping_specializations': [
            {'broad': broad, 'narrow_candidates': list(narrow)}
            for broad, narrow in OVERLAPPING_SPECIALIZATIONS.items()
        ],
        'tangential_specializations': tangential,
        'duplicate_subscriptions': [list(pair) for pair in DUPLICATE_SUBSCRIPTIONS],
        'obsolete_channel_subscriptions': dict(OBSOLETE_CHANNEL_SUBSCRIPTIONS),
        'novelty_roles': novelty,
        'legacy_named_roles': legacy_names,
        'community_marked_self_in_catalog': self_assign_community,
        'profile_drift': profile_drift,
        'missing_mapped_roles': missing_from_guild,
        'unknown_live_roles': unknown_live_roles,
        'active_catalog_target_count': len(ACTIVE_ROLE_CATALOG),
        'inactive_catalog_review_count': sum(1 for row in catalog_rows if row['name'] not in ACTIVE_ROLE_CATALOG),
        'delete_count': 0,
    }


def audit_entry_and_gate_overwrites(guild_id, role_map, channel_map, state_map, channels, *, compact=False, lab_enabled=True):
    """Audit ALL role and member overwrites on entry-only and gated channels.

    Verifies that no secondary role overwrite or per-member overwrite can defeat hiding
    the verification-only entry channel (`welcome`) after verification OR bypass the
    verified `Community` gate on protected channels.
    """
    findings = []
    staff_exempt_ids = {
        role_map[k] for k in ('Founder', 'Directorate', 'Administrator', 'Community Manager', 'Moderator', 'Core Team', 'Community Staff')
        if k in role_map
    }
    community_id = role_map.get('Community')
    view_bit = _perm_mask(('view_channel',))

    # 1. Entry-only channels (`welcome`): must NOT grant view_channel via Community or non-staff/member overwrites.
    for key in sorted(ENTRY_ONLY_KEYS):
        cid = channel_map.get(key)
        ch = channels.get(cid)
        if ch is None:
            continue
        for o in _norm_overwrites(ch):
            if o['type'] == 'member' and (o['allow'] & view_bit):
                findings.append({'channel_key': key, 'channel_id': ch.id, 'target_type': 'member', 'target_id': o['id'], 'issue': 'member_overwrite_defeats_entry_hide'})
            elif o['type'] == 'role' and o['id'] not in (guild_id, community_id) and o['id'] not in staff_exempt_ids and (o['allow'] & view_bit):
                findings.append({'channel_key': key, 'channel_id': ch.id, 'target_type': 'role', 'target_id': o['id'], 'issue': 'non_staff_role_defeats_entry_hide'})

    # 2. Rules & Community Desk panel must NEVER be denied to Community or marked entry-only.
    for key, cid in (('rules', channel_map.get('rules')), ('panel', state_map.get('panel'))):
        ch = channels.get(cid)
        if ch is None or not community_id:
            continue
        for o in _norm_overwrites(ch):
            if o['type'] == 'role' and o['id'] == community_id and (o['deny'] & view_bit):
                findings.append({'channel_key': key, 'channel_id': ch.id, 'target_type': 'role', 'target_id': community_id, 'issue': 'community_denied_rules_or_support'})

    # 3. Gated verified channels + paused Open Lab: detect member or non-staff role allow bypasses.
    gated_keys = set(COMPACT_KEEP if compact else KEEP) - ALWAYS_ACCESSIBLE_KEYS - ENTRY_ONLY_KEYS
    if not lab_enabled:
        gated_keys.add('labaccess')
    for key in sorted(gated_keys):
        cid = channel_map.get(key)
        ch = channels.get(cid)
        if ch is None:
            continue
        for o in _norm_overwrites(ch):
            if o['type'] == 'member' and (o['allow'] & view_bit):
                findings.append({'channel_key': key, 'channel_id': ch.id, 'target_type': 'member', 'target_id': o['id'], 'issue': 'member_overwrite_bypasses_gate'})
            elif o['type'] == 'role' and o['id'] not in (guild_id, community_id) and o['id'] not in staff_exempt_ids and (o['allow'] & view_bit):
                findings.append({'channel_key': key, 'channel_id': ch.id, 'target_type': 'role', 'target_id': o['id'], 'issue': 'non_staff_role_bypasses_gate'})
    return findings


def build_grant_policy(guild_id, owner_id, role_map, channel_map, state_map, channels, *, compact=False, lab_enabled=True):
    """Build and validate a verification_grant.GrantPolicy matching the planned Stage 2 topology.

    - Entry-only `welcome` gets exact `(welcome_id, 0, VIEW_CHANNEL)` deny for verified Community.
    - `rules` and runtime `panel` (support) are NEVER designated entry-only.
    - Paused `labaccess` (when `lab_enabled=False`) is excluded from Community allow overwrites.
    """
    community_id = role_map.get('Community')
    if not community_id:
        raise ValueError('Chybí namapovaná role Community.')
    entry_ids = frozenset(channel_map[k] for k in ENTRY_ONLY_KEYS if k in channel_map and channel_map[k] in channels)
    if not entry_ids:
        raise ValueError('Chybí vstupní ověřovací kanál (welcome).')
    if channel_map.get('rules') in entry_ids or state_map.get('panel') in entry_ids:
        raise ValueError('Pravidla a podpora nesmí být vstupní ověřovací kanály.')

    active_set = set(COMPACT_KEEP if compact else KEEP) - ENTRY_ONLY_KEYS - ALWAYS_ACCESSIBLE_KEYS
    if not lab_enabled:
        active_set.discard('labaccess')

    acl = []
    for cid in sorted(entry_ids):
        acl.append((int(cid), 0, int(GRANT_VIEW_BIT)))
    for key in sorted(active_set):
        cid = channel_map.get(key)
        if cid and cid in channels:
            acl.append((int(cid), int(GRANT_VIEW_BIT), 0))
    policy = GrantPolicy(
        guild_id=int(guild_id),
        owner_id=int(owner_id),
        role_id=int(community_id),
        entry_channels=entry_ids,
        community_acl=tuple(acl),
    )
    policy.checked_acl()  # Fail closed against verification_grant.py invariants immediately.
    return policy


def audit_runtime_dependencies(channel_map, state_map, channels):
    """Audit every runtime subsystem dependency before moving/archiving any channel."""
    issues = []
    # 1. All 6 publisher endpoints MUST remain in KEEP.
    pub_blocked = sorted(k for k in PUBLISH if k not in KEEP or channel_map.get(k) not in channels)
    if pub_blocked:
        issues.append({'subsystem': 'publishers', 'blocking': True, 'detail': f'Missing or non-retained publisher keys: {", ".join(pub_blocked)}'})
    # 2. core.CHANNEL_KEYS must remain present (archived channels keep their IDs).
    missing_core = sorted(k for k in CHANNEL_KEYS if channel_map.get(k) not in channels)
    if missing_core:
        issues.append({'subsystem': 'core', 'blocking': True, 'detail': f'Missing mapped core channels: {", ".join(missing_core)}'})
    # 3. Starboard recognition sources: at least one active retained source (`general`), archived remain readable.
    active_recog = [k for k in RECOGNITION_SOURCE_KEYS if k in KEEP and channel_map.get(k) in channels]
    archived_recog = [k for k in RECOGNITION_SOURCE_KEYS if k in REDIRECTS and channel_map.get(k) in channels]
    # 4. Dynamic Voice, Stats, Operations, Private categories preserved untouched.
    runtime_present = sorted(k for k in PROTECTED_RUNTIME_KEYS if state_map.get(k) in channels)
    private_present = sorted(k for k in PRIVATE_KEYS if channel_map.get(k) in channels)
    return {
        'publishers_ok': not pub_blocked,
        'core_keys_ok': not missing_core,
        'recognition_active_sources': active_recog,
        'recognition_archived_readonly_sources': archived_recog,
        'protected_runtime_present': runtime_present,
        'private_channels_present': private_present,
        'issues': issues,
    }


def _audit_private_isolation(guild_id, role_map, channel_map, state_map, channels):
    """Verify private operations/project/ticket channels never leak to @everyone, Community, or self-roles."""
    findings = []
    forbidden_grant_ids = {
        role_map[k] for k in (PROFILE_ALLOWED | {'Community'})
        if k in role_map
    }
    private_targets = []
    for k in sorted(PRIVATE_KEYS):
        cid = channel_map.get(k)
        if cid in channels:
            private_targets.append((k, channels[cid]))
    for k in sorted(PRIVATE_RUNTIME_KEYS):
        cid = state_map.get(k)
        if cid in channels:
            private_targets.append((k, channels[cid]))

    for key, ch in private_targets:
        ows = {o['id']:(discord.Permissions(o['allow']),discord.Permissions(o['deny'])) for o in _norm_overwrites(ch) if o['type']=='role'}
        ev_allow, ev_deny = ows.get(guild_id, (discord.Permissions.none(), discord.Permissions.none()))
        if not ev_deny.view_channel:
            findings.append({'channel_key': key, 'channel_id': ch.id, 'issue': 'missing_everyone_view_deny'})
        if ev_allow.view_channel:
            findings.append({'channel_key': key, 'channel_id': ch.id, 'issue': 'everyone_view_allow'})
        for rid in sorted(forbidden_grant_ids):
            if rid in ows:
                r_allow, _ = ows[rid]
                if r_allow.value:
                    findings.append({'channel_key': key, 'channel_id': ch.id, 'role_id': rid, 'issue': 'public_or_profile_role_granted_private_access'})
    return findings


def _plan_onboarding(onboarding, role_map, channel_map, state_map):
    """Plan native Discord Onboarding cleanup: remove Community/protected role self-assignment and archived channels."""
    if onboarding is None:
        return {
            'available': False,
            'enabled': False,
            'community_bypass_detected': False,
            'protected_role_bypasses': [],
            'archived_channel_refs': [],
            'changes': [],
            'before': None,
            'after': None,
        }

    protected_ids = {role_map[k]: k for k in PROTECTED_ROLES if k in role_map}
    community_id = role_map.get('Community')
    redirect_id_map = {}
    for src_key, dst_key in REDIRECTS.items():
        src_id = channel_map.get(src_key)
        dst_id = state_map.get('panel') if dst_key == 'panel' else channel_map.get(dst_key)
        if src_id and dst_id:
            redirect_id_map[int(src_id)] = int(dst_id)

    def _opt_emoji_dict(o):
        """Extract exact emoji metadata from either a raw Discord dict or discord.OnboardingPromptOption."""
        if isinstance(o, dict):
            em = o.get('emoji') if isinstance(o.get('emoji'), dict) else {}
            eid = o.get('emoji_id') if o.get('emoji_id') is not None else em.get('id')
            ename = o.get('emoji_name') if o.get('emoji_name') is not None else em.get('name')
            eanim = o.get('emoji_animated') if o.get('emoji_animated') is not None else em.get('animated')
        else:
            em = getattr(o, 'emoji', None)
            eid = getattr(em, 'id', None) if em is not None else None
            ename = getattr(em, 'name', None) if em is not None else None
            eanim = getattr(em, 'animated', None) if em is not None else None
        out = {}
        if eid is not None:
            out['emoji_id'] = str(eid)
        if ename is not None:
            out['emoji_name'] = str(ename)
        if eanim is not None:
            out['emoji_animated'] = bool(eanim)
        return out

    def _serialize_onboarding(ob):
        if isinstance(ob, dict):
            return {
                'enabled': bool(ob.get('enabled', False)),
                'mode': int(ob.get('mode', 0)),
                'default_channel_ids': [int(x) for x in ob.get('default_channel_ids', ())],
                'prompts': [
                    {
                        'id': int(p['id']) if p.get('id') is not None else None,
                        'title': str(p.get('title', '')),
                        'type': int(p.get('type', 0)),
                        'single_select': bool(p.get('single_select', False)),
                        'required': bool(p.get('required', False)),
                        'in_onboarding': bool(p.get('in_onboarding', True)),
                        'options': [
                            {
                                'id': int(o['id']) if o.get('id') is not None else None,
                                'title': str(o.get('title', '')),
                                'description': o.get('description'),
                                'role_ids': [int(r) for r in o.get('role_ids', ())],
                                'channel_ids': [int(c) for c in o.get('channel_ids', ())],
                                **_opt_emoji_dict(o),
                            }
                            for o in p.get('options', ())
                        ],
                    }
                    for p in ob.get('prompts', ())
                ],
            }
        # discord.Onboarding object (discord.py 2.7.1)
        return {
            'enabled': bool(getattr(ob, 'enabled', False)),
            'mode': int(getattr(getattr(ob, 'mode', 0), 'value', getattr(ob, 'mode', 0))),
            'default_channel_ids': sorted(int(c) for c in ob.default_channel_ids),
            'prompts': [
                {
                    'id': int(p.id) if getattr(p, 'id', None) is not None else None,
                    'title': str(getattr(p, 'title', '')),
                    'type': int(getattr(getattr(p, 'type', 0), 'value', getattr(p, 'type', 0))),
                    'single_select': bool(getattr(p, 'single_select', False)),
                    'required': bool(getattr(p, 'required', False)),
                    'in_onboarding': bool(getattr(p, 'in_onboarding', True)),
                    'options': [
                        {
                            'id': int(o.id) if getattr(o, 'id', None) is not None else None,
                            'title': str(getattr(o, 'title', '')),
                            'description': getattr(o, 'description', None),
                            'role_ids': sorted(int(r) for r in o.role_ids),
                            'channel_ids': sorted(int(c) for c in o.channel_ids),
                            **_opt_emoji_dict(o),
                        }
                        for o in getattr(p, 'options', ())
                    ],
                }
                for p in getattr(ob, 'prompts', ())
            ],
        }

    before = _serialize_onboarding(onboarding)
    protected_bypasses = []
    archived_refs = []
    changes = []

    # Remap default channels (preserve order, deduplicate, remove archived).
    new_defaults = []
    for cid in before['default_channel_ids']:
        mapped_cid = redirect_id_map.get(cid, cid)
        if mapped_cid != cid:
            archived_refs.append({'location': 'default_channel_ids', 'old_channel_id': cid, 'new_channel_id': mapped_cid})
        if mapped_cid not in new_defaults:
            new_defaults.append(mapped_cid)
    if new_defaults != before['default_channel_ids']:
        changes.append({'kind': 'default_channels', 'before': before['default_channel_ids'], 'after': new_defaults})

    new_prompts = []
    for p in before['prompts']:
        new_opts = []
        for o in p['options']:
            bad_roles = [rid for rid in o['role_ids'] if rid in protected_ids]
            for rid in bad_roles:
                protected_bypasses.append({
                    'prompt': p['title'],
                    'option': o['title'],
                    'role_id': rid,
                    'role_name': protected_ids[rid],
                })
            clean_roles = [rid for rid in o['role_ids'] if rid not in protected_ids]
            clean_channels = []
            for cid in o['channel_ids']:
                mapped_cid = redirect_id_map.get(cid, cid)
                if mapped_cid != cid:
                    archived_refs.append({'location': f"prompt:{p['title']}/{o['title']}", 'old_channel_id': cid, 'new_channel_id': mapped_cid})
                if mapped_cid not in clean_channels:
                    clean_channels.append(mapped_cid)
            # If removing protected roles leaves an option with zero roles AND zero channels, drop that option cleanly.
            if bad_roles and not clean_roles and not clean_channels:
                changes.append({'kind': 'remove_option', 'prompt': p['title'], 'option': o['title'], 'removed_roles': [protected_ids[r] for r in bad_roles]})
                continue
            if clean_roles != o['role_ids'] or clean_channels != o['channel_ids']:
                changes.append({
                    'kind': 'update_option',
                    'prompt': p['title'],
                    'option': o['title'],
                    'before_roles': o['role_ids'],
                    'after_roles': clean_roles,
                    'before_channels': o['channel_ids'],
                    'after_channels': clean_channels,
                })
            new_opts.append({**o, 'role_ids': clean_roles, 'channel_ids': clean_channels})
        if new_opts:
            new_prompts.append({**p, 'options': new_opts})
        else:
            changes.append({'kind': 'drop_empty_prompt', 'prompt': p['title']})

    after = {
        'enabled': before['enabled'],
        'mode': before['mode'],
        'default_channel_ids': new_defaults,
        'prompts': new_prompts,
    }
    community_bypass = any(x['role_id'] == community_id for x in protected_bypasses) if community_id else False
    return {
        'available': True,
        'enabled': before['enabled'],
        'community_bypass_detected': community_bypass,
        'protected_role_bypasses': protected_bypasses,
        'archived_channel_refs': archived_refs,
        'changes': changes,
        'before': before,
        'after': after,
    }


def plan_migration(
    guild_id,
    bot_top_position,
    role_map,
    channel_map,
    state_map,
    roles,
    channels,
    onboarding=None,
    *,
    stage='stage1',
    existing_members_reviewed=False,
    catalog_path=None,
    lab_enabled=True,
    compact=False,
    hide_secondary=False,
    include_role_colors=False,
    include_channel_style=False,
    owner_id=None,
):
    """Build a deterministic, reversible before/after migration plan from live guild snapshots.

    Stages:
    - 'stage1' (default, safe): governance role alignment (Manager > Moderator, no admin escalation),
      non-destructive read-only archive + additive forum tags, native onboarding cleanup
      (removes Community self-assignment & archived channel IDs), optional Open Lab pause/hide
      (`lab_enabled=False`), optional compact secondary collapse (`compact=True`), and optional
      readable organizational role color alignment (`include_role_colors=True`). Zero lockout.
    - 'stage2' (verification gate preview): includes stage1 plus verified-Community ACL gating on
      non-entry active channels AND entry-only hide `(welcome, 0, VIEW_CHANNEL)` matching
      `verification_grant.GrantPolicy`; HARD-BLOCKED until onboarding Community bypass is removed,
      entry/gate overwrite audit passes, AND `existing_members_reviewed=True`.
    """
    if stage not in ('stage1', 'stage2'):
        raise ValueError('Neplatná fáze migrace (povoleno: stage1, stage2).')

    blockers = []
    warnings = []
    role_changes = []
    role_color_changes = []
    channel_changes = []
    tag_changes = []

    # 1. Runtime dependencies & private channel isolation audit.
    runtime_audit = audit_runtime_dependencies(channel_map, state_map, channels)
    for item in runtime_audit['issues']:
        if item['blocking']:
            blockers.append(f"runtime:{item['subsystem']}: {item['detail']}")

    private_findings = _audit_private_isolation(guild_id, role_map, channel_map, state_map, channels)
    for pf in private_findings:
        blockers.append(f"private_isolation:{pf['channel_key']} ({pf['issue']})")

    # 2. 94-role catalog audit.
    role_catalog_audit = audit_role_catalog(role_map, roles, channels, catalog_path=catalog_path)
    if role_catalog_audit['profile_drift']:
        for pd in role_catalog_audit['profile_drift']:
            if 'nonzero_global_permissions' in pd['issues'] or 'managed_role' in pd['issues']:
                blockers.append(f"profile_role_escalation:{pd['role']} ({','.join(pd['issues'])})")
            else:
                warnings.append(f"profile_role_drift:{pd['role']} ({','.join(pd['issues'])})")

    # 3. Governance role permission diff (Community Manager & Moderator only; never Administrator).
    ranks = {}
    for key in ('Administrator', 'Community Manager', 'Moderator'):
        rid = role_map.get(key)
        r = roles.get(rid)
        if r is None:
            blockers.append(f'missing_governance_role:{key}')
            continue
        ranks[key] = r.position
    hierarchy_ok = (
        all(k in ranks for k in ('Administrator', 'Community Manager', 'Moderator'))
        and ranks['Administrator'] > ranks['Community Manager'] > ranks['Moderator']
    )
    if not hierarchy_ok:
        blockers.append('governance_hierarchy_order: vyžadováno Administrator > Community Manager > Moderator')

    for key, desired in (('Community Manager', MANAGER), ('Moderator', BASE_MOD)):
        rid = role_map.get(key)
        r = roles.get(rid)
        if r is None:
            continue
        if getattr(r, 'managed', False):
            blockers.append(f'managed_governance_role:{key}')
            continue
        current = set(_perm_names(r.permissions.value))
        # Always forbid escalation into NEVER_MANAGER bits.
        if desired & NEVER_MANAGER:
            raise AssertionError('Forbidden governance permission in target policy')
        target_mask = _perm_mask(desired)
        if r.permissions.value != target_mask:
            if r.position >= bot_top_position:
                blockers.append(f'role_above_bot:{key}')
            else:
                role_changes.append({
                    'role': key,
                    'id': r.id,
                    'before_mask': int(r.permissions.value),
                    'after_mask': int(target_mask),
                    'add': sorted(desired - current),
                    'remove': sorted(current - desired),
                    'forbidden_removed': sorted(current & NEVER_MANAGER),
                })

    # 3b. Optional reversible organizational role color alignment (high-contrast org colors, neutral profile roles).
    if include_role_colors:
        for rname, rid in sorted(role_map.items()):
            r = roles.get(rid)
            if r is None or getattr(r, 'managed', False):
                continue
            desired_color = ROLE_COLOR_POLICY.get(rname, 0)
            current_color = int(getattr(getattr(r, 'color', None), 'value', getattr(r, 'color', 0)) or 0)
            if current_color != desired_color:
                if r.position >= bot_top_position:
                    warnings.append(f'role_color_above_bot:{rname}')
                else:
                    role_color_changes.append({
                        'role': rname,
                        'id': r.id,
                        'before_color': current_color,
                        'after_color': desired_color,
                    })

    # 4. Native Discord Onboarding audit & cleanup plan.
    onboarding_plan = _plan_onboarding(onboarding, role_map, channel_map, state_map)
    if not onboarding_plan['available']:
        blockers.append('native_onboarding_unavailable')

    # 5. Channel consolidation (11 archive/redirect channels -> read-only, preserve history, never delete).
    mapped_public_summary = []
    for section, keys in PUBLIC_LAYOUT.items():
        for key in keys:
            cid = channel_map.get(key)
            c = channels.get(cid)
            mapped_public_summary.append({
                'key': key, 'id': cid, 'section': section,
                'name': getattr(c, 'name', None), 'status': 'keep' if c else 'missing',
            })

    for src_key, dst_key in REDIRECTS.items():
        cid = channel_map.get(src_key)
        src = channels.get(cid)
        tid = state_map.get('panel') if dst_key == 'panel' else channel_map.get(dst_key)
        dst = channels.get(tid)
        if not src or not dst:
            blockers.append(f'missing_redirect_endpoint:{src_key}->{dst_key}')
            mapped_public_summary.append({
                'key': src_key, 'id': cid, 'name': getattr(src, 'name', None),
                'target_key': dst_key, 'target_id': tid, 'status': 'blocked_missing_endpoint',
            })
            continue
        mapped_public_summary.append({
            'key': src_key, 'id': cid, 'name': getattr(src, 'name', None),
            'target_key': dst_key, 'target_id': tid, 'status': 'archive_candidate',
        })
        is_voice = isinstance(src, discord.VoiceChannel) or getattr(src, 'type', None) == discord.ChannelType.voice
        deny_bits = ARCHIVE_VOICE_DENY if is_voice else ARCHIVE_TEXT_DENY
        deny_mask = _perm_mask(deny_bits)
        view_bit = _perm_mask(('view_channel',))
        before_ows = _norm_overwrites(src)
        after_map = {(o['type'], o['id']): dict(o) for o in before_ows}
        ev = after_map.get(('role', guild_id), {'id': guild_id, 'type': 'role', 'allow': 0, 'deny': 0})
        if compact:
            # Compact mode ACTUALLY hides obsolete channels from ordinary members (never deleting IDs or history).
            full_deny = deny_mask | view_bit
            after_map[('role', guild_id)] = {
                'id': guild_id, 'type': 'role',
                'allow': ev['allow'] & ~full_deny,
                'deny': ev['deny'] | full_deny,
            }
            cid_comm = role_map.get('Community')
            if cid_comm and ('role', cid_comm) in after_map:
                cm = after_map[('role', cid_comm)]
                cm['allow'] = cm['allow'] & ~view_bit
                if cm['allow'] == 0 and cm['deny'] == 0:
                    del after_map[('role', cid_comm)]
            change_kind = 'archive_hidden'
        else:
            # Legacy non-compact mode: read-only while preserving view & read_message_history.
            after_map[('role', guild_id)] = {
                'id': guild_id, 'type': 'role',
                'allow': ev['allow'] & ~deny_mask,
                'deny': ev['deny'] | deny_mask,
            }
            change_kind = 'archive_readonly'
        after_ows = sorted(after_map.values(), key=lambda x: (x['type'], x['id']))
        if after_ows != before_ows:
            channel_changes.append({
                'kind': change_kind,
                'key': src_key,
                'id': src.id,
                'name': getattr(src, 'name', ''),
                'target_key': dst_key,
                'target_id': dst.id,
                'before_overwrites': before_ows,
                'after_overwrites': after_ows,
                'redirect_notice': redirect_notice(src_key, dst_key, dst.id),
            })

    # 5a2. Optional compact hiding of secondary service endpoints (suggestions, journal, opportunities) without deleting IDs/webhooks.
    if compact and hide_secondary:
        view_bit = _perm_mask(('view_channel',))
        cid_comm = role_map.get('Community')
        for skey in sorted(SECONDARY_SERVICE_KEYS):
            scid = channel_map.get(skey)
            sch = channels.get(scid)
            if sch is None:
                continue
            before_ows = _norm_overwrites(sch)
            after_map = {(o['type'], o['id']): dict(o) for o in before_ows}
            ev = after_map.get(('role', guild_id), {'id': guild_id, 'type': 'role', 'allow': 0, 'deny': 0})
            after_map[('role', guild_id)] = {
                'id': guild_id, 'type': 'role',
                'allow': ev['allow'] & ~view_bit,
                'deny': ev['deny'] | view_bit,
            }
            if cid_comm and ('role', cid_comm) in after_map:
                cm = after_map[('role', cid_comm)]
                cm['allow'] = cm['allow'] & ~view_bit
                if cm['allow'] == 0 and cm['deny'] == 0:
                    del after_map[('role', cid_comm)]
            after_ows = sorted(after_map.values(), key=lambda x: (x['type'], x['id']))
            if after_ows != before_ows:
                channel_changes.append({
                    'kind': 'secondary_hidden',
                    'key': skey,
                    'id': sch.id,
                    'name': getattr(sch, 'name', ''),
                    'before_overwrites': before_ows,
                    'after_overwrites': after_ows,
                })

    # 5b. Open Lab service pause/hide when lab_enabled=False (never deletes channel, webhook or history).
    if not lab_enabled:
        lab_cid = channel_map.get('labaccess')
        lab_ch = channels.get(lab_cid)
        if lab_ch is not None:
            view_bit = _perm_mask(('view_channel',))
            before_ows = _norm_overwrites(lab_ch)
            after_map = {(o['type'], o['id']): dict(o) for o in before_ows}
            ev = after_map.get(('role', guild_id), {'id': guild_id, 'type': 'role', 'allow': 0, 'deny': 0})
            after_map[('role', guild_id)] = {
                'id': guild_id, 'type': 'role',
                'allow': ev['allow'] & ~view_bit,
                'deny': ev['deny'] | view_bit,
            }
            cid_comm = role_map.get('Community')
            if cid_comm and ('role', cid_comm) in after_map:
                cm = after_map[('role', cid_comm)]
                cm['allow'] = cm['allow'] & ~view_bit
                if cm['allow'] == 0 and cm['deny'] == 0:
                    del after_map[('role', cid_comm)]
            after_ows = sorted(after_map.values(), key=lambda x: (x['type'], x['id']))
            if after_ows != before_ows:
                channel_changes.append({
                    'kind': 'pause_hide_open_lab',
                    'key': 'labaccess',
                    'id': lab_ch.id,
                    'name': getattr(lab_ch, 'name', ''),
                    'before_overwrites': before_ows,
                    'after_overwrites': after_ows,
                })

    # Additive forum tags for consolidated forums.
    for key, wanted in CONSOLIDATION_TAGS.items():
        cid = channel_map.get(key)
        ch = channels.get(cid)
        if not (isinstance(ch, discord.ForumChannel) or getattr(ch, 'type', None) == discord.ChannelType.forum):
            continue
        existing = {t.name.casefold() for t in getattr(ch, 'available_tags', ())}
        missing = [t for t in wanted if t.casefold() not in existing]
        if missing and len(getattr(ch, 'available_tags', ())) + len(missing) <= 20:
            tag_changes.append({
                'id': ch.id,
                'key': key,
                'name': ch.name,
                'existing_tags': [t.name for t in ch.available_tags],
                'add_tags': missing,
            })

    # 6. Optional Stage 2: Verification gate ACL preview (STRICTLY BLOCKED unless safe!).
    entry_overwrite_findings = audit_entry_and_gate_overwrites(
        guild_id, role_map, channel_map, state_map, channels, compact=compact, lab_enabled=lab_enabled,
    )
    stage2_gate_blockers = []
    if not onboarding_plan['available']:
        stage2_gate_blockers.append('native_onboarding_unavailable')
    if onboarding_plan['community_bypass_detected'] or onboarding_plan['protected_role_bypasses']:
        stage2_gate_blockers.append('native_onboarding_self_assigns_community_or_protected_role')
    if not existing_members_reviewed:
        stage2_gate_blockers.append('existing_members_migration_not_confirmed')
    community_id = role_map.get('Community')
    if not community_id or community_id not in roles:
        stage2_gate_blockers.append('missing_community_role')
    for ef in entry_overwrite_findings:
        stage2_gate_blockers.append(f"overwrite_conflict:{ef['channel_key']}:{ef['issue']}")

    grant_policy_preview = None
    if community_id and community_id in roles and channel_map.get('welcome') in channels:
        try:
            gp = build_grant_policy(
                guild_id, owner_id or guild_id, role_map, channel_map, state_map, channels,
                compact=compact, lab_enabled=lab_enabled,
            )
            grant_policy_preview = {
                'role_id': gp.role_id,
                'entry_channels': sorted(gp.entry_channels),
                'community_acl_count': len(gp.community_acl),
                'community_acl': [list(x) for x in gp.community_acl],
            }
        except ValueError as exc:
            stage2_gate_blockers.append(f'grant_policy_invalid:{exc}')

    if stage == 'stage2':
        blockers.extend(stage2_gate_blockers)
        if not stage2_gate_blockers:
            view_bit = _perm_mask(('view_channel',))
            # 6a. Hide verification-only entry (`welcome`) once Community is granted: exact (welcome_id, 0, VIEW_CHANNEL).
            for key in sorted(ENTRY_ONLY_KEYS):
                cid = channel_map.get(key)
                ch = channels.get(cid)
                if ch is None:
                    continue
                before_ows = _norm_overwrites(ch)
                after_map = {(o['type'], o['id']): dict(o) for o in before_ows}
                after_map[('role', community_id)] = {
                    'id': community_id, 'type': 'role', 'allow': 0, 'deny': view_bit,
                }
                after_ows = sorted(after_map.values(), key=lambda x: (x['type'], x['id']))
                if after_ows != before_ows:
                    channel_changes.append({
                        'kind': 'entry_only_hide_verified',
                        'key': key,
                        'id': ch.id,
                        'name': getattr(ch, 'name', ''),
                        'before_overwrites': before_ows,
                        'after_overwrites': after_ows,
                    })
            # 6b. Verified active channels require Community role; rules & panel stay always accessible; paused labaccess stays hidden.
            active_gated = set(COMPACT_KEEP if compact else KEEP) - ENTRY_ONLY_KEYS - ALWAYS_ACCESSIBLE_KEYS
            if not lab_enabled:
                active_gated.discard('labaccess')
            for key in sorted(active_gated):
                cid = channel_map.get(key)
                ch = channels.get(cid)
                if ch is None:
                    continue
                before_ows = _norm_overwrites(ch)
                after_map = {(o['type'], o['id']): dict(o) for o in before_ows}
                ev = after_map.get(('role', guild_id), {'id': guild_id, 'type': 'role', 'allow': 0, 'deny': 0})
                after_map[('role', guild_id)] = {
                    'id': guild_id, 'type': 'role',
                    'allow': ev['allow'] & ~view_bit,
                    'deny': ev['deny'] | view_bit,
                }
                cm = after_map.get(('role', community_id), {'id': community_id, 'type': 'role', 'allow': 0, 'deny': 0})
                after_map[('role', community_id)] = {
                    'id': community_id, 'type': 'role',
                    'allow': cm['allow'] | view_bit,
                    'deny': cm['deny'] & ~view_bit,
                }
                after_ows = sorted(after_map.values(), key=lambda x: (x['type'], x['id']))
                if after_ows != before_ows:
                    channel_changes.append({
                        'kind': 'verification_gate_acl',
                        'key': key,
                        'id': ch.id,
                        'name': getattr(ch, 'name', ''),
                        'before_overwrites': before_ows,
                        'after_overwrites': after_ows,
                    })

    protected_ids = set(channel_map.values()) | {v for k, v in state_map.items() if k in PROTECTED_RUNTIME_KEYS}
    unmanaged_channel_ids = sorted(cid for cid in channels if cid not in protected_ids)

    style_changes=style_plan(channel_map,state_map,channels) if include_channel_style else []
    plan_core = {
        'guild': guild_id,
        'stage': stage,
        'compact': bool(compact),
        'lab_enabled': bool(lab_enabled),
        'role_changes': role_changes,
        'role_color_changes': role_color_changes,
        'channel_changes': channel_changes,
        'tag_changes': tag_changes,
        'onboarding_changes': onboarding_plan['changes'],
        'onboarding_before':onboarding_plan['before'],'onboarding_after':onboarding_plan['after'],
        'style_changes':style_changes,
    }
    plan_hash = _plan_hash(plan_core)
    changes_count = (
        len(role_changes) + len(role_color_changes) + len(channel_changes) + len(tag_changes) + len(onboarding_plan['changes']) + len(style_changes)
    )

    return {
        'guild': guild_id,
        'stage': stage,
        'compact': bool(compact),
        'lab_enabled': bool(lab_enabled),
        'plan_hash': plan_hash,
        'status': 'blocked' if blockers else ('already_current' if changes_count == 0 else 'ready'),
        'changes_count': changes_count,
        'delete_count': 0,
        'hierarchy_position_ok': hierarchy_ok,
        'blockers': blockers,
        'warnings': warnings,
        'stage2_gate_ready': not stage2_gate_blockers,
        'stage2_gate_blockers': stage2_gate_blockers,
        'grant_policy_preview': grant_policy_preview,
        'entry_overwrite_findings': entry_overwrite_findings,
        'role_changes': role_changes,
        'role_color_changes': role_color_changes,
        'channel_changes': channel_changes,
        'tag_changes': tag_changes,
        'style_changes':style_changes,
        'onboarding': onboarding_plan,
        'channels_summary': {
            'keep_count': len(KEEP),
            'compact_primary_count': len(COMPACT_KEEP),
            'redirect_count': len(REDIRECTS),
            'entry_only_keys': sorted(ENTRY_ONLY_KEYS),
            'paused_keys': sorted(PAUSED_BY_DEFAULT_KEYS) if not lab_enabled else [],
            'secondary_service_keys': sorted(SECONDARY_SERVICE_KEYS),
            'mapped_public': mapped_public_summary,
            'unmanaged_channel_ids': unmanaged_channel_ids,
            'protected_private_keys': sorted(PRIVATE_KEYS),
            'delete_count': 0,
        },
        'runtime_audit': runtime_audit,
        'private_isolation_findings': private_findings,
        'role_catalog_audit': role_catalog_audit,
    }


def presentation_plan(plan, guild_id, role_map, channel_map, state_map, roles, channels):
    """Production-safe scope: only reversible role permissions/colors, names and archive ACLs.
    Never mutate onboarding, forum tags, verification, role membership, or category parents.
    """
    import copy
    p=copy.deepcopy(plan)
    if p['stage']!='stage1' or not p['compact']:
        raise ValueError('Prezentace vyžaduje kompaktní fázi 1.')
    p['presentation_only']=True
    p['deferred_tags']=p['tag_changes']
    p['tag_changes']=[]
    ob=p['onboarding']
    hidden={channel_map[k] for k in REDIRECTS if k in channel_map}
    if not p['lab_enabled'] and 'labaccess' in channel_map:hidden.add(channel_map['labaccess'])
    hidden.update(x['id'] for x in p['channel_changes'] if x['kind']=='secondary_hidden')
    if ob['available'] and ob['before']['enabled']:
        before=ob['before']
        refs=set(before['default_channel_ids'])
        for prompt in before['prompts']:
            for opt in prompt['options']:refs.update(opt['channel_ids'])
        if refs&hidden:p['blockers'].append('active_onboarding_references_hidden_channels')
        if any(x['role_name']!='Community' for x in ob['protected_role_bypasses']):
            p['blockers'].append('active_onboarding_privileged_role_bypass')
    # Preserve the actual Moderator's existing pin/slowmode capabilities, and
    # inherit those same specific capabilities in Community Manager.
    optional=_perm_mask(('pin_messages','bypass_slowmode'))
    moderator=roles.get(role_map.get('Moderator'))
    keep=(moderator.permissions.value&optional) if moderator else 0
    by_role={x['role']:x for x in p['role_changes']}
    revised=[]
    for name in ('Community Manager','Moderator'):
        role=roles.get(role_map.get(name))
        if role is None:continue
        desired=_perm_mask(MANAGER if name=='Community Manager' else BASE_MOD)|keep
        before=role.permissions.value
        if before==desired:continue
        if name not in by_role:
            # Base plan did not check a newly-required edit's hierarchy.
            p['blockers'].append('additional_role_edit_requires_review:'+name)
            continue
        row=by_role[name]
        row.update(after_mask=desired,add=sorted(set(_perm_names(desired))-set(_perm_names(before))),
                   remove=sorted(set(_perm_names(before))-set(_perm_names(desired))))
        revised.append(row)
    p['role_changes']=revised
    p['deferred_onboarding']=ob['changes']
    ob['changes']=[];ob['after']=ob['before']
    projection=permission_projection(guild_id,role_map,channel_map,state_map,roles,channels,p)
    if not projection['available'] or any(not row['available'] for row in projection['rows']) or projection['findings']:
        p['blockers'].append('presentation_permission_projection_requires_review')
    if any(x['kind'] not in ('archive_hidden','secondary_hidden','pause_hide_open_lab') for x in p['channel_changes']):
        p['blockers'].append('unexpected_acl_operation')
    p['changes_count']=sum(len(p[k]) for k in ('role_changes','role_color_changes','channel_changes','style_changes'))
    p['status']='blocked' if p['blockers'] else 'ready' if p['changes_count'] else 'already_current'
    p['plan_hash']=_plan_hash({'scope':'presentation-v1','guild':guild_id,'original_plan':plan['plan_hash'],
        'roles':p['role_changes'],'colors':p['role_color_changes'],'channels':p['channel_changes'],'names':p['style_changes']})
    return p


def _build_discord_overwrites(guild, raw_list, roles, guild_id):
    out = {}
    for item in raw_list:
        tid = int(item['id'])
        if item['type'] == 'role':
            target = roles.get(tid, discord.Object(id=tid, type=discord.Role))
        else:
            target = discord.Object(id=tid, type=discord.Member)
        ow = discord.PermissionOverwrite.from_pair(
            discord.Permissions(int(item['allow'])),
            discord.Permissions(int(item['deny'])),
        )
        out[target] = ow
    return out


def onboarding_wire_payload(state_dict):
    """Build exact Discord PUT /guilds/{id}/onboarding payload preserving prompt IDs, option IDs and emojis.

    discord.py 2.7.1 Guild.edit_onboarding() drops option IDs and overwrites prompt IDs with 0..N;
    this wire payload preserves exact snowflakes and emoji metadata via HTTPClient.edit_guild_onboarding().
    """
    prompts_wire = []
    for p in state_dict['prompts']:
        opts_wire = []
        for o in p['options']:
            opt_payload = {
                'title': str(o['title']),
                'description': o.get('description'),
                'channel_ids': [str(int(c)) for c in o.get('channel_ids', ())],
                'role_ids': [str(int(r)) for r in o.get('role_ids', ())],
            }
            if o.get('id') is not None:
                opt_payload['id'] = str(int(o['id']))
            if o.get('emoji_id') is not None:
                opt_payload['emoji_id'] = str(o['emoji_id'])
            if o.get('emoji_name') is not None:
                opt_payload['emoji_name'] = str(o['emoji_name'])
            if o.get('emoji_animated') is not None:
                opt_payload['emoji_animated'] = bool(o['emoji_animated'])
            opts_wire.append(opt_payload)
        p_payload = {
            'title': str(p['title']),
            'type': int(p.get('type', 0)),
            'single_select': bool(p.get('single_select', False)),
            'required': bool(p.get('required', False)),
            'in_onboarding': bool(p.get('in_onboarding', True)),
            'options': opts_wire,
        }
        if p.get('id') is not None:
            p_payload['id'] = str(int(p['id']))
        prompts_wire.append(p_payload)
    return {
        'enabled': bool(state_dict['enabled']),
        'mode': int(state_dict['mode']),
        'default_channel_ids': [str(int(c)) for c in state_dict['default_channel_ids']],
        'prompts': prompts_wire,
    }


def _has_exact_onboarding_writer(guild):
    if callable(getattr(guild, 'edit_onboarding_exact', None)):
        return True
    http = getattr(getattr(guild, '_state', None), 'http', None)
    return callable(getattr(http, 'edit_guild_onboarding', None))


async def _fetch_onboarding_safe(guild, *, timeout=15):
    """Fetch native onboarding preserving raw IDs and emoji metadata (discord.py 2.7.1)."""
    # Prefer raw REST wire JSON from discord.py HTTPClient so exact option IDs & emoji fields survive.
    http = getattr(getattr(guild, '_state', None), 'http', None)
    raw_fn = getattr(http, 'get_guild_onboarding', None)
    if callable(raw_fn):
        try:
            data = await asyncio.wait_for(raw_fn(guild.id), timeout=timeout)
            if isinstance(data, dict) and {'enabled', 'mode', 'default_channel_ids', 'prompts'} <= data.keys():
                if 'guild_id' in data and int(data['guild_id']) != int(guild.id):
                    return None
                return data
        except (discord.HTTPException, asyncio.TimeoutError, AttributeError, TypeError, ValueError):
            return None
    # Fallback to discord.Guild.onboarding() (real discord.py >=2.6 or test double).
    fn = getattr(guild, 'onboarding', None)
    if not callable(fn):
        return None
    try:
        result = await asyncio.wait_for(fn(), timeout=timeout)
        if isinstance(result, dict):
            return result if {'enabled', 'mode', 'default_channel_ids', 'prompts'} <= result.keys() else None
        if result is None or result.guild.id != guild.id:
            return None
        return result
    except (discord.HTTPException, asyncio.TimeoutError, AttributeError, TypeError):
        return None


async def _edit_onboarding(guild, state_dict, reason):
    """Exact ID- and emoji-preserving native onboarding writer for discord.py 2.7.1.

    Uses injected `guild.edit_onboarding_exact` (tests) or `guild._state.http.edit_guild_onboarding`
    sending exact string snowflakes and emoji metadata via PUT /guilds/{id}/onboarding.
    NEVER calls `Guild.edit_onboarding()` which strips option IDs and recreates prompts.
    """
    fn = getattr(guild, 'edit_onboarding_exact', None)
    if callable(fn):
        await asyncio.wait_for(fn(
            enabled=state_dict['enabled'],
            mode=state_dict['mode'],
            default_channels=[discord.Object(id=cid) for cid in state_dict['default_channel_ids']],
            prompts=state_dict['prompts'],
            reason=reason,
        ), timeout=20)
        return
    http = getattr(getattr(guild, '_state', None), 'http', None)
    raw_edit = getattr(http, 'edit_guild_onboarding', None)
    if not callable(raw_edit):
        raise RuntimeError('Chybí ověřený adaptér zachovávající ID a metadata onboardingu.')
    wire = onboarding_wire_payload(state_dict)
    await asyncio.wait_for(raw_edit(
        guild.id,
        prompts=wire['prompts'],
        default_channel_ids=wire['default_channel_ids'],
        enabled=wire['enabled'],
        mode=wire['mode'],
        reason=reason,
    ), timeout=20)


# Let discord.py obey route/global rate limits. A timed-out write is still
# ambiguous; stop and read back, never blindly retry a mutation.
MIGRATION_READ_TIMEOUT=90
MIGRATION_WRITE_TIMEOUT=660

def validate_presentation_resume(original,plan,roles,channels,expected_hash):
    """Continue only original not-yet-applied operations, never expand scope."""
    if (original.get('version')!=2 or original.get('presentation_only') is not True
        or original.get('guild')!=plan['guild'] or original.get('stage')!='stage1'
        or original.get('compact') is not True or original.get('lab_enabled')!=plan['lab_enabled']
        or original.get('plan_hash')!=expected_hash or original.get('onboarding') or original.get('tags')
        or not plan.get('presentation_only')):
        raise ValueError('Původní záloha nebo schválený hash neodpovídají omezené migraci.')
    pending={}
    after_acls={x['id']:x['after_overwrites'] for x in original['channels']}
    before_acls={x['id']:x['before_overwrites'] for x in original['channels']}
    for old_key,new_key in (('roles','role_changes'),('role_colors','role_color_changes'),
                            ('channels','channel_changes'),('style','style_changes')):
        remaining=[]
        seen=set()
        for row in original[old_key]:
            rid=row['id']
            if rid in seen:raise ValueError('Duplicitní objekt v původní záloze.')
            seen.add(rid)
            obj=(roles if old_key in ('roles','role_colors') else channels).get(rid)
            if obj is None:raise ValueError(f'Chybí původní objekt {old_key}/{rid}.')
            if old_key=='roles':
                actual,before,after=obj.permissions.value,row['before_mask'],row['after_mask']
            elif old_key=='role_colors':
                actual,before,after=obj.color.value,row['before_color'],row['after_color']
            elif old_key=='channels':
                actual,before,after=_norm_overwrites(obj),row['before_overwrites'],row['after_overwrites']
            else:
                actual,before,after=obj.name,row['before_name'],row['after_name']
                acl=_norm_overwrites(obj)
                if acl not in (row['acl'],before_acls.get(rid,row['acl']),after_acls.get(rid,row['acl'])):
                    raise ValueError(f'ACL přejmenovávaného objektu se změnilo: {rid}.')
            if actual==after:continue
            if actual!=before:raise ValueError(f'Odchylka od původního plánu: {old_key}/{rid}.')
            remaining.append(row)
        if remaining!=plan[new_key]:
            raise ValueError(f'Zbývající plán neodpovídá původní záloze: {old_key}.')
        pending[old_key]=len(remaining)
    return pending

async def apply_migration(
    guild,
    actor_id,
    bot_id,
    role_map,
    channel_map,
    state_map,
    backup_path,
    *,
    expected_plan_hash,
    stage='stage1',
    existing_members_reviewed=False,
    verification_active=False,
    apply_onboarding=True,
    catalog_path=None,
    lab_enabled=True,
    compact=False,
    hide_secondary=False,
    include_role_colors=False,
    include_channel_style=False,
    presentation_only=False,
    resume_from=None,
):
    """Owner-only, fresh-state validated, backup-first migration executor with readback verification."""
    # Stage 2 requires explicit verification runtime activation AND existing-member review!
    if stage == 'stage2' and not verification_active:
        raise ValueError('Ověřovací brána zatím není aktivována v runtime; fáze 2 je pouze náhled.')
    # 1. Fresh guild / owner / role / channel / onboarding snapshot.
    fresh_roles = {r.id: r for r in await asyncio.wait_for(guild.fetch_roles(), timeout=MIGRATION_READ_TIMEOUT)}
    fresh_channels = {c.id: c for c in await asyncio.wait_for(guild.fetch_channels(), timeout=MIGRATION_READ_TIMEOUT)}
    if int(actor_id) != int(guild.owner_id):
        raise PermissionError('Migraci topologie a oprávnění může provést pouze vlastník serveru.')
    me = await asyncio.wait_for(guild.fetch_member(bot_id), timeout=MIGRATION_READ_TIMEOUT)
    bot_role_ids = getattr(me, '_roles', None) or [r.id for r in getattr(me, 'roles', ())]
    bot_top = max((fresh_roles[rid].position for rid in bot_role_ids if rid in fresh_roles), default=0)
    onboarding = await _fetch_onboarding_safe(guild)

    plan = plan_migration(
        guild.id, bot_top, role_map, channel_map, state_map,
        fresh_roles, fresh_channels, onboarding,
        stage=stage, existing_members_reviewed=existing_members_reviewed,
        catalog_path=catalog_path, lab_enabled=lab_enabled,
        compact=compact, hide_secondary=hide_secondary,
        include_role_colors=include_role_colors, include_channel_style=include_channel_style, owner_id=guild.owner_id,
    )
    if presentation_only:
        if stage!='stage1' or not compact:raise ValueError('Neplatný režim prezentace.')
        if not me.bot or me.id!=bot_id:raise ValueError('Identita bota nesouhlasí.')
        raw=getattr(me,'_roles',None)
        ids=set(raw if raw is not None else bot_role_ids)|{guild.id}
        if not ids<=fresh_roles.keys():raise ValueError('Role bota nelze ověřit.')
        bits=0
        for rid in ids:bits|=fresh_roles[rid].permissions.value
        perms=discord.Permissions(bits)
        if not (perms.administrator or (perms.manage_roles and perms.manage_channels)):raise ValueError('Chybí oprávnění bota ke správě rolí a kanálů.')
        plan=presentation_plan(plan,guild.id,role_map,channel_map,state_map,fresh_roles,fresh_channels)
    if plan['blockers']:
        raise ValueError('Migrace je blokována: ' + '; '.join(plan['blockers']))
    if plan['onboarding']['changes'] and (not apply_onboarding or not _has_exact_onboarding_writer(guild)):
        raise ValueError('Nejprve je nutné bezpečně sjednotit nativní onboarding. Žádné změny nebyly provedeny.')
    if resume_from is not None:
        if not presentation_only or Path(resume_from).resolve()==Path(backup_path).resolve():
            raise ValueError('Pokračování vyžaduje původní a samostatnou novou zálohu.')
        original=json.loads(Path(resume_from).read_text(encoding='utf-8'))
        remaining=validate_presentation_resume(original,plan,fresh_roles,fresh_channels,expected_plan_hash)
        print('Pokračování původní migrace: '+json.dumps(remaining,ensure_ascii=False),file=sys.stderr,flush=True)
    elif plan['plan_hash'] != expected_plan_hash:
        raise ValueError('Stav serveru se od náhledu změnil (nesouhlasí plan_hash). Vytvoř nový náhled.')
    if plan['changes_count'] == 0:
        return {'status': 'already_current', 'plan_hash': plan['plan_hash'], 'applied': 0, 'backup': None}

    # 2. Persist atomic 0o600 pre-change backup BEFORE any Discord mutation.
    backup = {
        'version': 2,
        'presentation_only':bool(presentation_only),
        'resume_of':expected_plan_hash if resume_from is not None else None,
        'guild': guild.id,
        'stage': stage,
        'compact': bool(compact),
        'lab_enabled': bool(lab_enabled),
        'plan_hash': plan['plan_hash'],
        'created': datetime.now(timezone.utc).isoformat(),
        'roles': plan['role_changes'],
        'role_colors': plan['role_color_changes'],
        'channels': plan['channel_changes'],
        'tags': plan['tag_changes'],
        'style':plan['style_changes'],
        'onboarding': {
            'before': plan['onboarding']['before'],
            'after': plan['onboarding']['after'],
            'changes': plan['onboarding']['changes'],
        } if (apply_onboarding and plan['onboarding']['changes']) else None,
        'steps': [],
    }
    _write_private(backup_path, backup, initial=True)

    applied = 0
    try:
        # 3a. Native Onboarding cleanup FIRST (removes Community self-assignment bypass before anything else).
        if apply_onboarding and plan['onboarding']['changes']:
            step = {'kind': 'onboarding', 'status': 'pending'}
            backup['steps'].append(step)
            print('Migrace: '+str(step.get('key',step.get('role',step['kind']))),file=sys.stderr,flush=True)
            _write_private(backup_path, backup)
            await _edit_onboarding(guild, plan['onboarding']['after'], 'CYLAB 3.0.1: odstranění obejití onboardingu a aktualizace kanálů')
            # Readback verification
            checked_ob = await _fetch_onboarding_safe(guild)
            recheck = _plan_onboarding(checked_ob, role_map, channel_map, state_map)
            if not recheck['available'] or recheck['before'] != plan['onboarding']['after'] or recheck['community_bypass_detected'] or recheck['protected_role_bypasses']:
                step['status'] = 'uncertain'
                _write_private(backup_path, backup)
                raise RuntimeError('Readback onboardingu nepotvrdil odstranění obejití rolí.')
            step['status'] = 'verified'
            _write_private(backup_path, backup)
            applied += 1

        # 3b. Governance role permissions (Community Manager & Moderator).
        for item in plan['role_changes']:
            step = {'kind': 'role', 'id': item['id'], 'role': item['role'], 'status': 'pending'}
            backup['steps'].append(step)
            print('Migrace: '+str(step.get('key',step.get('role',step['kind']))),file=sys.stderr,flush=True)
            _write_private(backup_path, backup)
            r = fresh_roles[item['id']]
            if presentation_only:
                r={x.id:x for x in await asyncio.wait_for(guild.fetch_roles(),timeout=MIGRATION_READ_TIMEOUT)}.get(item['id'])
                if r is None or r.managed or r.position>=bot_top or r.permissions.value!=item['before_mask']:raise ValueError('Oprávnění nebo hierarchie role se změnily.')
            await asyncio.wait_for(
                r.edit(permissions=discord.Permissions(item['after_mask']), reason='CYLAB 3.0.1: sjednocení oprávnění rolí'),
                timeout=MIGRATION_WRITE_TIMEOUT,
            )
            after_roles = {x.id: x for x in await asyncio.wait_for(guild.fetch_roles(), timeout=MIGRATION_READ_TIMEOUT)}
            if after_roles.get(item['id']) is None or after_roles[item['id']].permissions.value != item['after_mask']:
                step['status'] = 'uncertain'
                _write_private(backup_path, backup)
                raise RuntimeError(f"Readback role {item['role']} nesouhlasí.")
            step['status'] = 'verified'
            _write_private(backup_path, backup)
            applied += 1

        # 3b2. Optional organizational role colors.
        for item in plan['role_color_changes']:
            step = {'kind': 'role_color', 'id': item['id'], 'role': item['role'], 'status': 'pending'}
            backup['steps'].append(step)
            print('Migrace: '+str(step.get('key',step.get('role',step['kind']))),file=sys.stderr,flush=True)
            _write_private(backup_path, backup)
            r = fresh_roles[item['id']]
            if presentation_only:
                r={x.id:x for x in await asyncio.wait_for(guild.fetch_roles(),timeout=MIGRATION_READ_TIMEOUT)}.get(item['id'])
                if r is None or r.managed or r.position>=bot_top or r.color.value!=item['before_color']:raise ValueError('Barva nebo hierarchie role se změnila.')
            await asyncio.wait_for(
                r.edit(color=discord.Color(item['after_color']), reason='CYLAB 3.0.1: sjednocení barev organizačních rolí'),
                timeout=MIGRATION_WRITE_TIMEOUT,
            )
            after_roles = {x.id: x for x in await asyncio.wait_for(guild.fetch_roles(), timeout=MIGRATION_READ_TIMEOUT)}
            obs_col = int(getattr(getattr(after_roles.get(item['id']), 'color', None), 'value', getattr(after_roles.get(item['id']), 'color', 0)) or 0)
            if after_roles.get(item['id']) is None or obs_col != item['after_color']:
                step['status'] = 'uncertain'
                _write_private(backup_path, backup)
                raise RuntimeError(f"Readback barvy role {item['role']} nesouhlasí.")
            step['status'] = 'verified'
            _write_private(backup_path, backup)
            applied += 1

        # 3c. Additive forum tags.
        for item in plan['tag_changes']:
            step = {'kind': 'forum_tags', 'id': item['id'], 'key': item['key'], 'status': 'pending'}
            backup['steps'].append(step)
            print('Migrace: '+str(step.get('key',step.get('role',step['kind']))),file=sys.stderr,flush=True)
            _write_private(backup_path, backup)
            ch = fresh_channels[item['id']]
            tags = list(ch.available_tags) + [discord.ForumTag(name=t) for t in item['add_tags']]
            if len(tags)>20:raise ValueError('Fórum nemá prostor pro nové štítky.')
            await asyncio.wait_for(ch.edit(available_tags=tags, reason='CYLAB 3.0.1: štítky sloučených fór'), timeout=MIGRATION_WRITE_TIMEOUT)
            checked={x.id:x for x in await asyncio.wait_for(guild.fetch_channels(),timeout=MIGRATION_READ_TIMEOUT)}.get(item['id'])
            if checked is None or sorted(x.name for x in checked.available_tags)!=sorted(x.name for x in tags):
                step['status']='uncertain'
                _write_private(backup_path,backup)
                raise RuntimeError('Readback štítků fóra nesouhlasí.')
            step['status'] = 'verified'
            _write_private(backup_path, backup)
            applied += 1

        # 3d. Channel read-only archive / stage2 ACL overwrites.
        for item in plan['channel_changes']:
            step = {'kind': 'channel', 'id': item['id'], 'key': item['key'], 'status': 'pending'}
            backup['steps'].append(step)
            print('Migrace: '+str(step.get('key',step.get('role',step['kind']))),file=sys.stderr,flush=True)
            _write_private(backup_path, backup)
            ch = fresh_channels[item['id']]
            if presentation_only:
                ch={x.id:x for x in await asyncio.wait_for(guild.fetch_channels(),timeout=MIGRATION_READ_TIMEOUT)}.get(item['id'])
                if ch is None or _norm_overwrites(ch)!=item['before_overwrites']:raise ValueError('ACL kanálu se mezitím změnilo.')
            ows = _build_discord_overwrites(guild, item['after_overwrites'], fresh_roles, guild.id)
            await asyncio.wait_for(ch.edit(overwrites=ows, reason='CYLAB 3.0.1: konsolidace kanálů'), timeout=MIGRATION_WRITE_TIMEOUT)
            after_channels = {x.id: x for x in await asyncio.wait_for(guild.fetch_channels(), timeout=MIGRATION_READ_TIMEOUT)}
            observed = _norm_overwrites(after_channels[item['id']]) if item['id'] in after_channels else None
            if observed != item['after_overwrites']:
                step['status'] = 'uncertain'
                _write_private(backup_path, backup)
                raise RuntimeError(f"Readback kanálu {item['key']} nesouhlasí.")
            step['status'] = 'verified'
            _write_private(backup_path, backup)
            applied += 1
        for item in plan['style_changes']:
            step={'kind':'channel_style','id':item['id'],'key':item['key'],'status':'pending'}
            backup['steps'].append(step);_write_private(backup_path,backup)
            print('Migrace: '+item['key'],file=sys.stderr,flush=True)
            before={x.id:x for x in await asyncio.wait_for(guild.fetch_channels(),timeout=MIGRATION_READ_TIMEOUT)}.get(item['id'])
            expected=next((x['after_overwrites'] for x in plan['channel_changes'] if x['id']==item['id']),item['acl'])
            if before is None or before.name!=item['before_name'] or _norm_overwrites(before)!=expected:raise ValueError('Název nebo ACL kanálu se mezitím změnily.')
            await asyncio.wait_for(before.edit(name=item['after_name'],reason='CYLAB: sjednocení názvů kanálů'),timeout=MIGRATION_WRITE_TIMEOUT)
            after={x.id:x for x in await asyncio.wait_for(guild.fetch_channels(),timeout=MIGRATION_READ_TIMEOUT)}.get(item['id'])
            if after is None or after.name!=item['after_name'] or _norm_overwrites(after)!=expected:raise RuntimeError('Readback názvu nebo ACL nesouhlasí.')
            step['status']='verified';_write_private(backup_path,backup);applied+=1
    except Exception as exc:
        if backup['steps'] and backup['steps'][-1]['status'] == 'pending':
            backup['steps'][-1]['status'] = 'uncertain' if isinstance(exc,asyncio.TimeoutError) else 'failed'
            backup['steps'][-1]['error'] = type(exc).__name__
            _write_private(backup_path, backup)
        return {
            'status': 'partial_failure',
            'plan_hash': plan['plan_hash'],
            'applied': applied,
            'error': str(exc) or type(exc).__name__,
            'error_type':type(exc).__name__,
            'last_step':backup['steps'][-1] if backup['steps'] else None,
            'backup': str(backup_path),
        }

    return {
        'status': 'applied',
        'plan_hash': plan['plan_hash'],
        'applied': applied,
        'backup': str(backup_path),
    }


async def reconcile_migration(guild, backup_path):
    """Compare live guild state against a migration backup to classify every object without guessing."""
    backup = json.loads(Path(backup_path).read_text(encoding='utf-8'))
    if int(backup['guild']) != int(guild.id):
        raise ValueError('Záloha patří k jinému serveru.')
    fresh_roles = {r.id: r for r in await asyncio.wait_for(guild.fetch_roles(), timeout=MIGRATION_READ_TIMEOUT)}
    fresh_channels = {c.id: c for c in await asyncio.wait_for(guild.fetch_channels(), timeout=MIGRATION_READ_TIMEOUT)}
    report = {'roles': [], 'role_colors': [], 'channels': [], 'style':[], 'onboarding': None}
    for item in backup.get('style',()):
        ch=fresh_channels.get(item['id'])
        status='missing' if ch is None else 'applied' if ch.name==item['after_name'] else 'still_original' if ch.name==item['before_name'] else 'drifted'
        report['style'].append({'id':item['id'],'key':item['key'],'state':status})
    for item in backup.get('roles', ()):
        r = fresh_roles.get(item['id'])
        if r is None:
            st = 'missing'
        elif r.permissions.value == item['after_mask']:
            st = 'applied'
        elif r.permissions.value == item['before_mask']:
            st = 'still_original'
        else:
            st = 'drifted'
        report['roles'].append({'id': item['id'], 'role': item['role'], 'state': st})
    for item in backup.get('role_colors', ()):
        r = fresh_roles.get(item['id'])
        if r is None:
            st = 'missing'
        else:
            obs_col = int(getattr(getattr(r, 'color', None), 'value', getattr(r, 'color', 0)) or 0)
            if obs_col == item['after_color']:
                st = 'applied'
            elif obs_col == item['before_color']:
                st = 'still_original'
            else:
                st = 'drifted'
        report['role_colors'].append({'id': item['id'], 'role': item['role'], 'state': st})
    for item in backup.get('channels', ()):
        ch = fresh_channels.get(item['id'])
        if ch is None:
            st = 'missing'
        else:
            obs = _norm_overwrites(ch)
            if obs == item['after_overwrites']:
                st = 'applied'
            elif obs == item['before_overwrites']:
                st = 'still_original'
            else:
                st = 'drifted'
        report['channels'].append({'id': item['id'], 'key': item['key'], 'state': st})
    if backup.get('onboarding'):
        ob = await _fetch_onboarding_safe(guild)
        if ob is None:
            report['onboarding'] = 'unavailable'
        else:
            cur = _plan_onboarding(ob, {}, {}, {})['before']
            if cur == backup['onboarding']['after']:
                report['onboarding'] = 'applied'
            elif cur == backup['onboarding']['before']:
                report['onboarding'] = 'still_original'
            else:
                report['onboarding'] = 'drifted'
    return report


async def rollback_migration(guild, actor_id, backup_path):
    """Owner-only deterministic restoration of exact pre-change state from backup."""
    if int(actor_id) != int(guild.owner_id):
        raise PermissionError('Vrácení migrace může provést pouze vlastník serveru.')
    backup = json.loads(Path(backup_path).read_text(encoding='utf-8'))
    if int(backup['guild']) != int(guild.id):
        raise ValueError('Záloha patří k jinému serveru.')
    fresh_roles = {r.id: r for r in await asyncio.wait_for(guild.fetch_roles(), timeout=MIGRATION_READ_TIMEOUT)}
    fresh_channels = {c.id: c for c in await asyncio.wait_for(guild.fetch_channels(), timeout=MIGRATION_READ_TIMEOUT)}

    if backup.get('onboarding') and backup['onboarding'].get('before') and not _has_exact_onboarding_writer(guild):
        raise ValueError('Vrácení onboardingu vyžaduje ověřený adaptér; žádné změny nebyly provedeny.')
    if backup.get('presentation_only'):
        report=await reconcile_migration(guild,backup_path)
        if any(x['state'] not in ('applied','still_original') for k in ('roles','role_colors','channels','style') for x in report[k]):
            raise ValueError('Některý objekt chybí nebo se od migrace změnil; automatický rollback zastaven.')
        if backup.get('onboarding') or backup.get('tags'):raise ValueError('Záloha neodpovídá omezenému rozsahu prezentace.')
    restored_roles = 0
    restored_role_colors = 0
    restored_channels = 0
    restored_onboarding = False

    # Restore names only if still at the exact planned name; never overwrite a later rename.
    for item in backup.get('style',()):
        ch=fresh_channels.get(item['id'])
        if ch is None or ch.name not in (item['before_name'],item['after_name']):raise ValueError('Název kanálu se mezitím změnil; vyžaduje ruční kontrolu.')
    for item in reversed(backup.get('style',())):
        ch=fresh_channels[item['id']]
        if ch.name==item['before_name']:continue
        acl=_norm_overwrites(ch)
        await asyncio.wait_for(ch.edit(name=item['before_name'],reason='CYLAB: vrácení názvu'),timeout=MIGRATION_WRITE_TIMEOUT)
        check={x.id:x for x in await asyncio.wait_for(guild.fetch_channels(),timeout=MIGRATION_READ_TIMEOUT)}.get(item['id'])
        if check is None or check.name!=item['before_name'] or _norm_overwrites(check)!=acl:raise RuntimeError('Vrácení názvu nebylo potvrzeno.')
    # Restore in reverse order: channels -> role colors -> roles -> onboarding.
    for item in reversed(backup.get('channels', ())):
        ch = fresh_channels.get(item['id'])
        if ch is None:
            continue
        ows = _build_discord_overwrites(guild, item['before_overwrites'], fresh_roles, guild.id)
        await asyncio.wait_for(ch.edit(overwrites=ows, reason='CYLAB 3.0.1: vrácení migrace ze zálohy'), timeout=MIGRATION_WRITE_TIMEOUT)
        if backup.get('presentation_only'):
            check={x.id:x for x in await asyncio.wait_for(guild.fetch_channels(),timeout=MIGRATION_READ_TIMEOUT)}.get(item['id'])
            if check is None or _norm_overwrites(check)!=item['before_overwrites']:raise RuntimeError('Vrácení ACL nebylo potvrzeno.')
        restored_channels += 1

    for item in reversed(backup.get('role_colors', ())):
        r = fresh_roles.get(item['id'])
        if r is None:
            continue
        await asyncio.wait_for(
            r.edit(color=discord.Color(item['before_color']), reason='CYLAB 3.0.1: vrácení barvy role ze zálohy'),
            timeout=MIGRATION_WRITE_TIMEOUT,
        )
        restored_role_colors += 1

    for item in reversed(backup.get('roles', ())):
        r = fresh_roles.get(item['id'])
        if r is None:
            continue
        await asyncio.wait_for(
            r.edit(permissions=discord.Permissions(item['before_mask']), reason='CYLAB 3.0.1: vrácení oprávnění ze zálohy'),
            timeout=MIGRATION_WRITE_TIMEOUT,
        )
        restored_roles += 1

    if backup.get('onboarding') and backup['onboarding'].get('before'):
        await _edit_onboarding(guild, backup['onboarding']['before'], 'CYLAB 3.0.1: vrácení onboardingu ze zálohy')
        checked_ob = await _fetch_onboarding_safe(guild)
        recheck = _plan_onboarding(checked_ob, {}, {}, {})
        if not recheck['available'] or recheck['before'] != backup['onboarding']['before']:
            raise RuntimeError('Readback vrácení onboardingu nepotvrdil původní stav.')
        restored_onboarding = True

    if backup.get('presentation_only'):
        report=await reconcile_migration(guild,backup_path)
        if any(x['state']!='still_original' for k in ('roles','role_colors','channels','style') for x in report[k]):raise RuntimeError('Rollback nebyl kompletně potvrzen.')
    return {
        'status': 'rolled_back',
        'restored_roles': restored_roles,
        'restored_role_colors': restored_role_colors,
        'restored_channels': restored_channels,
        'restored_onboarding': restored_onboarding,
    }


def format_plan_summary(plan):
    """Concise human-readable Czech summary of a migration plan for owner review."""
    mode = 'kompaktní (12 primárních)' if plan.get('compact') else f"plný ({plan['channels_summary']['keep_count']} zachovaných)"
    lab_txt = 'aktivní' if plan.get('lab_enabled', True) else 'pozastaven a skryt'
    lines = [
        f"CYLAB 3.0.1 — Náhled migrace topologie a oprávnění (fáze: {plan['stage']}, režim: {mode}, Open Lab: {lab_txt})",
        f"Stav: {plan['status']} · Změn: {plan['changes_count']} · Smazání: {plan['delete_count']} · Hash: {plan['plan_hash'][:12]}",
        f"Kanály: {plan['channels_summary']['compact_primary_count']} kompaktních primárních · {plan['channels_summary']['redirect_count']} archiv/přesměrování · {len(plan['channels_summary']['unmanaged_channel_ids'])} nespravovaných nedotčeno",
        f"Role: katalog {plan['role_catalog_audit']['catalog_total']} · cílově aktivních {plan['role_catalog_audit']['active_catalog_target_count']} · živých {plan['role_catalog_audit']['live_role_total']} · dekorativních oddělovačů {len(plan['role_catalog_audit']['decorative_separators'])}",
    ]
    if plan['blockers']:
        lines.append('Blokátory: ' + '; '.join(plan['blockers']))
    if plan['role_changes']:
        lines.append('Oprávnění rolí:')
        for rc in plan['role_changes']:
            lines.append(f"  - {rc['role']} ({rc['id']}): +{rc['add'] or '—'} / -{rc['remove'] or '—'}")
    if plan.get('role_color_changes'):
        lines.append(f"Barvy organizačních rolí ({len(plan['role_color_changes'])} úprav):")
        for col in plan['role_color_changes']:
            lines.append(f"  - {col['role']} ({col['id']}): #{col['before_color']:06x} -> #{col['after_color']:06x}")
    if plan['onboarding']['changes']:
        lines.append(f"Nativní onboarding ({len(plan['onboarding']['changes'])} úprav, obejití Community: {'ANO' if plan['onboarding']['community_bypass_detected'] else 'ne'}):")
        for oc in plan['onboarding']['changes']:
            lines.append(f"  - {oc['kind']}: {oc.get('prompt', '')} {oc.get('option', '')}".rstrip())
    if plan['channel_changes']:
        lines.append(f"Kanály ({len(plan['channel_changes'])} úprav):")
        for cc in plan['channel_changes']:
            tgt = f" -> {cc['target_key']} ({cc['target_id']})" if 'target_key' in cc else ''
            lines.append(f"  - [{cc['kind']}] {cc['key']} ({cc['id']}){tgt}")
    if plan['tag_changes']:
        lines.append('Štítky fór (pouze doplnění):')
        for tc in plan['tag_changes']:
            lines.append(f"  - {tc['key']}: +{', '.join(tc['add_tags'])}")
    if plan.get('style_changes'):
        lines.append('Názvy kanálů a kategorií:')
        for item in plan['style_changes']:lines.append(f"  - {item['key']}: {item['before_name']} -> {item['after_name']}")
    if plan.get('presentation_only'):
        lines.append('Rozsah: pouze vratná prezentace. Štítky fór, onboarding a ověřování se nemění.')
        lines.append('Úplný hash: '+plan['plan_hash'])
    if plan.get('grant_policy_preview'):
        gp = plan['grant_policy_preview']
        lines.append(f"GrantPolicy náhled: entry_channels={gp['entry_channels']} · community_acl={gp['community_acl_count']} záznamů")
    lines.append(
        'Fáze 2 (ověřovací brána): '
        + ('připraveno k revizi' if plan['stage2_gate_ready'] else 'BLOKOVÁNO — ' + ', '.join(plan['stage2_gate_blockers']))
    )
    return '\n'.join(lines)
