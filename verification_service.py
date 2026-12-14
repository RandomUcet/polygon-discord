"""CYLAB 3.0.1 — Runtime Verification Integration, Accessible Manual Verification & Command Gate.

Integrates the isolated verification primitives without modifying them:
- `verification.py` (ChallengeBook)
- `verification_ui.py` (VerificationUI / VerificationModal)
- `verification_grant.py` (GrantPolicy / CommunityGrant)

Design guarantees:
- Disabled by default (`enabled=0`, `enforce_commands=0`).
- Persists owner-approved `GrantPolicy` and bounded verification audit inside shared `moderation.sqlite3`
  (classified in `recovery.py` INVENTORY — automatically covered by backup/restore/rollback).
- Never treats the randomized code challenge as proof of human identity (explicit anti-spam friction only).
- Provides accessible manual verification (`/overeni rucne`) reusing the exact fail-closed `CommunityGrant`
  fresh-REST safety checks (onboarding bypass check, raw ACL check, role hierarchy, REST readback).
- Keeps rules, Community Desk support (`/ticket`), `/zacni`, `/napoveda`, and staff tools reachable even
  when the verified-member command gate is active.
"""
import asyncio
import json
import logging
import time
from types import SimpleNamespace
import discord
from discord import app_commands

from core import GUILD, MODERATION_STAFF, STAFF
from design import DARK_ORANGE, GRAPHITE, SIGNAL_ORANGE, safe_text, validate_embed, v2_container, v2_sep, v2_text
from topology_migration import (KEEP, _norm_overwrites, effective_bits,
                                _fetch_onboarding_safe, _plan_onboarding)
from verification import ChallengeBook
from verification_grant import CommunityGrant, GrantPolicy, check_channel_acl, VIEW, raw_ids, COMMUNITY_GLOBAL_BITS, safe_public_channel, community_row
from verification_ui import VerificationUI
from launch_gate import launch, ensure_panel

LOG = logging.getLogger('cylab.verification')
NONE = discord.AllowedMentions.none()


class VerificationStore:
    """SQLite persistence for owner-approved GrantPolicy, gate toggles, and bounded verification audit."""

    def __init__(self, target):
        if hasattr(target, 'db'):
            self.db = target.db
            self._owns_db = False
        else:
            import sqlite3
            from pathlib import Path
            p = Path(target)
            p.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(p, check_same_thread=False)
            self.db.row_factory = sqlite3.Row
            self.db.execute('PRAGMA journal_mode=WAL')
            self._owns_db = True
        self._init()

    def _init(self):
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS verification_policy (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                enabled INTEGER NOT NULL DEFAULT 0,
                enforce_commands INTEGER NOT NULL DEFAULT 0,
                policy_json TEXT NOT NULL DEFAULT '',
                updated INTEGER NOT NULL DEFAULT 0,
                updated_by INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS verification_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_kind TEXT NOT NULL,
                member_id INTEGER NOT NULL,
                actor_id INTEGER NOT NULL,
                outcome TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT '',
                created INTEGER NOT NULL
            );
        """)
        self.db.execute(
            "INSERT OR IGNORE INTO verification_policy (id, enabled, enforce_commands, policy_json, updated, updated_by) VALUES (1, 0, 0, '', ?, 0)",
            (int(time.time()),),
        )
        self.db.commit()

    def close(self):
        if self._owns_db:
            self.db.close()

    def state(self):
        r = self.db.execute('SELECT * FROM verification_policy WHERE id=1').fetchone()
        return dict(r)

    def load_policy(self):
        raw = self.state().get('policy_json') or ''
        if not raw:
            return None
        try:
            d = json.loads(raw)
            p = GrantPolicy(
                guild_id=int(d['guild_id']),
                owner_id=int(d['owner_id']),
                role_id=int(d['role_id']),
                entry_channels=frozenset(int(x) for x in d['entry_channels']),
                community_acl=tuple((int(c), int(a), int(dn)) for c, a, dn in d['community_acl']),
                dynamic_voice_category=d.get('dynamic_voice_category'),
                optional_channels=frozenset(int(x) for x in d.get('optional_channels',[])),
            )
            p.checked_acl()
            return p
        except (ValueError, KeyError, TypeError):
            return None

    def save_policy(self, policy: GrantPolicy, actor_id: int):
        policy.checked_acl()
        payload = json.dumps({
            'guild_id': policy.guild_id,
            'owner_id': policy.owner_id,
            'role_id': policy.role_id,
            'entry_channels': sorted(policy.entry_channels),
            'community_acl': [list(x) for x in policy.community_acl],
            'dynamic_voice_category': policy.dynamic_voice_category,
            'optional_channels': sorted(policy.optional_channels),
        }, ensure_ascii=False)
        now = int(time.time())
        with self.db:
            self.db.execute(
                'UPDATE verification_policy SET policy_json=?, updated=?, updated_by=? WHERE id=1',
                (payload, now, int(actor_id)),
            )
            self.db.execute(
                'INSERT INTO verification_audit (event_kind, member_id, actor_id, outcome, detail, created) VALUES (?,?,?,?,?,?)',
                ('policy_saved', 0, int(actor_id), 'ok', f'acl={len(policy.community_acl)}', now),
            )
        return self.load_policy()

    def set_mode(self, actor_id: int, *, enabled: bool, enforce_commands: bool = False):
        if enforce_commands and not enabled:raise ValueError('Příkazová brána vyžaduje aktivní ověřování.')
        if (enabled or enforce_commands) and self.load_policy() is None:
            raise ValueError('Nelze aktivovat ověření bez uložené a ověřené GrantPolicy.')
        now = int(time.time())
        with self.db:
            self.db.execute(
                'UPDATE verification_policy SET enabled=?, enforce_commands=?, updated=?, updated_by=? WHERE id=1',
                (1 if enabled else 0, 1 if enforce_commands else 0, now, int(actor_id)),
            )
            self.db.execute(
                'INSERT INTO verification_audit (event_kind, member_id, actor_id, outcome, detail, created) VALUES (?,?,?,?,?,?)',
                ('mode_changed', 0, int(actor_id), 'ok', f'enabled={int(enabled)},commands={int(enforce_commands)}', now),
            )
        return self.state()

    def record_audit(self, event_kind: str, member_id: int, actor_id: int, outcome: str, detail: str = ''):
        with self.db:
            self.db.execute(
                'INSERT INTO verification_audit (event_kind, member_id, actor_id, outcome, detail, created) VALUES (?,?,?,?,?,?)',
                (event_kind[:40], int(member_id), int(actor_id), outcome[:40], safe_text(detail, 180), int(time.time())),
            )

    def audit_counts(self):
        rows = self.db.execute('SELECT outcome, COUNT(*) AS c FROM verification_audit GROUP BY outcome').fetchall()
        return {r['outcome']: r['c'] for r in rows}


def verification_panel_embed(rules_id=None, panel_id=None):
    """Professionally composed CYLAB verification entry panel (honest anti-spam friction, not identity proof)."""
    rules_ref = f'<#{rules_id}>' if rules_id else 'pravidla serveru'
    desk_ref = f'<#{panel_id}>' if panel_id else 'Community Desk'
    body = (
        'Pro plný přístup ke komunitě CYLAB potvrď pravidla a dokonči krátký vstupní krok tlačítkem níže.\n\n'
        f'`01`　Seznam se se stručnými pravidly v {rules_ref}.\n'
        '`02`　Klikni na **Zahájit ověření** a přepiš zobrazený kód.\n'
        '`03`　Po dokončení získáš přístup ke komunitním kanálům a tento vstupní kanál se skryje.\n\n'
        f'Potřebuješ přístupnější postup (čtečka obrazovky, technický problém)? Klikni na **Přístupnější postup** nebo se ozvi přes {desk_ref}.\n\n'
        '-# Nejde o ověření osobní identity ani sběr osobních údajů — pouze o základní ochranu komunity proti spamu.'
    )
    e = discord.Embed(title='Vstup do komunity CYLAB', description=body, color=SIGNAL_ORANGE)
    e.set_footer(text='CYLAB / OVĚŘENÍ PŘÍSTUPU · Technologie patří všem.')
    return validate_embed(e)


def gate_findings(guild_id,role_map,channel_map,state_map,roles,channels,policy,*,lab_enabled=False,bot_id=None):
    """Read-only check for the actually retained public channels, not a smaller historical topology."""
    findings=[]
    community_id=role_map.get('Community')
    role=roles.get(community_id)
    if guild_id not in roles or role is None or role.managed or role.permissions.value&~COMMUNITY_GLOBAL_BITS or role.position<=0:
        return ['Role Community nebo @everyone není bezpečně ověřena.']
    if policy is None or policy.guild_id!=guild_id or policy.role_id!=community_id:
        findings.append('Chybí schválená politika Community.')
    else:
        try:check_channel_acl(channels.values(),policy)
        except ValueError as exc:findings.append(str(exc)[:250])
        except (TypeError,AttributeError):findings.append('ACL role Community nelze načíst.')
    staff_ids={role_map[k] for k in (*MODERATION_STAFF,'Founder','Directorate') if k in role_map}
    targets={k:channel_map.get(k) for k in sorted(KEEP)}
    targets['panel']=state_map.get('panel')
    for key,cid in targets.items():
        ch=channels.get(cid)
        if ch is None:
            findings.append(f'{key}: kanál není dostupný.')
            continue
        try:
            ow=_norm_overwrites(ch)
            before=discord.Permissions(effective_bits(guild_id,set(),roles,ow)).view_channel
            after=discord.Permissions(effective_bits(guild_id,{community_id},roles,ow)).view_channel
        except (ValueError,KeyError,AttributeError,TypeError):
            findings.append(f'{key}: přístup nelze vyhodnotit.')
            continue
        expected=(True,False) if key=='welcome' else (True,True) if key in ('rules','panel') else (False,False) if key=='labaccess' and not lab_enabled else (False,True)
        if (before,after)!=expected:
            findings.append(f'{key}: nový člen / Community = {int(before)}/{int(after)}, očekáváno {int(expected[0])}/{int(expected[1])}.')
        # Additional role/member allows can defeat the entry deny or bypass the gate.
        # This is deliberately conservative, not a proof of effective permissions.
        if key not in ('rules','panel'):
            conflicts=[o for o in ow if o['allow']&VIEW and (
                (o['type']=='member' and o['id']!=bot_id) or (o['type']=='role' and o['id'] not in {guild_id,community_id} and o['id'] not in staff_ids))]
            if conflicts:findings.append(f'{key}: další role nebo člen má přímé VIEW_CHANNEL ({len(conflicts)}).')
        else:
            conflicts=[o for o in ow if o['deny']&VIEW and o['type']=='member']
            if conflicts:findings.append(f'{key}: individuální zákaz přístupu ({len(conflicts)}).')

    return findings

def observed_grant_policy(guild_id,owner_id,role_map,channel_map,state_map,roles,channels,*,lab_enabled=False):
    """Build policy from the real retained channels, never from hypothetical ACLs.
    No adoption of extra channels or inherited category grants; any drift blocks.
    """
    cid=role_map.get('Community')
    if type(cid) is not int or cid==guild_id or sum(rid==cid for rid in role_map.values())!=1:
        raise ValueError('Mapa Community není jednoznačná.')
    targets={k:channel_map.get(k) for k in KEEP}
    targets['panel']=state_map.get('panel')
    if any(type(x) is not int or x not in channels for x in targets.values()) or len(set(targets.values()))!=len(targets):
        raise ValueError('Chybí jednoznačná mapa zachovaných veřejných kanálů.')
    required=set(KEEP)-{'welcome','rules'}
    if not lab_enabled:required.discard('labaccess')
    required_ids={targets[k] for k in required}
    welcome=targets['welcome']
    permitted=required_ids|{welcome,targets['rules'],targets['panel']}
    observed=[]
    for channel_id,ch in channels.items():
        if ch.id!=channel_id or ch.guild.id!=guild_id or getattr(ch,'_overwrites',None) is None:
            raise ValueError('Neúplná nebo nejednoznačná inventura kanálů.')
        for o in _norm_overwrites(ch):
            if o['type']!='role' or o['id']!=cid:continue
            if channel_id not in permitted:
                raise ValueError('Community má ACL mimo schválené veřejné kanály.')
            observed.append((channel_id,o['allow'],o['deny']))
    policy=GrantPolicy(guild_id,owner_id,cid,frozenset({welcome}),tuple(sorted(observed)))
    acl=policy.checked_acl()
    if acl.get(welcome)!=(0,VIEW) or not required_ids<=acl.keys():
        raise ValueError('Chybí skutečná ACL vstupu nebo některé zachované služby.')
    check_channel_acl(channels.values(),policy)
    findings=gate_findings(guild_id,role_map,channel_map,state_map,roles,channels,policy,lab_enabled=lab_enabled)
    if findings:raise ValueError('Politiku nelze schválit: '+findings[0]+' Celý přehled: /overeni kontrola.')
    return policy

def bot_grant_findings(guild_id,role_map,roles,member,bot_id):
    role=roles.get(role_map.get('Community'))
    try:
        if member.id!=bot_id or not member.bot or role is None:raise ValueError('Identita bota nesouhlasí.')
        ids=raw_ids(member,roles,guild_id)
        top=max((roles[rid] for rid in ids),key=lambda r:(r.position,-r.id))
        bits=0
        for rid in ids:bits|=roles[rid].permissions.value
        p=discord.Permissions(bits)
        if not (p.manage_roles or p.administrator) or (role.position,-role.id)>=(top.position,-top.id):
            return ['Bot nemá potřebné oprávnění nebo hierarchii pro Community.']
        return []
    except (ValueError,TypeError,AttributeError,KeyError):
        return ['Oprávnění nebo identitu bota nelze ověřit.']

async def member_coverage(guild,roles,role_map,limit=20000):
    """Full REST enumeration; only aggregate counts, no IDs retained or returned."""
    counts={'verified':0,'staff_or_owner':0,'pending':0,'unverified':0,'bots':0}
    staff={role_map[k] for k in MODERATION_STAFF if k in role_map}
    after=0;total=0
    while True:
        page=await asyncio.wait_for(guild._state.http.get_members(guild.id,1000,after or None),timeout=90)
        if not isinstance(page,list) or len(page)>1000:raise ValueError('Neúplná inventura členů.')
        for m in page:
            uid=int(m['user']['id']);ids={int(x) for x in m['roles']}
            if uid<=after or not ids<=roles.keys() or total>=limit:raise ValueError('Neúplná inventura členů.')
            after=uid;total+=1
            if m['user'].get('bot'):key='bots'
            elif m.get('pending'):key='pending'
            elif uid==guild.owner_id or ids&staff:key='staff_or_owner'
            elif role_map.get('Community') in ids:key='verified'
            else:key='unverified'
            counts[key]+=1
        if len(page)<1000:return counts

class VerificationService:
    """Coordinated CYLAB verification panel, accessible manual fallback & command gate."""

    def __init__(self, bot, guild_id, roles_map, channels_map, state_map, store: VerificationStore, *, book=None):
        self.bot = bot
        self.guild_id = int(guild_id)
        self.roles = dict(roles_map)
        self.channels = dict(channels_map)
        self.state = state_map
        self.store = store
        self.book = book or ChallengeBook()
        self.launch_lock=asyncio.Lock()
        self.voice=None
        self.lab_enabled=lambda:False
        self.grant_adapter = CommunityGrant(bot, self.roles, self.active_policy)
        entry_ids = [self.channels['welcome']] if 'welcome' in self.channels else []
        self.ui = VerificationUI(
            self.guild_id,
            entry_ids,
            enabled=self.is_enabled,
            grant=self._audited_grant,
            book=self.book,
            destinations={k:self.channels[k] for k in ('directory','general') if k in self.channels},
        )

    def active_policy(self):
        st=self.store.state()
        policy=self.store.load_policy() if st['enabled'] else None
        if policy is None or policy.guild_id!=self.guild_id or policy.role_id!=self.roles.get('Community'):
            return None
        return policy

    def is_enabled(self):
        return self.active_policy() is not None

    def is_command_gate_active(self):
        st = self.store.state()
        return bool(st['enforce_commands'])

    def member_verified(self, guild, user):
        """Return True if member passes coordinated verification gate for public member commands.

        Always permits owner, mapped STAFF, or any member when command gate is inactive.
        """
        if not self.is_command_gate_active():
            return True
        if guild is None or guild.id!=self.guild_id or user is None or getattr(user, 'bot', False) or getattr(user,'pending',False):
            return False
        if user.id == guild.owner_id:
            return True
        role_ids = {r.id for r in getattr(user, 'roles', ())}
        staff_ids = {self.roles[k] for k in (*MODERATION_STAFF,'Founder','Directorate') if k in self.roles}
        if role_ids & staff_ids:
            return True
        policy=self.store.load_policy()
        if policy is None or policy.guild_id!=self.guild_id or policy.owner_id!=guild.owner_id or policy.role_id!=self.roles.get('Community'):return False
        comm_id = self.roles.get('Community')
        return bool(comm_id and comm_id in role_ids)

    async def _audited_grant(self, interaction):
        try:
            result = await self.grant_adapter(interaction)
        except Exception as exc:
            self.store.record_audit('challenge_grant', interaction.user.id, interaction.user.id, 'error', type(exc).__name__)
            raise
        self.store.record_audit('challenge_grant', interaction.user.id, interaction.user.id, result)
        return result

    async def manual_verify(self, guild, actor_member, target_member, reason: str):
        """Accessible manual verification using the exact fail-closed CommunityGrant safety checks."""
        policy = self.active_policy()
        if policy is None:
            raise ValueError('Ověření přístupu není aktivní nebo chybí GrantPolicy.')
        if not isinstance(reason,str) or not 4<=len(reason.strip())<=180:
            raise ValueError('Uveď stručný důvod ručního ověření (min. 4 znaky).')
        if guild.id!=self.guild_id or guild.owner_id!=policy.owner_id or actor_member.id==target_member.id:
            raise ValueError('Neplatný aktér nebo cílový člen.')
        async def authorize(fresh_g,roles):
            actor=await fresh_g.fetch_member(actor_member.id)
            if actor.id!=actor_member.id or actor.bot or actor.pending or actor.is_timed_out():
                raise ValueError('Pověření moderátora nelze ověřit.')
            if actor.id==fresh_g.owner_id:return
            ids=getattr(actor,'_roles',None)
            if ids is None or not set(ids)<=roles.keys():raise ValueError('Role moderátora nelze ověřit.')
            permitted={self.roles[k] for k in MODERATION_STAFF if k in self.roles}
            bits=0
            for rid in set(ids)&permitted:bits|=roles[rid].permissions.value
            p=discord.Permissions(bits)
            if not (p.moderate_members or p.administrator):raise ValueError('Moderátor již nemá potřebné oprávnění.')
        # Re-use exact CommunityGrant adapter against the designated entry channel so onboarding, ACL & readback are enforced.
        entry_cid = next(iter(policy.entry_channels))
        synthetic_interaction = SimpleNamespace(
            guild=guild,
            channel_id=entry_cid,
            user=target_member,
        )
        try:
            result = await self.grant_adapter(synthetic_interaction,authorize=authorize)
        except Exception as exc:
            self.store.record_audit('manual_grant', target_member.id, actor_member.id, 'error', type(exc).__name__)
            raise
        self.store.record_audit('manual_grant', target_member.id, actor_member.id, result, reason.strip())
        return result

    def panel_view(self):
        """Persistent CYLAB verification view with accessible manual-help fallback button."""
        service = self

        class VerificationPanel(discord.ui.View):
            def __init__(self):
                super().__init__(timeout=None)

            @discord.ui.button(label='Zahájit ověření', style=discord.ButtonStyle.primary, custom_id='cylab:verification:start:v1')
            async def begin(self, i, button):
                await service.ui.open(i)

            @discord.ui.button(label='Přístupnější postup', style=discord.ButtonStyle.secondary, custom_id='cylab:verification:accessible:v1')
            async def accessible(self, i, button):
                if not service.ui.eligible(i):
                    return await service.ui.reply(i,'Ověřovací panel není dostupný v tomto kanálu nebo pro tento účet.')
                desk_id = service.state.get('panel') if hasattr(service.state, 'get') else None
                desk_ref = f'<#{desk_id}>' if desk_id else 'Community Desk'
                rules_id = service.channels.get('rules')
                rules_ref = f'<#{rules_id}>' if rules_id else 'pravidla'
                msg = (
                    '**Přístupnější ruční ověření**\n'
                    'Pokud ti formulář s kódem nevyhovuje (čtečka obrazovky, mobilní zařízení nebo technický problém), '
                    f'otevři soukromý ticket přes `/ticket` nebo v {desk_ref} s důvodem **Pomoc a dotazy**.\n'
                    f'Pověřený člen týmu může po potvrzení pravidel ({rules_ref}) a kontrole podmínek udělit přístup ručně bez zadávání kódu.'
                )
                await i.response.send_message(msg, ephemeral=True, allowed_mentions=NONE)

        return VerificationPanel()

    def status_view(self):
        st = self.store.state()
        pol = self.store.load_policy()
        counts = self.store.audit_counts()
        view = discord.ui.LayoutView(timeout=180)
        enabled_lbl = '● Aktivní' if self.is_enabled() else '○ Vypnuto (výchozí stav)'
        cmd_lbl = '● Zapnuto' if self.is_command_gate_active() else '○ Vypnuto'
        pol_txt = (
            f"Uložena (`role_id={pol.role_id}`, vstupní kanály: {len(pol.entry_channels)}, ACL pravidel: {len(pol.community_acl)})"
            if pol else 'Neuložena — nejprve spusť `/overeni politika`'
        )
        audit_txt = ', '.join(f'{k}: {v}' for k, v in sorted(counts.items())) or 'žádné záznamy'
        view.add_item(v2_container(
            v2_text(f'-# CYLAB  /  OVĚŘENÍ PŘÍSTUPU\n## Stav ověřovací brány\n-# Panel: {enabled_lbl} · Příkazová brána: {cmd_lbl}'),
            v2_sep(),
            v2_text(f'**GrantPolicy**\n{pol_txt}\n\n**Auditní souhrn**\n{audit_txt}'),
            accent=SIGNAL_ORANGE if self.is_enabled() else GRAPHITE,
        ))
        return view

    def register(self, guild_obj, respond, check_guild):
        group = app_commands.Group(name='overeni', description='Správa ověření přístupu a přístupného ručního ověření')
        staff_ids = {self.roles[k] for k in MODERATION_STAFF if k in self.roles}

        def is_owner(i):
            return check_guild(i) and not i.user.bot and not i.user.pending and not i.user.is_timed_out() and i.user.id == i.guild.owner_id

        def is_mod_staff(i):
            if not check_guild(i) or i.user.bot or getattr(i.user, 'pending', False) or i.user.is_timed_out():
                return False
            if i.user.id == i.guild.owner_id:
                return True
            return bool(staff_ids & {r.id for r in i.user.roles}) and i.user.guild_permissions.moderate_members

        @group.command(name='kontrola', description='Vlastník: živá kontrola připravenosti ověřování bez změn')
        async def readiness_cmd(i: discord.Interaction, lab_aktivni: bool = False):
            if not is_owner(i):return await respond(i,'Pouze vlastník serveru.')
            await i.response.defer(ephemeral=True,thinking=True)
            try:
                g=await asyncio.wait_for(self.bot.fetch_guild(self.guild_id),timeout=20)
                if g.id!=self.guild_id or g.owner_id!=i.user.id:raise ValueError('Vlastnictví se změnilo.')
                owner=await asyncio.wait_for(g.fetch_member(i.user.id),timeout=20)
                if owner.id!=i.user.id or owner.bot or owner.pending or owner.is_timed_out():raise ValueError('Vlastník není ověřen.')
                role_rows=await asyncio.wait_for(g.fetch_roles(),timeout=30)
                channel_rows=await asyncio.wait_for(g.fetch_channels(),timeout=30)
                roles={r.id:r for r in role_rows};channels={c.id:c for c in channel_rows}
                if len(roles)!=len(role_rows) or len(channels)!=len(channel_rows):raise ValueError('Nejednoznačná inventura.')
                smap=self.state.data['objects'] if hasattr(self.state,'data') else dict(self.state)
                policy=self.store.load_policy()
                findings=gate_findings(g.id,self.roles,self.channels,smap,roles,channels,policy,lab_enabled=bool(self.lab_enabled()),bot_id=self.bot.user.id)
                if policy and policy.owner_id!=g.owner_id:findings.append('Uložená politika má jiného vlastníka.')
                me=await asyncio.wait_for(g.fetch_member(self.bot.user.id),timeout=20)
                findings.extend(bot_grant_findings(g.id,self.roles,roles,me,self.bot.user.id))
                ob=_plan_onboarding(await _fetch_onboarding_safe(g,timeout=90),self.roles,self.channels,smap)
                if not ob['available']:findings.append('Discord Onboarding nelze ověřit.')
                elif ob['protected_role_bypasses'] or ob['community_bypass_detected']:findings.append('Nativní onboarding umožňuje přidělit chráněnou roli.')
                counts=await member_coverage(g,roles,self.roles)
                if counts['unverified']:findings.append('Existující členové bez Community vyžadují revizi.')
                if counts['pending']:findings.append('Členové čekají na nativní dokončení vstupu.')
            except (discord.HTTPException,asyncio.TimeoutError,ValueError,TypeError,AttributeError,KeyError):
                return await i.followup.send('Kontrola není úplná. Žádné změny nebyly provedeny.',ephemeral=True,allowed_mentions=NONE)
            summary=' · '.join(f'{label}: {counts[key]}' for key,label in (
                ('verified','Ověřeno'),('staff_or_owner','Tým/vlastník'),('pending','Čeká'),('unverified','Bez Community'),('bots','Boti')))
            view=discord.ui.LayoutView(timeout=180)
            view.add_item(v2_container(
                v2_text('-# CYLAB / OVĚŘENÍ\n## Kontrola připravenosti\n'+('Nálezy vyžadující revizi' if findings else 'Kontrolované podmínky bez nálezu')),
                v2_sep(),v2_text('**Členství**\n'+summary),v2_sep(),
                *[v2_text('\n'.join('• '+x for x in findings[n:n+8])) for n in range(0,len(findings),8)],
                *([v2_text('Bez nálezu v této kontrole.')] if not findings else []),
                v2_text('-# Pouze čtení. Nejde o povolení aktivace ani úplný test individuálních oprávnění. Auditní kanály se nemění.'),
                accent=DARK_ORANGE if findings else GRAPHITE))
            await i.followup.send(view=view,ephemeral=True,allowed_mentions=NONE)

        @group.command(name='stav', description='Tým: zobrazit stav ověřovací brány a GrantPolicy')
        async def status_cmd(i: discord.Interaction):
            if not is_mod_staff(i):
                return await respond(i, 'Pouze pověřený tým nebo vlastník serveru.')
            await i.response.send_message(view=self.status_view(), ephemeral=True, allowed_mentions=NONE)

        @group.command(name='rucne', description='Tým: přístupné ruční ověření člena bez nutnosti vyplňovat kód')
        @app_commands.describe(clen='Člen k ručnímu ověření', duvod='Stručný důvod (např. přístupnost / technický problém)', potvrdit='Potvrzení přidělení role Community')
        async def manual_cmd(i: discord.Interaction, clen: discord.Member, duvod: str, potvrdit: bool = False):
            if not is_mod_staff(i):
                return await respond(i, 'Pouze pověřený moderátor nebo vlastník serveru.')
            if clen.bot or getattr(clen, 'pending', False):
                return await respond(i, 'Člen musí nejprve dokončit nativní vstupní obrazovku Discordu.')
            if not potvrdit:
                return await respond(
                    i,
                    f"Náhled ručního ověření pro **{safe_text(clen.display_name, 80)}** (`{clen.id}`): "
                    'přidělí pouze ověřenou roli `Community` přes stejnou fail-closed kontrolu ACL a onboardingu. '
                    'Pro potvrzení zopakuj příkaz s `potvrdit:True`.',
                )
            await i.response.defer(ephemeral=True, thinking=True)
            try:
                res = await asyncio.wait_for(self.manual_verify(i.guild, i.user, clen, duvod), timeout=25)
            except Exception as exc:
                return await i.followup.send(f'Ruční ověření nebylo provedeno: {safe_text(exc, 200)}', ephemeral=True, allowed_mentions=NONE)
            if res == 'already_verified':
                return await i.followup.send('Člen již má ověřenou roli `Community`.', ephemeral=True, allowed_mentions=NONE)
            if res != 'granted':
                return await i.followup.send('Přidělení role nebylo jednoznačně potvrzeno readbackem. Ověř ručně.', ephemeral=True, allowed_mentions=NONE)
            await i.followup.send(f'Ruční ověření dokončeno pro **{safe_text(clen.display_name, 80)}**.', ephemeral=True, allowed_mentions=NONE)

        @group.command(name='politika', description='Vlastník: ověřit a uložit skutečnou politiku Community')
        @app_commands.describe(kompaktni='Kompatibilita se starším příkazem; vždy se kontrolují všechny zachované služby',lab_aktivni='Je Open Lab skutečně otevřený?',ulozit='Uložit ověřenou politiku (bez aktivace)')
        async def policy_cmd(i: discord.Interaction, kompaktni: bool = True, lab_aktivni: bool = False, ulozit: bool = False):
            if not is_owner(i):return await respond(i,'Pouze vlastník serveru.')
            await i.response.defer(ephemeral=True,thinking=True)
            try:
                if self.store.state()['enabled'] or self.store.state()['enforce_commands']:
                    raise ValueError('Před změnou politiky vypni ověřovací bránu.')
                g=await asyncio.wait_for(self.bot.fetch_guild(self.guild_id),timeout=20)
                if g.id!=self.guild_id or g.owner_id!=i.user.id:raise ValueError('Vlastnictví se změnilo.')
                owner=await asyncio.wait_for(g.fetch_member(i.user.id),timeout=20)
                if owner.id!=i.user.id or owner.bot or owner.pending or owner.is_timed_out():raise ValueError('Vlastník není ověřen.')
                role_rows=await asyncio.wait_for(g.fetch_roles(),timeout=30)
                channel_rows=await asyncio.wait_for(g.fetch_channels(),timeout=30)
                roles={r.id:r for r in role_rows};channels={c.id:c for c in channel_rows}
                if len(roles)!=len(role_rows) or len(channels)!=len(channel_rows):raise ValueError('Nejednoznačná inventura.')
                smap=self.state.data['objects'] if hasattr(self.state,'data') else dict(self.state)
                pol=observed_grant_policy(g.id,g.owner_id,self.roles,self.channels,smap,roles,channels,lab_enabled=lab_aktivni)
                me=await asyncio.wait_for(g.fetch_member(self.bot.user.id),timeout=20)
                findings=bot_grant_findings(g.id,self.roles,roles,me,self.bot.user.id)
                if findings:raise ValueError(findings[0])
                ob=_plan_onboarding(await _fetch_onboarding_safe(g,timeout=90),self.roles,self.channels,smap)
                if not ob['available'] or ob['protected_role_bypasses'] or ob['community_bypass_detected']:
                    raise ValueError('Nativní onboarding není bezpečně ověřen.')
                if ulozit:
                    if self.store.state()['enabled'] or self.store.state()['enforce_commands']:
                        raise ValueError('Režim ověřování se mezitím změnil.')
                    self.store.save_policy(pol,i.user.id)
            except ValueError as exc:
                return await i.followup.send('GrantPolicy nelze uložit: '+safe_text(exc,300),ephemeral=True,allowed_mentions=NONE)
            except (discord.HTTPException,asyncio.TimeoutError,TypeError,AttributeError,KeyError):
                return await i.followup.send('GrantPolicy nelze ověřit. Žádné změny nebyly provedeny.',ephemeral=True,allowed_mentions=NONE)
            if not ulozit:
                return await i.followup.send(
                    f'Náhled skutečné GrantPolicy: {len(pol.community_acl)} ACL záznamů, všechny zachované služby zkontrolovány. Pro uložení zopakuj s ulozit:True. Ověřování zůstane vypnuté.',
                    ephemeral=True,allowed_mentions=NONE)
            await i.followup.send(view=self.status_view(),ephemeral=True,allowed_mentions=NONE)

        @group.command(name='kanal', description='Vlastník: schválit nový komunitní kanál bez změny jeho práv')
        async def adopt_channel(i:discord.Interaction,kanal:discord.TextChannel|discord.ForumChannel,potvrdit:bool=False):
            if not is_owner(i):return await respond(i,'Pouze vlastník serveru.')
            await i.response.defer(ephemeral=True,thinking=True)
            async with self.launch_lock:
                async with self.grant_adapter.lock:
                    try:
                        g=await asyncio.wait_for(self.bot.fetch_guild(self.guild_id),timeout=15)
                        if g.id!=self.guild_id or g.owner_id!=i.user.id:raise ValueError('Vlastnictví se změnilo.')
                        owner=await asyncio.wait_for(g.fetch_member(i.user.id),timeout=15)
                        if owner.id!=g.owner_id or owner.bot or owner.pending or owner.is_timed_out():raise ValueError('Vlastníka nelze ověřit.')
                        p=self.active_policy()
                        if p is None or p.owner_id!=g.owner_id:raise ValueError('Nejprve aktivuj ověření.')
                        rr=await asyncio.wait_for(g.fetch_roles(),timeout=20)
                        roles={r.id:r for r in rr};role=roles.get(p.role_id)
                        if role is None or role.managed or role.permissions.value&~COMMUNITY_GLOBAL_BITS:raise ValueError('Community obsahuje privilegovaná práva.')
                        cc=await asyncio.wait_for(g.fetch_channels(),timeout=20);channels={c.id:c for c in cc}
                        if len(channels)!=len(cc) or len(roles)!=len(rr):raise ValueError('Nejednoznačná inventura.')
                        ch=channels.get(kanal.id)
                        protected=set(self.channels.values())|set(self.state.data['objects'].values())
                        if ch is None or ch.id in protected or not isinstance(ch,(discord.TextChannel,discord.ForumChannel)):
                            raise ValueError('Vyber vlastní nový textový nebo fórový kanál, nikoli spravovanou službu.')
                        # Only categories already used by the canonical public channels.
                        public_categories={getattr(channels[cid],'category_id',None) for k,cid in self.channels.items() if k in KEEP-{'welcome','rules','labaccess'} and cid in channels}
                        if getattr(ch,'category_id',None) is None or ch.category_id not in public_categories or not safe_public_channel(ch,p):
                            raise ValueError('Kanál musí být v komunitní kategorii, skrýt @everyone a povolit Community pouze běžná práva.')
                        row=community_row(ch,p)
                        acl=p.checked_acl();acl[ch.id]=row
                        from dataclasses import replace
                        new=replace(p,community_acl=tuple(sorted((cid,a,d) for cid,(a,d) in acl.items())),optional_channels=p.optional_channels|{ch.id})
                        check_channel_acl(channels.values(),new)
                        if potvrdit:self.store.save_policy(new,i.user.id)
                    except (ValueError,discord.HTTPException,asyncio.TimeoutError,TypeError,AttributeError,KeyError) as exc:
                        return await i.followup.send('Kanál nelze schválit: '+(safe_text(str(exc),250) if isinstance(exc,ValueError) else type(exc).__name__),ephemeral=True,allowed_mentions=NONE)
                    await i.followup.send(('Kanál schválen; verifikace zůstává aktivní. ' if potvrdit else 'Kanál lze schválit. Zopakuj s potvrdit:True. ')+ch.mention+' — žádné Discord ACL nebyly změněny.',ephemeral=True,allowed_mentions=NONE)

        @group.command(name='spustit', description='Vlastník: nastavit veřejný vstup a zapnout ověření')
        @app_commands.describe(potvrdit='Nastavit veřejné kanály, nahradit nativní onboarding ověřovacím panelem a aktivovat')
        async def launch_cmd(i:discord.Interaction,potvrdit:bool=False):
            if not is_owner(i):return await respond(i,'Pouze vlastník serveru.')
            if not potvrdit:
                return await respond(i,'Zapne ověření, skryje komunitní kanály před neověřenými členy, ponechá pravidla a Desk a vypne nativní Discord Onboarding. Stávající členové bez Community se mohou ověřit stejným panelem. Audit a interní kanály beze změny. Potvrď pomocí potvrdit:True.')
            await i.response.defer(ephemeral=True,thinking=True)
            async with self.launch_lock:
                try:
                    async with self.grant_adapter.lock:
                        if self.voice is not None:
                            async with self.voice.lock:result=await launch(self,i)
                        else:result=await launch(self,i)
                except (ValueError,discord.HTTPException,asyncio.TimeoutError,RuntimeError,AttributeError,KeyError) as exc:
                    LOG.warning('Verification launch failed: %s',type(exc).__name__)
                    return await i.followup.send('Spuštění nebylo potvrzeno: '+(safe_text(str(exc),400) if isinstance(exc,ValueError) else type(exc).__name__)+'. Ověř /overeni stav; nepovažuj server za ověřený.',ephemeral=True,allowed_mentions=NONE)
            await i.followup.send(f'Ověření je aktivní. Panel <#{result["welcome"]}> · upraveno {result["changed"]} kanálů. Členové bez Community mohou použít ověření; pravidla a Desk zůstávají dostupné.',ephemeral=True,allowed_mentions=NONE)

        @group.command(name='rezim', description='Vlastník: zapnout nebo vypnout ověřovací panel a příkazovou bránu')
        async def mode_cmd(i: discord.Interaction, zapnuto: bool, prikazy: bool = False, potvrdit: bool = False):
            if not is_owner(i):
                return await respond(i, 'Pouze vlastník serveru.')
            if (zapnuto or prikazy) and self.guild_id==GUILD:
                return await launch_cmd.callback(i,potvrdit)
            if not zapnuto and self.is_enabled() and self.guild_id==GUILD:
                return await respond(i,'Veřejná brána je již nastavena. Pro opravu nebo obnovení použij /overeni spustit potvrdit:True. Nevypínám samotný panel, aby noví členové nezůstali bez vstupu.')
            if not potvrdit:
                return await respond(
                    i,
                    f"Náhled režimu ověření: panel **{'ZAP' if zapnuto else 'VYP'}**, příkazová brána **{'ZAP' if prikazy else 'VYP'}**. "
                    'Před zapnutím ověř, že stávající členové mají roli `Community` a nativní onboarding ji neuděluje. '
                    'Pro uložení zopakuj s `potvrdit:True`.',
                )
            try:
                self.store.set_mode(i.user.id, enabled=zapnuto, enforce_commands=prikazy)
            except ValueError as exc:
                return await respond(i, str(exc))
            await i.response.send_message(view=self.status_view(), ephemeral=True, allowed_mentions=NONE)

        @group.command(name='panel', description='Vlastník: zveřejnit trvalý ověřovací panel ve vstupním kanálu')
        async def panel_cmd(i: discord.Interaction, potvrdit: bool = False):
            if not is_owner(i):
                return await respond(i, 'Pouze vlastník serveru.')

            cid = self.channels.get('welcome')
            ch = i.guild.get_channel(cid) if cid else None
            if not isinstance(ch, discord.TextChannel):
                return await respond(i, 'Vstupní kanál (`welcome`) nebyl nalezen.')
            rules_id = self.channels.get('rules')
            desk_id = self.state.get('panel') if hasattr(self.state, 'get') else None
            e = verification_panel_embed(rules_id, desk_id)
            if not potvrdit:
                return await i.response.send_message(
                    f'Náhled ověřovacího panelu pro {ch.mention}. Pro odeslání spusť znovu s `potvrdit:True`.',
                    embed=e, ephemeral=True, allowed_mentions=NONE,
                )
            await i.response.defer(ephemeral=True,thinking=True)
            async with self.launch_lock:
                try:m=await ensure_panel(self,ch)
                except (ValueError,discord.HTTPException,asyncio.TimeoutError) as exc:return await respond(i,'Panel nelze potvrdit: '+safe_text(str(exc),180))
            await respond(i, f'Ověřovací panel je v {ch.mention} (ID zprávy `{m.id}`).')

        self.bot.tree.add_command(group, guild=guild_obj)
        return group
