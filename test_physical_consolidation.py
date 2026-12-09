"""Focused integration tests for CYLAB physical community consolidation (14 public channels, 39 roles, zero CYLAB LIVE stats)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord

from community_roles import ALLOWED, COMPACT_ALLOWED
from core import CHANNEL_KEYS, OPTIONAL_PUBLISH, PUBLISH, REQUIRED_PUBLISH, ROLE_KEYS, load_install,desk_parent
from culture import Culture
from culture_ui import register as register_culture
from desk import SPECIALISTS, route_ids
from permission_audit import channel_plan
from production import FOUNDATION
from publication_access import PublicationAccess
from recognition import FORUM_SOURCE_KEYS, SOURCE_KEYS, Recognition
from recognition_ui import register as register_recognition
from staff_appointments import POSITIONS
from topology_migration import ACTIVE_ROLE_CATALOG


ROOT = Path(__file__).resolve().parent


class PhysicalConsolidationTests(unittest.IsolatedAsyncioTestCase):
    def test_fresh_installer_matches_exact_reduced_target_and_runtime_contract(self):
        manifest = json.loads((ROOT / 'installer' / 'roles.json').read_text(encoding='utf-8'))
        role_names = [r['name'] for r in manifest['roles']]
        # Target: 35-40 total roles (exact 39), zero decorative separators, zero novelty roles.
        self.assertEqual(len(role_names), 39)
        self.assertEqual(len(set(role_names)), 39)
        self.assertFalse(any(n.startswith('──') for n in role_names))
        self.assertNotIn('Pizza Division', role_names)
        self.assertEqual(set(role_names), set(ACTIVE_ROLE_CATALOG))
        self.assertTrue(ROLE_KEYS <= set(role_names))
        self.assertTrue(set(POSITIONS) <= set(role_names))
        self.assertTrue(ALLOWED == COMPACT_ALLOWED <= set(role_names))

        # No retired fragmented team roles in required runtime keys.
        for retired in ('Media & Design', 'Research', 'Engineering', 'Core Team', 'Community Staff', 'Partnerships'):
            self.assertNotIn(retired, ROLE_KEYS)
            self.assertNotIn(retired, role_names)

        # Fresh installer topology: 14 public channels + 10 private channels; zero CYLAB LIVE / retired channels.
        sys.path.insert(0, str(ROOT / 'installer'))
        try:
            import config as inst_cfg
        finally:
            sys.path.pop(0)
        cat_keys = [k for k, _, _, _ in inst_cfg.CATEGORIES]
        public_ch = [c['key'] for _, _, access, cs in inst_cfg.CATEGORIES if access == 'public' for c in cs]
        private_ch = [c['key'] for _, _, access, cs in inst_cfg.CATEGORIES if access != 'public' for c in cs]
        self.assertEqual(len(public_ch), 14)
        self.assertEqual(len(private_ch), 10)
        self.assertTrue(((CHANNEL_KEYS-{'feedback'})|{'commons'}) <= (set(cat_keys) | set(public_ch)))
        self.assertNotIn('feedback',cat_keys)
        for retired_ch in ('intro', 'discussion', 'off', 'show', 'after', 'talks', 'development', 'workroom', 'schools', 'cct', 'support', 'suggestions', 'journal', 'labaccess'):
            self.assertNotIn(retired_ch, public_ch)
            self.assertNotIn(retired_ch, CHANNEL_KEYS)
        # Essential private project channels preserved intact.
        self.assertTrue({'cylab', 'cyris', 'excon', 'internal-chat', 'beta', 'staff-chat', 'modlog', 'editorial'} <= set(private_ch))

    def test_dual_compatibility_legacy_and_pruned_install_maps_plus_stats_retirement(self):
        guild = 100000000000000000
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / 'state'
            state.mkdir()

            # 1. Physically pruned 39-role / 14-public-channel map loads cleanly.
            pruned_roles = {k: str(guild + 1 + i) for i, k in enumerate(sorted(ACTIVE_ROLE_CATALOG))}
            pruned_channels = {
                k: str(guild + 200 + i)
                for i, k in enumerate(sorted(CHANNEL_KEYS | {'welcome', 'lobby', 'archive', 'challenges', 'projects', 'opportunities'}))
            }
            (state / f'{guild}.json').write_text(json.dumps(pruned_roles))
            (state / f'{guild}-server.json').write_text(json.dumps({'channels': pruned_channels}))
            r_map, c_map = load_install(root, guild)
            self.assertEqual(len(r_map), 39)
            self.assertNotIn('support', c_map)
            self.assertNotIn('suggestions', c_map)
            self.assertNotIn('journal', c_map)
            self.assertNotIn('labaccess', c_map)

            # 2. Legacy 94-role / 28-channel pre-pruning map ALSO still loads cleanly (no premature breakage).
            legacy_roles = dict(pruned_roles, **{'Media & Design': str(guild + 901), 'Research': str(guild + 902), 'Engineering': str(guild + 903)})
            legacy_channels = dict(pruned_channels, **{'support': str(guild + 951), 'suggestions': str(guild + 952), 'journal': str(guild + 953), 'labaccess': str(guild + 954)})
            (state / f'{guild}.json').write_text(json.dumps(legacy_roles))
            (state / f'{guild}-server.json').write_text(json.dumps({'channels': legacy_channels}))
            lr, lc = load_install(root, guild)
            self.assertIn('support', lc)
            self.assertIn('labaccess', lc)

        # 3. CYLAB LIVE stats channels are no longer required in production FOUNDATION or permission audit.
        for key in ('live', 'members', 'online'):
            self.assertNotIn(key, FOUNDATION)
        plan_pruned = [k for k, *_ in channel_plan(c_map, {'panel': 1, 'ticketlog': 2, 'cases': 3})]
        for key in ('live', 'members', 'online', 'journal', 'labaccess'):
            self.assertNotIn(key, plan_pruned)
        self.assertTrue(REQUIRED_PUBLISH <= set(plan_pruned))

        # When legacy stats/optional publishers ARE still present, permission audit still checks them.
        plan_legacy = [k for k, *_ in channel_plan(lc, {'panel': 1, 'ticketlog': 2, 'cases': 3, 'live': 4, 'members': 5, 'online': 6})]
        self.assertTrue({'live', 'members', 'online', 'journal', 'labaccess'} <= set(plan_legacy))

    async def test_authorization_boundaries_no_silent_privilege_transfer(self):
        # Desk lab routing uses Infrastructure only (Engineering retired without expanding to Moderator/Events).
        self.assertEqual(SPECIALISTS['lab'], ('Infrastructure',))
        self.assertEqual(route_ids('lab', {'Infrastructure': 11, 'Engineering': 12}, True), {11})
        with self.assertRaises(ValueError):
            route_ids('lab', {'Engineering': 12}, True)

        # Editorial publishing uses ACL · Editorial / Community Manager / Administrator; retired Research is denied.
        G, OWNER, BOT, USER, ED_ROLE, RESEARCH_ROLE, CH = 100, 101, 102, 103, 105, 106, 108
        def role(rid, **p):
            return SimpleNamespace(id=rid, position=1, managed=False, permissions=discord.Permissions(**p))
        roles = [role(G, view_channel=True), role(ED_ROLE, send_messages=True), role(RESEARCH_ROLE, send_messages=True), role(109, send_messages=True, embed_links=True, read_message_history=True), role(110, administrator=True), role(111)]
        members = {
            USER: SimpleNamespace(id=USER, _roles=[RESEARCH_ROLE], pending=False, bot=False, is_timed_out=lambda: False),
            BOT: SimpleNamespace(id=BOT, _roles=[109], pending=False, bot=True, is_timed_out=lambda: False),
        }
        g = SimpleNamespace(id=G, owner_id=OWNER, unavailable=False, fetch_roles=AsyncMock(return_value=roles), fetch_member=AsyncMock(side_effect=lambda u: members[u]))
        ch = MagicMock(spec=discord.TextChannel); ch.id = CH; ch.guild = g; ch.overwrites = {}
        bot = SimpleNamespace(user=SimpleNamespace(id=BOT), is_ready=lambda: True, fetch_guild=AsyncMock(return_value=SimpleNamespace(id=G, owner_id=OWNER)), fetch_channel=AsyncMock(return_value=ch))
        access = PublicationAccess(bot, G, {'ACL · Editorial': ED_ROLE, 'Administrator': 110, 'Community Manager': 111, 'Research': RESEARCH_ROLE}, {'security': CH})
        # Retired Research role holder MUST be denied (zero silent privilege transfer).
        with self.assertRaises(ValueError):
            await access.target(g, 'security', [USER])
        # Removed optional channel (`labaccess`) fails cleanly with ValueError instead of KeyError.
        with self.assertRaises(ValueError):
            await access.target(g, 'labaccess', [OWNER])
        # Explicit ACL · Editorial succeeds.
        members[USER]._roles = [ED_ROLE]
        self.assertIs(await access.target(g, 'security', [USER]), ch)

    async def test_suggestions_and_recognition_work_without_deleted_legacy_channels(self):
        G, GEN, PROJ, THREAD, MSG, A, B = 100000000000000000, 100000000000000001, 100000000000000002, 100000000000000003, 100000000000000004, 100000000000000005, 100000000000000006
        with tempfile.TemporaryDirectory() as tmp:
            culture = Culture(Path(tmp) / 'culture.sqlite3')
            rec = Recognition(culture)
            client = discord.Client(intents=discord.Intents.none())
            tree = discord.app_commands.CommandTree(client)
            try:
                g = SimpleNamespace(id=G, owner_id=G + 99, default_role=discord.Object(id=G), me=discord.Object(id=G + 98))
                gen_ch = MagicMock(spec=discord.TextChannel); gen_ch.id = GEN; gen_ch.guild = g
                gen_ch.permissions_for.return_value = SimpleNamespace(view_channel=True, read_message_history=True)
                g.get_channel = lambda cid: gen_ch if cid == GEN else None

                async def respond(i, text):
                    if i.response.is_done():
                        await i.followup.send(text, ephemeral=True)
                    else:
                        await i.response.send_message(text, ephemeral=True)

                # 1. /napady works with ONLY 'general' mapped (no 'suggestions' forum channel).
                bot_stub = SimpleNamespace(tree=tree, installed=True)
                ideas_grp, _ = register_culture(bot_stub, discord.Object(id=G), {'Moderator': 1}, {'general': GEN}, culture, lambda t, d, c, s: discord.Embed(title=t, description=d, color=c), respond, lambda i: i.guild.id == G)
                user = SimpleNamespace(id=B, bot=False, pending=False, roles=[], is_timed_out=lambda: False)
                inter = SimpleNamespace(guild=g, user=user, response=SimpleNamespace(send_message=AsyncMock(), defer=AsyncMock(), is_done=lambda: False), followup=SimpleNamespace(send=AsyncMock()))
                await ideas_grp.get_command('prehled').callback(inter, 1)
                inter.response.send_message.assert_awaited()

                # 2. /oceneni accepts public threads inside 'projects' forum even when show/discussion/development are deleted.
                self.assertEqual(SOURCE_KEYS, ('general',))
                self.assertIn('projects', FORUM_SOURCE_KEYS)
                thread = MagicMock(spec=discord.Thread); thread.id = THREAD; thread.parent_id = PROJ; thread.guild = g
                thread.is_private = lambda: False
                thread.permissions_for.return_value = SimpleNamespace(view_channel=True, read_message_history=True)
                msg = SimpleNamespace(author=SimpleNamespace(id=A, bot=False), webhook_id=None, type=discord.MessageType.default, edited_at=None, content='Test')
                thread.fetch_message = AsyncMock(return_value=msg)
                bot_rec = SimpleNamespace(tree=tree, installed=True, fetch_channel=AsyncMock(return_value=thread))
                rec_grp = register_recognition(bot_rec, discord.Object(id=G), {'Moderator': 1}, {'general': GEN, 'projects': PROJ}, rec, lambda t, d, c, s: discord.Embed(title=t, description=d, color=c), respond, lambda i: i.guild.id == G)
                inter2 = SimpleNamespace(guild=g, user=user, response=SimpleNamespace(send_message=AsyncMock(), defer=AsyncMock(), is_done=lambda: True), followup=SimpleNamespace(send=AsyncMock()))
                await rec_grp.get_command('nominovat').callback(inter2, f'https://discord.com/channels/{G}/{THREAD}/{MSG}')
                self.assertEqual(rec.listing('votes', B)[0]['n'], 1)
            finally:
                culture.db.close()
                await client.close()


    def test_support_uses_community_category_after_consolidation(self):
        self.assertEqual(desk_parent({'commons':1,'feedback':2}),2)
        self.assertEqual(desk_parent({'commons':1}),1)


if __name__ == '__main__':
    unittest.main()
