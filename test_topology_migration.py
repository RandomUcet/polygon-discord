"""Comprehensive regression tests for CYLAB 3.0.1 topology, ACL & onboarding migration."""
import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
import discord

from core import PUBLISH, CHANNEL_KEYS
from community_roles import ALLOWED as PROFILE_ALLOWED
from installer.config import PROMPTS as INSTALLER_PROMPTS
from topology_migration import (
    PUBLIC_LAYOUT,
    COMPACT_PRIMARY_LAYOUT,
    COMPACT_KEEP,
    ENTRY_ONLY_KEYS,
    ALWAYS_ACCESSIBLE_KEYS,
    ACTIVE_ROLE_CATALOG,
    ROLE_COLOR_POLICY,
    KEEP,
    REDIRECTS,
    PRIVATE_KEYS,
    PROTECTED_RUNTIME_KEYS,
    PRIVATE_RUNTIME_KEYS,
    CONSOLIDATION_TAGS,
    BASE_MOD,
    MANAGER,
    NEVER_MANAGER,
    PROTECTED_ROLES,
    ARCHIVE_TEXT_DENY,
    ARCHIVE_VOICE_DENY,
    audit_role_catalog,
    audit_runtime_dependencies,
    audit_entry_and_gate_overwrites,
    build_grant_policy,
    plan_migration,
    apply_migration,
    reconcile_migration,
    rollback_migration,
    format_plan_summary,
    _perm_mask,
    _norm_overwrites,
)
from verification_grant import VIEW as GRANT_VIEW_BIT


class FakeRole:
    def __init__(self, rid, name, position=1, permissions=0, managed=False, guild=None, color=0):
        self.id = rid
        self.name = name
        self.position = position
        self.permissions = discord.Permissions(permissions)
        self.color = discord.Color(color)
        self.managed = managed
        self.guild = guild
        self.edit_calls = 0

    async def edit(self, *, permissions=None, color=None, reason=None):
        if self.guild and self.guild.fail_on_role == self.id:
            raise RuntimeError('Simulated Discord role edit failure')
        if permissions is not None:
            self.permissions = discord.Permissions(permissions.value)
        if color is not None:
            self.color = discord.Color(color.value)
        self.edit_calls += 1


class FakeChannel:
    def __init__(self, cid, name, ch_type=discord.ChannelType.text, overwrites=None, tags=None, guild=None):
        self.id = cid
        self.name = name
        self.type = ch_type
        self.overwrites = dict(overwrites or {})
        self.available_tags = list(tags or [])
        self.guild = guild
        self.edit_calls = 0

    async def edit(self, *, overwrites=None, available_tags=None, name=None, reason=None):
        if self.guild and self.guild.fail_on_channel == self.id:
            raise RuntimeError('Simulated Discord channel edit failure')
        if overwrites is not None:
            self.overwrites = dict(overwrites)
        if available_tags is not None:
            self.available_tags = list(available_tags)
        if name is not None:self.name=name
        self.edit_calls += 1


class FakeGuild:
    def __init__(self, gid=100000000000000001, owner_id=900000000000000001, bot_id=800000000000000001):
        self.id = gid
        self.owner_id = owner_id
        self.bot_id = bot_id
        self.roles_by_id = {}
        self.channels_by_id = {}
        self.default_role = None
        self.onboarding_data = None
        self.bot_roles = []
        self.fail_on_role = None
        self.fail_on_channel = None
        self.onboarding_edit_calls = 0

    async def fetch_roles(self):
        return list(self.roles_by_id.values())

    async def fetch_channels(self):
        return list(self.channels_by_id.values())

    async def fetch_member(self, uid):
        return SimpleNamespace(id=uid, bot=(uid == self.bot_id), roles=list(self.bot_roles))

    async def onboarding(self):
        return self.onboarding_data

    async def edit_onboarding_exact(self, *, enabled, mode, default_channels, prompts, reason=None):
        self.onboarding_data = {
            'enabled': enabled,
            'mode': mode,
            'default_channel_ids': [c.id for c in default_channels],
            'prompts': json.loads(json.dumps(prompts)),
        }
        self.onboarding_edit_calls += 1


def build_realistic_fixture(*, with_onboarding_bypass=True, manager_extra_admin=False, hierarchy_inverted=False):
    """Build a synthetic 94-role + 48-channel + runtime-object + legacy onboarding fixture."""
    gid = 100000000000000001
    guild = FakeGuild(gid=gid)

    # @everyone role
    everyone = FakeRole(gid, '@everyone', position=0, permissions=0, guild=guild)
    guild.default_role = everyone
    guild.roles_by_id[gid] = everyone

    # Load all 94 catalog roles cleanly
    catalog = json.loads((Path(__file__).resolve().parent / 'installer' / 'roles.json').read_text(encoding='utf-8'))['roles']
    role_map = {}
    rid_base = 200000000000000000
    for idx, entry in enumerate(catalog, start=1):
        name = entry['name']
        rid = rid_base + idx
        role_map[name] = rid
        # Default positions descend from top of catalog
        pos = 120 - idx
        perm_val = 0
        if name == 'Moderator':
            perm_val = _perm_mask(BASE_MOD - {'ban_members'})  # Slightly stale to test diff
        elif name == 'Community Manager':
            perm_val = _perm_mask({'manage_events'})  # Missing moderator inheritance!
            if manager_extra_admin:
                perm_val |= _perm_mask({'administrator'})
        elif name == 'Administrator':
            perm_val = _perm_mask({'manage_guild'})
        r = FakeRole(rid, name, position=pos, permissions=perm_val, guild=guild)
        guild.roles_by_id[rid] = r

    if hierarchy_inverted:
        guild.roles_by_id[role_map['Moderator']].position = 115
        guild.roles_by_id[role_map['Community Manager']].position = 110

    # Bot managed role above Administrator/Manager/Moderator
    bot_role = FakeRole(rid_base + 500, 'CYLAB Bot', position=130, permissions=_perm_mask({'manage_roles', 'manage_channels'}), managed=True, guild=guild)
    guild.roles_by_id[bot_role.id] = bot_role
    guild.bot_roles = [bot_role]

    # Build all public, archive, and private channels
    channel_map = {}
    cid_base = 300000000000000000
    idx = 1
    forum_keys = {'help', 'suggestions', 'archive', 'challenges', 'projects', 'opportunities'}
    voice_keys = {'lobby', 'talks', 'workroom', 'staffvoice'}
    all_keys = sorted(KEEP | set(REDIRECTS.keys()) | PRIVATE_KEYS | set(CHANNEL_KEYS))
    for key in all_keys:
        cid = cid_base + idx
        idx += 1
        channel_map[key] = cid
        ctype = (
            discord.ChannelType.forum if key in forum_keys
            else discord.ChannelType.voice if key in voice_keys
            else discord.ChannelType.text
        )
        ows = {}
        if key in PRIVATE_KEYS:
            ows[everyone] = discord.PermissionOverwrite(view_channel=False)
        else:
            ows[everyone] = discord.PermissionOverwrite(view_channel=True, read_message_history=True)
        tags = [SimpleNamespace(name='Projekt')] if key == 'projects' else [SimpleNamespace(name='Soutěž')] if key == 'opportunities' else []
        guild.channels_by_id[cid] = FakeChannel(cid, key, ch_type=ctype, overwrites=ows, tags=tags, guild=guild)

    # Runtime objects in state.json
    state_map = {}
    for rkey in sorted(PROTECTED_RUNTIME_KEYS):
        cid = cid_base + 500 + len(state_map)
        state_map[rkey] = cid
        ows = {}
        if rkey in PRIVATE_RUNTIME_KEYS:
            ows[everyone] = discord.PermissionOverwrite(view_channel=False)
        else:
            ows[everyone] = discord.PermissionOverwrite(view_channel=True)
        guild.channels_by_id[cid] = FakeChannel(cid, f'rt-{rkey}', ch_type=discord.ChannelType.text, overwrites=ows, guild=guild)

    # Add an unmanaged custom channel (must remain completely untouched!)
    unmanaged_id = cid_base + 999
    guild.channels_by_id[unmanaged_id] = FakeChannel(
        unmanaged_id, 'custom-legacy-room', overwrites={everyone: discord.PermissionOverwrite(view_channel=True)}, guild=guild
    )

    # Native Discord Onboarding with legacy Community bypass and archived channel references
    prompts = [
        {
            'id': 1,
            'title': 'Jak se chceš zapojit?',
            'options': [
                {
                    'id': 11,
                    'title': 'Člen komunity',
                    'role_ids': [role_map['Community']] if with_onboarding_bypass else [],
                    'channel_ids': [],
                },
                {
                    'id': 12,
                    'title': 'Učím se',
                    'role_ids': [role_map['Enthusiast']],
                    'channel_ids': [channel_map['schools'], channel_map['show']],
                },
            ],
        },
        {
            'id': 2,
            'title': 'Co tě zajímá?',
            'options': [
                {
                    'id': 21,
                    'title': 'Vývoj a CCT',
                    'role_ids': [role_map['Software Development']],
                    'channel_ids': [channel_map['development'], channel_map['cct']],
                },
            ],
        },
    ]
    if not with_onboarding_bypass:
        prompts[0]['options'] = [prompts[0]['options'][1]]

    guild.onboarding_data = {
        'enabled': True,
        'mode': 0,
        'default_channel_ids': [channel_map['welcome'], channel_map['rules'], channel_map['intro'], channel_map['general']],
        'prompts': prompts,
    }
    return guild, role_map, channel_map, state_map, unmanaged_id


class TopologyMigrationTests(unittest.TestCase):
    def test_permission_inheritance_and_no_platform_admin_for_manager(self):
        guild, role_map, channel_map, state_map, _ = build_realistic_fixture()
        plan = plan_migration(
            guild.id, 130, role_map, channel_map, state_map,
            guild.roles_by_id, guild.channels_by_id, guild.onboarding_data,
            stage='stage1',
        )
        self.assertEqual(plan['status'], 'ready')
        self.assertEqual(plan['blockers'], [])
        by_role = {x['role']: x for x in plan['role_changes']}
        self.assertIn('Community Manager', by_role)
        mgr = by_role['Community Manager']
        after_perms = {n for n, v in discord.Permissions(mgr['after_mask']) if v}
        # Community Manager inherits ALL Moderator permissions + event management
        self.assertTrue(BASE_MOD < after_perms)
        self.assertIn('manage_events', after_perms)
        self.assertIn('create_events', after_perms)
        # Strictly zero platform administration permissions
        self.assertFalse(after_perms & NEVER_MANAGER)

    def test_role_escalation_and_hierarchy_guards(self):
        # 1. Manager currently holds unexpected administrator -> flagged for explicit removal (never kept)
        guild, role_map, channel_map, state_map, _ = build_realistic_fixture(manager_extra_admin=True)
        plan = plan_migration(
            guild.id, 130, role_map, channel_map, state_map,
            guild.roles_by_id, guild.channels_by_id, guild.onboarding_data,
        )
        mgr = next(x for x in plan['role_changes'] if x['role'] == 'Community Manager')
        self.assertIn('administrator', mgr['remove'])
        self.assertFalse(discord.Permissions(mgr['after_mask']).administrator)

        # 2. Hierarchy inversion (Moderator >= Community Manager) blocks migration
        g_inv, rm, cm, sm, _ = build_realistic_fixture(hierarchy_inverted=True)
        p_inv = plan_migration(g_inv.id, 130, rm, cm, sm, g_inv.roles_by_id, g_inv.channels_by_id, g_inv.onboarding_data)
        self.assertEqual(p_inv['status'], 'blocked')
        self.assertTrue(any('governance_hierarchy_order' in b for b in p_inv['blockers']))

        # 3. Bot top role below Community Manager blocks migration
        g_low, rm, cm, sm, _ = build_realistic_fixture()
        p_low = plan_migration(g_low.id, 10, rm, cm, sm, g_low.roles_by_id, g_low.channels_by_id, g_low.onboarding_data)
        self.assertEqual(p_low['status'], 'blocked')
        self.assertTrue(any('role_above_bot' in b for b in p_low['blockers']))

        # 4. Self-selected profile role with non-zero global permissions blocks migration
        g_prof, rm, cm, sm, _ = build_realistic_fixture()
        g_prof.roles_by_id[rm['Linux']].permissions = discord.Permissions(manage_channels=True)
        p_prof = plan_migration(g_prof.id, 130, rm, cm, sm, g_prof.roles_by_id, g_prof.channels_by_id, g_prof.onboarding_data)
        self.assertEqual(p_prof['status'], 'blocked')
        self.assertTrue(any('profile_role_escalation:Linux' in b for b in p_prof['blockers']))

    def test_unavailable_onboarding_blocks_both_stages_and_no_mutation(self):
        guild, rm, cm, sm, _ = build_realistic_fixture()
        guild.onboarding_data = None
        for stage in ('stage1','stage2'):
            plan=plan_migration(guild.id,130,rm,cm,sm,guild.roles_by_id,guild.channels_by_id,None,stage=stage,existing_members_reviewed=True)
            self.assertIn('native_onboarding_unavailable',plan['blockers'])
            self.assertFalse(plan['stage2_gate_ready'])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'backup.json'
            async def go():
                with self.assertRaises(ValueError):
                    await apply_migration(guild,guild.owner_id,guild.bot_id,rm,cm,sm,path,expected_plan_hash='x')
                with self.assertRaises(ValueError):
                    await apply_migration(guild,guild.owner_id,guild.bot_id,rm,cm,sm,path,expected_plan_hash='x',stage='stage2',existing_members_reviewed=True)
            asyncio.run(go())
            self.assertFalse(path.exists())
        self.assertEqual(guild.onboarding_edit_calls,0)
    def test_public_onboarding_api_and_raw_ids_not_cached_resolution(self):
        from topology_migration import _fetch_onboarding_safe,_plan_onboarding
        guild,rm,cm,sm,_=build_realistic_fixture()
        ob=SimpleNamespace(guild=guild,enabled=True,mode=discord.OnboardingMode.default,
            default_channel_ids={cm['general'],cm['intro']},
            default_channels=[SimpleNamespace(id=cm['general'])],
            prompts=[SimpleNamespace(id=1,title='Test',type=discord.OnboardingPromptType.multiple_choice,
                single_select=False,required=False,in_onboarding=True,options=[
                    SimpleNamespace(id=2,title='Test',description=None,role_ids={rm['Community'],rm['Linux']},
                        roles=[SimpleNamespace(id=rm['Linux'])],channel_ids={cm['intro'],cm['general']},
                        channels=[SimpleNamespace(id=cm['general'])])])])
        async def fetch():return ob
        guild.onboarding=fetch
        actual=asyncio.run(_fetch_onboarding_safe(guild))
        self.assertIs(actual,ob)
        plan=_plan_onboarding(actual,rm,cm,sm)
        self.assertTrue(plan['community_bypass_detected'])
        self.assertIn(cm['intro'],plan['before']['default_channel_ids'])
        self.assertIn(cm['intro'],plan['before']['prompts'][0]['options'][0]['channel_ids'])
    def test_missing_exact_writer_blocks_before_any_mutation(self):
        guild,rm,cm,sm,_=build_realistic_fixture()
        plan=plan_migration(guild.id,130,rm,cm,sm,guild.roles_by_id,guild.channels_by_id,guild.onboarding_data)
        guild.edit_onboarding_exact=None
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'backup.json'
            async def go():
                with self.assertRaises(ValueError):
                    await apply_migration(guild,guild.owner_id,guild.bot_id,rm,cm,sm,path,expected_plan_hash=plan['plan_hash'])
            asyncio.run(go())
            self.assertFalse(path.exists())
        self.assertEqual(guild.onboarding_edit_calls,0)
        self.assertTrue(all(r.edit_calls==0 for r in guild.roles_by_id.values()))
        self.assertTrue(all(c.edit_calls==0 for c in guild.channels_by_id.values()))
    def test_native_onboarding_bypass_detection_cleanup_and_stage2_gate(self):
        guild, role_map, channel_map, state_map, _ = build_realistic_fixture(with_onboarding_bypass=True)
        # Stage 1 detects Community bypass and plans removal + channel retargeting
        p1 = plan_migration(
            guild.id, 130, role_map, channel_map, state_map,
            guild.roles_by_id, guild.channels_by_id, guild.onboarding_data, stage='stage1',
        )
        self.assertTrue(p1['onboarding']['community_bypass_detected'])
        self.assertFalse(p1['stage2_gate_ready'])
        self.assertIn('native_onboarding_self_assigns_community_or_protected_role', p1['stage2_gate_blockers'])
        self.assertIn('existing_members_migration_not_confirmed', p1['stage2_gate_blockers'])

        # Planned onboarding after-state must have ZERO Community role IDs and ZERO archived channel IDs
        after_ob = p1['onboarding']['after']
        self.assertNotIn(channel_map['intro'], after_ob['default_channel_ids'])
        self.assertIn(channel_map['general'], after_ob['default_channel_ids'])
        for prompt in after_ob['prompts']:
            for opt in prompt['options']:
                self.assertNotIn(role_map['Community'], opt['role_ids'])
                self.assertNotIn(channel_map['schools'], opt['channel_ids'])
                self.assertNotIn(channel_map['show'], opt['channel_ids'])
                self.assertNotIn(channel_map['development'], opt['channel_ids'])
                self.assertNotIn(channel_map['cct'], opt['channel_ids'])

        # Stage 2 MUST be strictly blocked while onboarding bypass is active, even if existing_members_reviewed=True
        p2_blocked = plan_migration(
            guild.id, 130, role_map, channel_map, state_map,
            guild.roles_by_id, guild.channels_by_id, guild.onboarding_data,
            stage='stage2', existing_members_reviewed=True,
        )
        self.assertEqual(p2_blocked['status'], 'blocked')
        self.assertIn('native_onboarding_self_assigns_community_or_protected_role', p2_blocked['blockers'])

        # Stage 2 MUST also be blocked if onboarding bypass is gone but existing_members_reviewed=False
        g_clean, rm, cm, sm, _ = build_realistic_fixture(with_onboarding_bypass=False)
        p2_unreviewed = plan_migration(
            g_clean.id, 130, rm, cm, sm, g_clean.roles_by_id, g_clean.channels_by_id, g_clean.onboarding_data,
            stage='stage2', existing_members_reviewed=False,
        )
        self.assertEqual(p2_unreviewed['status'], 'blocked')
        self.assertIn('existing_members_migration_not_confirmed', p2_unreviewed['stage2_gate_blockers'])

        # Once bypass is removed AND existing_members_reviewed=True, Stage 2 becomes ready
        p2_ok = plan_migration(
            g_clean.id, 130, rm, cm, sm, g_clean.roles_by_id, g_clean.channels_by_id, g_clean.onboarding_data,
            stage='stage2', existing_members_reviewed=True,
        )
        self.assertEqual(p2_ok['status'], 'ready')
        self.assertTrue(p2_ok['stage2_gate_ready'])
        self.assertTrue(any(c['kind'] == 'verification_gate_acl' for c in p2_ok['channel_changes']))

    def test_installer_config_and_roles_json_prevent_community_self_assignment(self):
        # Regression check: installer onboarding prompts must never self-assign Community or archived channels
        archived = set(REDIRECTS.keys())
        for _, _, options in INSTALLER_PROMPTS:
            for _, role_names, ch_keys in options:
                self.assertNotIn('Community', role_names)
                self.assertFalse(set(role_names) & PROTECTED_ROLES)
                self.assertFalse(set(ch_keys) & archived)
        catalog = json.loads((Path(__file__).resolve().parent / 'installer' / 'roles.json').read_text(encoding='utf-8'))['roles']
        comm = next(r for r in catalog if r['name'] == 'Community')
        self.assertEqual(comm['assignment'], 'verified')

    def test_private_channel_isolation_and_preservation_of_existing_members(self):
        guild, role_map, channel_map, state_map, unmanaged_id = build_realistic_fixture()
        plan = plan_migration(
            guild.id, 130, role_map, channel_map, state_map,
            guild.roles_by_id, guild.channels_by_id, guild.onboarding_data,
        )
        self.assertEqual(plan['delete_count'], 0)
        self.assertEqual(plan['private_isolation_findings'], [])
        self.assertIn(unmanaged_id, plan['channels_summary']['unmanaged_channel_ids'])

        # Every archive change in Stage 1 preserves read access (never denies view_channel or read_message_history)
        archive_changes = [c for c in plan['channel_changes'] if c['kind'] == 'archive_readonly']
        self.assertEqual(len(archive_changes), 11)
        for ch_change in archive_changes:
            ev_ow = next(o for o in ch_change['after_overwrites'] if o['id'] == guild.id)
            deny = discord.Permissions(ev_ow['deny'])
            self.assertFalse(deny.view_channel)
            self.assertFalse(deny.read_message_history)
            if ch_change['key'] in ('talks', 'workroom'):
                for bit in ARCHIVE_VOICE_DENY:
                    self.assertTrue(getattr(deny, bit))
            else:
                for bit in ARCHIVE_TEXT_DENY:
                    self.assertTrue(getattr(deny, bit))

        # Now inject a private channel isolation violation: grant Community allow on 'cylab'
        cylab_ch = guild.channels_by_id[channel_map['cylab']]
        cylab_ch.overwrites[guild.roles_by_id[role_map['Community']]] = discord.PermissionOverwrite(view_channel=True)
        bad_plan = plan_migration(
            guild.id, 130, role_map, channel_map, state_map,
            guild.roles_by_id, guild.channels_by_id, guild.onboarding_data,
        )
        self.assertEqual(bad_plan['status'], 'blocked')
        self.assertTrue(any(f['channel_key'] == 'cylab' and f['issue'] == 'public_or_profile_role_granted_private_access' for f in bad_plan['private_isolation_findings']))

        # Also test missing @everyone view_channel=False on private ticket log
        g2, rm2, cm2, sm2, _ = build_realistic_fixture()
        g2.channels_by_id[sm2['ticketlog']].overwrites[g2.default_role] = discord.PermissionOverwrite(view_channel=True)
        bad2 = plan_migration(g2.id, 130, rm2, cm2, sm2, g2.roles_by_id, g2.channels_by_id, g2.onboarding_data)
        self.assertEqual(bad2['status'], 'blocked')
        self.assertTrue(any(f['channel_key'] == 'ticketlog' and f['issue'] == 'missing_everyone_view_deny' for f in bad2['private_isolation_findings']))

    def test_owner_only_fresh_hash_apply_repeat_run_and_rollback(self):
        async def run():
            guild, role_map, channel_map, state_map, unmanaged_id = build_realistic_fixture()
            orig_unmanaged_ows = _norm_overwrites(guild.channels_by_id[unmanaged_id])
            orig_cylab_ows = _norm_overwrites(guild.channels_by_id[channel_map['cylab']])
            orig_mgr_mask = guild.roles_by_id[role_map['Community Manager']].permissions.value
            orig_ob = json.loads(json.dumps(guild.onboarding_data))

            plan = plan_migration(
                guild.id, 130, role_map, channel_map, state_map,
                guild.roles_by_id, guild.channels_by_id, guild.onboarding_data,
            )
            with tempfile.TemporaryDirectory() as tmp:
                bpath = Path(tmp) / 'migration-backup.json'

                # Non-owner MUST be denied
                with self.assertRaises(PermissionError):
                    await apply_migration(
                        guild, actor_id=12345, bot_id=guild.bot_id,
                        role_map=role_map, channel_map=channel_map, state_map=state_map,
                        backup_path=bpath, expected_plan_hash=plan['plan_hash'],
                    )
                self.assertFalse(bpath.exists())

                # Stale plan hash MUST be denied
                with self.assertRaises(ValueError):
                    await apply_migration(
                        guild, actor_id=guild.owner_id, bot_id=guild.bot_id,
                        role_map=role_map, channel_map=channel_map, state_map=state_map,
                        backup_path=bpath, expected_plan_hash='0' * 64,
                    )

                # Valid owner apply succeeds and writes 0o600 backup
                res = await apply_migration(
                    guild, actor_id=guild.owner_id, bot_id=guild.bot_id,
                    role_map=role_map, channel_map=channel_map, state_map=state_map,
                    backup_path=bpath, expected_plan_hash=plan['plan_hash'],
                )
                self.assertEqual(res['status'], 'applied')
                self.assertGreater(res['applied'], 0)
                self.assertEqual(os.stat(bpath).st_mode & 0o777, 0o600)

                # Unmanaged and private channels were NEVER touched
                self.assertEqual(guild.channels_by_id[unmanaged_id].edit_calls, 0)
                self.assertEqual(_norm_overwrites(guild.channels_by_id[unmanaged_id]), orig_unmanaged_ows)
                self.assertEqual(guild.channels_by_id[channel_map['cylab']].edit_calls, 0)
                self.assertEqual(_norm_overwrites(guild.channels_by_id[channel_map['cylab']]), orig_cylab_ows)

                # Additive forum tags applied cleanly
                proj_tags = {t.name for t in guild.channels_by_id[channel_map['projects']].available_tags}
                self.assertTrue(set(CONSOLIDATION_TAGS['projects']) <= proj_tags)
                self.assertIn('Projekt', proj_tags)  # Existing tag preserved

                # Repeat-run safety (idempotency): re-plan shows 0 changes, re-apply makes 0 Discord writes
                plan2 = plan_migration(
                    guild.id, 130, role_map, channel_map, state_map,
                    guild.roles_by_id, guild.channels_by_id, guild.onboarding_data,
                )
                self.assertEqual(plan2['status'], 'already_current')
                self.assertEqual(plan2['changes_count'], 0)
                self.assertFalse(plan2['onboarding']['community_bypass_detected'])
                ob_edits_before = guild.onboarding_edit_calls
                res2 = await apply_migration(
                    guild, actor_id=guild.owner_id, bot_id=guild.bot_id,
                    role_map=role_map, channel_map=channel_map, state_map=state_map,
                    backup_path=Path(tmp) / 'second.json', expected_plan_hash=plan2['plan_hash'],
                )
                self.assertEqual(res2['status'], 'already_current')
                self.assertEqual(res2['applied'], 0)
                self.assertEqual(guild.onboarding_edit_calls, ob_edits_before)

                # Reconcile shows every object is 'applied'
                rec = await reconcile_migration(guild, bpath)
                self.assertEqual(rec['onboarding'], 'applied')
                self.assertTrue(all(x['state'] == 'applied' for x in rec['roles']))
                self.assertTrue(all(x['state'] == 'applied' for x in rec['channels']))

                # Non-owner rollback denied
                with self.assertRaises(PermissionError):
                    await rollback_migration(guild, actor_id=12345, backup_path=bpath)

                # Owner rollback deterministically restores exact pre-change state!
                rb = await rollback_migration(guild, actor_id=guild.owner_id, backup_path=bpath)
                self.assertEqual(rb['status'], 'rolled_back')
                self.assertTrue(rb['restored_onboarding'])
                self.assertEqual(guild.roles_by_id[role_map['Community Manager']].permissions.value, orig_mgr_mask)
                self.assertEqual(guild.onboarding_data, plan['onboarding']['before'])

                rec_after_rb = await reconcile_migration(guild, bpath)
                self.assertEqual(rec_after_rb['onboarding'], 'still_original')
                self.assertTrue(all(x['state'] == 'still_original' for x in rec_after_rb['roles']))
                self.assertTrue(all(x['state'] == 'still_original' for x in rec_after_rb['channels']))

        asyncio.run(run())

    def test_partial_failure_reconciliation_and_recovery(self):
        async def run():
            guild, role_map, channel_map, state_map, _ = build_realistic_fixture()
            # Fail on the 3rd archived channel mid-apply
            fail_cid = channel_map['off']
            guild.fail_on_channel = fail_cid
            plan = plan_migration(
                guild.id, 130, role_map, channel_map, state_map,
                guild.roles_by_id, guild.channels_by_id, guild.onboarding_data,
            )
            with tempfile.TemporaryDirectory() as tmp:
                bpath = Path(tmp) / 'partial-backup.json'
                res = await apply_migration(
                    guild, actor_id=guild.owner_id, bot_id=guild.bot_id,
                    role_map=role_map, channel_map=channel_map, state_map=state_map,
                    backup_path=bpath, expected_plan_hash=plan['plan_hash'],
                )
                self.assertEqual(res['status'], 'partial_failure')
                self.assertTrue(bpath.exists())

                # Simulate external manual drift on Moderator role
                guild.roles_by_id[role_map['Moderator']].permissions = discord.Permissions(send_messages=True)
                rec = await reconcile_migration(guild, bpath)
                self.assertEqual(rec['onboarding'], 'applied')
                by_role = {x['role']: x['state'] for x in rec['roles']}
                self.assertEqual(by_role['Community Manager'], 'applied')
                self.assertEqual(by_role['Moderator'], 'drifted')
                by_ch = {x['key']: x['state'] for x in rec['channels']}
                self.assertEqual(by_ch['off'], 'still_original')
                self.assertIn('applied', by_ch.values())

                # Rollback recovers cleanly even after partial failure + drift
                guild.fail_on_channel = None
                rb = await rollback_migration(guild, actor_id=guild.owner_id, backup_path=bpath)
                self.assertEqual(rb['status'], 'rolled_back')
                rec2 = await reconcile_migration(guild, bpath)
                self.assertTrue(all(x['state'] == 'still_original' for x in rec2['roles']))
                self.assertTrue(all(x['state'] == 'still_original' for x in rec2['channels']))

        asyncio.run(run())

    def test_role_catalog_audit_runtime_audit_and_summary_formatting(self):
        guild, role_map, channel_map, state_map, _ = build_realistic_fixture()
        # Add an unknown live role to verify detection
        guild.roles_by_id[999999999999999999] = FakeRole(999999999999999999, 'Legacy Unmapped', position=2, guild=guild)
        audit = audit_role_catalog(role_map, guild.roles_by_id, guild.channels_by_id)
        self.assertEqual(audit['catalog_total'], 94)
        self.assertEqual(audit['delete_count'], 0)
        self.assertEqual(len(audit['decorative_separators']), 8)
        self.assertIn('Pizza Division', [r['name'] for r in audit['novelty_roles']])
        unmanaged_unknown = [r for r in audit['unknown_live_roles'] if not r['managed']]
        self.assertEqual([r['name'] for r in unmanaged_unknown], ['Legacy Unmapped'])

        rt = audit_runtime_dependencies(channel_map, state_map, guild.channels_by_id)
        self.assertTrue(rt['publishers_ok'])
        self.assertTrue(rt['core_keys_ok'])
        self.assertIn('general', rt['recognition_active_sources'])
        self.assertEqual(set(rt['private_channels_present']), PRIVATE_KEYS)
        self.assertFalse(any(i['blocking'] for i in rt['issues']))

        plan = plan_migration(
            guild.id, 130, role_map, channel_map, state_map,
            guild.roles_by_id, guild.channels_by_id, guild.onboarding_data,
        )
        summary = format_plan_summary(plan)
        self.assertIn('CYLAB 3.0.1', summary)
        self.assertIn('Smazání: 0', summary)
        self.assertIn('Community Manager', summary)
        self.assertIn('Fáze 2 (ověřovací brána): BLOKOVÁNO', summary)

    def test_discord_http_exact_onboarding_preserves_ids_emojis_and_compact_hiding(self):
        async def run():
            guild, role_map, channel_map, state_map, _ = build_realistic_fixture(with_onboarding_bypass=True)
            # Attach custom emoji metadata to surviving onboarding option AND use real HTTPClient wire path (no edit_onboarding_exact shortcut!)
            guild.onboarding_data['prompts'][0]['options'][1]['emoji_id'] = '123456789012345678'
            guild.onboarding_data['prompts'][0]['options'][1]['emoji_name'] = 'cylab_y'
            guild.onboarding_data['prompts'][0]['options'][1]['emoji_animated'] = False
            guild.edit_onboarding_exact = None

            wire_store = {'data': json.loads(json.dumps(guild.onboarding_data))}
            wire_calls = []

            async def get_guild_onboarding(gid):
                return json.loads(json.dumps(wire_store['data']))

            async def edit_guild_onboarding(gid, *, prompts, default_channel_ids, enabled, mode, reason):
                wire_calls.append({'prompts': prompts, 'default_channel_ids': default_channel_ids, 'enabled': enabled, 'mode': mode})
                wire_store['data'] = {
                    'guild_id': str(gid),
                    'enabled': enabled,
                    'mode': mode,
                    'default_channel_ids': default_channel_ids,
                    'prompts': prompts,
                }

            guild._state = SimpleNamespace(http=SimpleNamespace(
                get_guild_onboarding=get_guild_onboarding,
                edit_guild_onboarding=edit_guild_onboarding,
            ))

            # Compact mode ACTUALLY hides obsolete 11 channels (archive_hidden) + optional secondary channels!
            plan = plan_migration(
                guild.id, 130, role_map, channel_map, state_map,
                guild.roles_by_id, guild.channels_by_id, wire_store['data'],
                stage='stage1', compact=True, hide_secondary=True, lab_enabled=False,
            )
            self.assertEqual(plan['status'], 'ready')
            hidden = [c for c in plan['channel_changes'] if c['kind'] == 'archive_hidden']
            self.assertEqual(len(hidden), 11)
            sec_hidden = [c for c in plan['channel_changes'] if c['kind'] == 'secondary_hidden']
            self.assertEqual(len(sec_hidden), 3)
            # Verify view_channel is denied on hidden obsolete channels
            ev_ow = next(o for o in hidden[0]['after_overwrites'] if o['id'] == guild.id)
            self.assertTrue(discord.Permissions(ev_ow['deny']).view_channel)

            with tempfile.TemporaryDirectory() as tmp:
                bpath = Path(tmp) / 'http-exact-backup.json'
                res = await apply_migration(
                    guild, actor_id=guild.owner_id, bot_id=guild.bot_id,
                    role_map=role_map, channel_map=channel_map, state_map=state_map,
                    backup_path=bpath, expected_plan_hash=plan['plan_hash'],
                    stage='stage1', compact=True, hide_secondary=True, lab_enabled=False,
                )
                self.assertEqual(res['status'], 'applied')
                self.assertEqual(len(wire_calls), 1)
                # Exact prompt ID, option ID, and emoji metadata preserved as Discord wire strings!
                sent_prompt = wire_calls[0]['prompts'][0]
                self.assertEqual(sent_prompt['id'], '1')
                self.assertEqual(len(sent_prompt['options']), 1)  # Community bypass option removed
                kept_opt = sent_prompt['options'][0]
                self.assertEqual(kept_opt['id'], '12')
                self.assertEqual(kept_opt['emoji_id'], '123456789012345678')
                self.assertEqual(kept_opt['emoji_name'], 'cylab_y')
                self.assertEqual(kept_opt['emoji_animated'], False)

                # Stage 2 now applies cleanly when verification_active=True AND existing_members_reviewed=True
                p2 = plan_migration(
                    guild.id, 130, role_map, channel_map, state_map,
                    guild.roles_by_id, guild.channels_by_id, wire_store['data'],
                    stage='stage2', existing_members_reviewed=True, compact=True, lab_enabled=False, owner_id=guild.owner_id,
                )
                self.assertEqual(p2['status'], 'ready')
                res2 = await apply_migration(
                    guild, actor_id=guild.owner_id, bot_id=guild.bot_id,
                    role_map=role_map, channel_map=channel_map, state_map=state_map,
                    backup_path=Path(tmp) / 'stage2-backup.json', expected_plan_hash=p2['plan_hash'],
                    stage='stage2', existing_members_reviewed=True, verification_active=True,
                    compact=True, lab_enabled=False,
                )
                self.assertEqual(res2['status'], 'applied')

                # Rollback Stage 1 restores exact pre-change onboarding including Community option & emojis!
                rb = await rollback_migration(guild, actor_id=guild.owner_id, backup_path=bpath)
                self.assertEqual(rb['status'], 'rolled_back')
                self.assertTrue(rb['restored_onboarding'])
                self.assertEqual(len(wire_store['data']['prompts'][0]['options']), 2)

        asyncio.run(run())

    def test_compact_topology_paused_open_lab_grant_policy_and_overwrite_audit(self):
        # 1. Compact launch topology sits squarely in 9-12 primary visible channels
        self.assertTrue(9 <= len(COMPACT_KEEP) <= 12)
        self.assertIn('rules', COMPACT_KEEP)
        self.assertNotIn('welcome', COMPACT_KEEP)
        self.assertNotIn('labaccess', COMPACT_KEEP)

        # 2. Clean onboarding + reviewed members -> Stage 2 builds valid GrantPolicy matching verification_grant.py
        guild, role_map, channel_map, state_map, _ = build_realistic_fixture(with_onboarding_bypass=False)
        plan = plan_migration(
            guild.id, 130, role_map, channel_map, state_map,
            guild.roles_by_id, guild.channels_by_id, guild.onboarding_data,
            stage='stage2', existing_members_reviewed=True,
            lab_enabled=False, compact=True, owner_id=guild.owner_id,
        )
        self.assertEqual(plan['status'], 'ready')
        self.assertTrue(plan['stage2_gate_ready'])
        # Open Lab is paused & hidden (not deleted)
        lab_ch = next(c for c in plan['channel_changes'] if c['key'] == 'labaccess')
        self.assertEqual(lab_ch['kind'], 'pause_hide_open_lab')
        # Verification-only welcome gets exact (welcome_id, 0, VIEW_CHANNEL) deny for Community
        welcome_ch = next(c for c in plan['channel_changes'] if c['key'] == 'welcome')
        self.assertEqual(welcome_ch['kind'], 'entry_only_hide_verified')
        comm_ow = next(o for o in welcome_ch['after_overwrites'] if o['id'] == role_map['Community'])
        self.assertEqual((comm_ow['allow'], comm_ow['deny']), (0, GRANT_VIEW_BIT))
        # GrantPolicy passes verification_grant.GrantPolicy.checked_acl() cleanly!
        gp = build_grant_policy(
            guild.id, guild.owner_id, role_map, channel_map, state_map,
            guild.channels_by_id, compact=True, lab_enabled=False,
        )
        acl = gp.checked_acl()
        self.assertEqual(acl[channel_map['welcome']], (0, GRANT_VIEW_BIT))
        self.assertNotIn(channel_map['rules'], acl)
        self.assertNotIn(state_map['panel'], acl)
        self.assertNotIn(channel_map['labaccess'], acl)

        # 3. Member overwrite on welcome defeats entry-only hide -> Stage 2 MUST be blocked!
        guild.channels_by_id[channel_map['welcome']].overwrites[discord.Object(id=777777, type=discord.Member)] = discord.PermissionOverwrite(view_channel=True)
        findings = audit_entry_and_gate_overwrites(
            guild.id, role_map, channel_map, state_map, guild.channels_by_id, compact=True, lab_enabled=False,
        )
        self.assertTrue(any(f['issue'] == 'member_overwrite_defeats_entry_hide' for f in findings))
        blocked = plan_migration(
            guild.id, 130, role_map, channel_map, state_map,
            guild.roles_by_id, guild.channels_by_id, guild.onboarding_data,
            stage='stage2', existing_members_reviewed=True,
            lab_enabled=False, compact=True, owner_id=guild.owner_id,
        )
        self.assertEqual(blocked['status'], 'blocked')
        self.assertFalse(blocked['stage2_gate_ready'])

    def test_active_role_catalog_and_reversible_readable_role_colors(self):
        async def run():
            # Active catalog target sits in 30-40 meaningful roles
            self.assertTrue(30 <= len(ACTIVE_ROLE_CATALOG) <= 40)
            # Zero dark graphite usernames in color policy or installer/roles.json
            for name, col in ROLE_COLOR_POLICY.items():
                self.assertNotEqual(col, 0x313131, f'Dark graphite color forbidden on {name}')
            catalog = json.loads((Path(__file__).resolve().parent / 'installer' / 'roles.json').read_text(encoding='utf-8'))['roles']
            for row in catalog:
                if row['assignment'] == 'self':
                    self.assertIsNone(row['color'], f"Profile role {row['name']} must stay neutral")
                if row['color']:
                    self.assertNotEqual(row['color'].lower(), '#313131')

            guild, role_map, channel_map, state_map, _ = build_realistic_fixture(with_onboarding_bypass=False)
            # Give Founder a legacy pastel color so color diff triggers cleanly
            guild.roles_by_id[role_map['Founder']].color = discord.Color(0xE5B968)
            plan = plan_migration(
                guild.id, 130, role_map, channel_map, state_map,
                guild.roles_by_id, guild.channels_by_id, guild.onboarding_data,
                include_role_colors=True,
            )
            self.assertTrue(any(c['role'] == 'Founder' and c['after_color'] == 0xF16521 for c in plan['role_color_changes']))
            with tempfile.TemporaryDirectory() as tmp:
                bpath = Path(tmp) / 'colors-backup.json'
                res = await apply_migration(
                    guild, actor_id=guild.owner_id, bot_id=guild.bot_id,
                    role_map=role_map, channel_map=channel_map, state_map=state_map,
                    backup_path=bpath, expected_plan_hash=plan['plan_hash'],
                    include_role_colors=True,
                )
                self.assertEqual(res['status'], 'applied')
                self.assertEqual(guild.roles_by_id[role_map['Founder']].color.value, 0xF16521)
                rec = await reconcile_migration(guild, bpath)
                self.assertTrue(all(x['state'] == 'applied' for x in rec['role_colors']))
                rb = await rollback_migration(guild, actor_id=guild.owner_id, backup_path=bpath)
                self.assertEqual(rb['status'], 'rolled_back')
                self.assertEqual(guild.roles_by_id[role_map['Founder']].color.value, 0xE5B968)

        asyncio.run(run())


if __name__ == '__main__':
    unittest.main()

class MigrationBoundaryTests(unittest.TestCase):
    def test_raw_acl_preserves_unresolved_role_and_member(self):
        def ow(id,role):return SimpleNamespace(id=id,allow=1024,deny=0,is_role=lambda:role,is_member=lambda:not role)
        ch=SimpleNamespace(overwrites={},_overwrites=[ow(10,True),ow(20,False)])
        self.assertEqual(_norm_overwrites(ch),[{'id':20,'type':'member','allow':1024,'deny':0},{'id':10,'type':'role','allow':1024,'deny':0}])
    def test_existing_backup_cannot_be_replaced(self):
        from topology_migration import _write_private
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'backup.json'
            _write_private(p,{'original':True},initial=True)
            with self.assertRaises(FileExistsError):_write_private(p,{'original':False},initial=True)
            self.assertEqual(json.loads(p.read_text()),{'original':True})

class CompactPresentationTests(unittest.TestCase):
    def test_exact_role_and_member_precedence(self):
        from topology_migration import effective_bits
        roles={1:FakeRole(1,'everyone',permissions=1024),2:FakeRole(2,'Community'),3:FakeRole(3,'Other')}
        acl=[{'id':1,'type':'role','allow':0,'deny':1024},{'id':2,'type':'role','allow':0,'deny':1024},{'id':3,'type':'role','allow':1024,'deny':0}]
        self.assertFalse(discord.Permissions(effective_bits(1,{2},roles,acl)).view_channel)
        self.assertTrue(discord.Permissions(effective_bits(1,{2,3},roles,acl)).view_channel)
        acl.append({'id':55,'type':'member','allow':0,'deny':1024})
        self.assertFalse(discord.Permissions(effective_bits(1,{2,3},roles,acl,55)).view_channel)
    def test_style_does_not_adopt_unknown_or_private_channels(self):
        from topology_migration import style_plan
        chans={1:FakeChannel(1,'atrium'),2:FakeChannel(2,'ticket-panel'),3:FakeChannel(3,'unknown'),4:FakeChannel(4,'secret')}
        result=style_plan({'general':1,'cyris':4},{'panel':2},chans)
        self.assertEqual([(x['id'],x['after_name']) for x in result],[(1,'komunita'),(2,'community-desk')])

class PresentationRolloutTests(unittest.TestCase):
    def test_presentation_preserves_mod_extras_and_defers_tags_onboarding(self):
        from topology_migration import presentation_plan
        guild,rm,cm,sm,_=build_realistic_fixture()
        guild.roles_by_id[guild.id].permissions=discord.Permissions(view_channel=True,send_messages=True)
        guild.roles_by_id[rm['Moderator']].permissions=discord.Permissions(_perm_mask(BASE_MOD|{'pin_messages','bypass_slowmode'}))
        guild.onboarding_data['enabled']=False
        p=plan_migration(guild.id,130,rm,cm,sm,guild.roles_by_id,guild.channels_by_id,guild.onboarding_data,compact=True,include_role_colors=True,include_channel_style=True)
        q=presentation_plan(p,guild.id,rm,cm,sm,guild.roles_by_id,guild.channels_by_id)
        self.assertNotEqual(p['plan_hash'],q['plan_hash'])
        self.assertEqual(q['tag_changes'],[])
        self.assertEqual(q['onboarding']['changes'],[])
        self.assertNotIn('Moderator',[x['role'] for x in q['role_changes']])
        manager=next(x for x in q['role_changes'] if x['role']=='Community Manager')
        self.assertTrue(discord.Permissions(manager['after_mask']).pin_messages)
        self.assertTrue(discord.Permissions(manager['after_mask']).bypass_slowmode)

class PresentationResumeTests(unittest.TestCase):
    def test_only_original_remaining_operations_are_allowed(self):
        from topology_migration import validate_presentation_resume
        role={'id':10,'before_mask':0,'after_mask':1024}
        style={'id':11,'before_name':'old','after_name':'new','acl':[]}
        original={'version':2,'presentation_only':True,'guild':1,'stage':'stage1','compact':True,'lab_enabled':False,'plan_hash':'original','onboarding':None,'tags':[],'roles':[role],'role_colors':[],'channels':[],'style':[style]}
        plan={'guild':1,'presentation_only':True,'lab_enabled':False,'role_changes':[],'role_color_changes':[],'channel_changes':[],'style_changes':[style]}
        roles={10:FakeRole(10,'done',permissions=1024)}
        channels={11:FakeChannel(11,'old')}
        self.assertEqual(validate_presentation_resume(original,plan,roles,channels,'original'),{'roles':0,'role_colors':0,'channels':0,'style':1})
        with self.assertRaises(ValueError):validate_presentation_resume(original,{**plan,'style_changes':[]},roles,channels,'original')
        with self.assertRaises(ValueError):validate_presentation_resume(original,plan,roles,channels,'other')
        roles[10].permissions=discord.Permissions(2048)
        with self.assertRaises(ValueError):validate_presentation_resume(original,plan,roles,channels,'original')
