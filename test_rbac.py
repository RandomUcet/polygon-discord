"""Comprehensive callback-level RBAC & application authorization regression tests for CYLAB."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import discord
from discord import app_commands

from community_roles import COMPACT_ALLOWED
from core import MODERATION_STAFF, PUBLISH, ROLE_KEYS, STAFF
from desk import SPECIALISTS
from desk_ui import queue_rows, verified_queue_actor
from directory_ui import build_command_reference_view, register_moderation_context_menu
from event_notifications import Notices
from event_notifications_ui import NotificationService
from events import Events
from intelligence_ui import AGG, MOD_TASKS, OPS, PERSONAL, WORK_GROUPS, register as register_intelligence
from knowledge import Knowledge
from knowledge_ui import register as register_knowledge
from learning import Learning
from learning_ui import register as register_learning
from moderation import Moderation
from moderation_ui import register as register_moderation
from navigator import capabilities as nav_capabilities
from navigator_ui import register_control_centre
from publication_access import PublicationAccess
from recognition import Recognition
from recognition_ui import register as register_recognition
from spark import SparkConfig, SparkIntelligence, SparkStore
from spark_ui import register as register_spark
from culture import Culture
from challenges import Challenges

GUILD_ID = 100000000000000001
OWNER_ID = 100000000000000099
BOT_ID = 100000000000000090


def _load_canonical_roles():
    data = json.loads((Path(__file__).resolve().parent / 'installer' / 'roles.json').read_text(encoding='utf-8'))
    return [r['name'] for r in data['roles']]


def _role_map():
    names = _load_canonical_roles()
    return {name: 200000000000000000 + idx for idx, name in enumerate(names, 1)}


class CanonicalCatalogRBACTests(unittest.TestCase):
    def test_39_role_catalog_integrity_and_no_dead_references(self):
        names = _load_canonical_roles()
        self.assertEqual(len(names), 39)
        canonical = set(names)
        self.assertTrue(set(STAFF) <= canonical)
        self.assertTrue(set(MODERATION_STAFF) <= canonical)
        self.assertTrue(ROLE_KEYS <= canonical)
        self.assertTrue(COMPACT_ALLOWED <= canonical)
        for service, (_, _, allowed_roles) in PUBLISH.items():
            self.assertTrue(set(allowed_roles) <= canonical, f'Unknown role in PUBLISH[{service}]')
        for kind, spec_roles in SPECIALISTS.items():
            self.assertTrue(set(spec_roles) <= canonical, f'Unknown specialist in {kind}')
        # Founder must NEVER appear in staff/moderation/publish/specialist grants
        self.assertNotIn('Founder', STAFF)
        self.assertNotIn('Founder', MODERATION_STAFF)
        for _, _, allowed_roles in PUBLISH.values():
            self.assertNotIn('Founder', allowed_roles)
        # Community Manager must NEVER be in base private ticket STAFF
        self.assertNotIn('Community Manager', STAFF)
        self.assertIn('Community Manager', MODERATION_STAFF)
        # Directorate has intentional editorial scope on official announcements (news) only
        self.assertIn('Directorate', PUBLISH['news'][2])
        for svc in ('brief', 'security', 'events', 'journal', 'labaccess'):
            self.assertNotIn('Directorate', PUBLISH[svc][2])

    def test_navigator_discovery_reflects_exact_role_boundaries(self):
        rmap = _role_map()
        pub_vis = {'general', 'help', 'archive', 'challenges', 'events', 'opportunities', 'news', 'brief', 'security'}
        pub_wr = {'news', 'brief', 'security', 'events', 'journal', 'labaccess'}

        # Founder (not owner) gets zero team or control sections
        sec_f, team_f = nav_capabilities([rmap['Founder']], False, rmap, pub_vis, pub_wr, True, True, False)
        self.assertEqual(team_f, set())
        self.assertNotIn('control', sec_f)
        self.assertNotIn('team', sec_f)

        # Directorate sees editorial (news) only, never moderation/control
        sec_d, team_d = nav_capabilities([rmap['Directorate']], False, rmap, pub_vis, pub_wr, True, True, False)
        self.assertEqual(team_d, {'editorial'})
        self.assertNotIn('control', sec_d)

        # Community Manager sees moderation, events, ideas, editorial, observatory — NOT control/knowledge/challenges
        sec_cm, team_cm = nav_capabilities([rmap['Community Manager']], False, rmap, pub_vis, pub_wr, True, True, False)
        self.assertTrue({'moderation', 'events', 'ideas', 'editorial', 'observatory'} <= team_cm)
        self.assertNotIn('control', team_cm)
        self.assertNotIn('knowledge', team_cm)
        self.assertNotIn('challenges', team_cm)

        # Recognition, affiliation, specialization, subscription, and project ACL roles get zero team access
        for role_name in (
            'Honorary Member', 'Mentor', 'Contributor', 'Student · SŠ', 'Cybersecurity',
            'Notify · Announcements', 'Community', 'ACL · Internal', 'ACL · CYLAB',
            'ACL · CYRIS', 'ACL · EXCON', 'ACL · Beta Testing',
        ):
            _, team = nav_capabilities([rmap[role_name]], False, rmap, pub_vis, pub_wr, True, True, False)
            self.assertEqual(team, set(), f'{role_name} should not gain team capabilities')


class CallbackAuthorizationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.rmap = _role_map()
        self.client = discord.Client(intents=discord.Intents.none())
        self.tree = app_commands.CommandTree(self.client)
        self.gobj = discord.Object(id=GUILD_ID)
        self.bot = SimpleNamespace(
            tree=self.tree,
            installed=True,
            is_ready=lambda: True,
            user=SimpleNamespace(id=BOT_ID),
            latency=0.02,
            panel_results={},
            command_ids={},
            fetch_guild=AsyncMock(),
            fetch_channel=AsyncMock(),
        )

    async def asyncTearDown(self):
        await self.client.close()
        self.tmp.cleanup()

    def _member(self, uid, role_names=(), *, pending=False, timed_out=False, bot=False, perms=None):
        rids = [self.rmap[n] for n in role_names]
        return SimpleNamespace(
            id=uid,
            display_name=f'User{uid}',
            roles=[discord.Object(id=r) for r in rids],
            _roles=list(rids),
            bot=bot,
            pending=pending,
            is_timed_out=lambda: timed_out,
            guild_permissions=perms or discord.Permissions.none(),
        )

    def _interaction(self, guild, user):
        sent = []
        resp = SimpleNamespace(
            send_message=AsyncMock(side_effect=lambda *a, **kw: sent.append((a, kw))),
            edit_message=AsyncMock(side_effect=lambda *a, **kw: sent.append((a, kw))),
            defer=AsyncMock(),
            send_modal=AsyncMock(),
        )
        resp.is_done = lambda: bool(resp.defer.await_count or resp.send_message.await_count)
        fu = SimpleNamespace(send=AsyncMock(side_effect=lambda *a, **kw: sent.append((a, kw))))
        return SimpleNamespace(
            guild=guild,
            user=user,
            response=resp,
            followup=fu,
            edit_original_response=AsyncMock(side_effect=lambda *a, **kw: sent.append((a, kw))),
            _sent=sent,
        )

    async def _respond(self, i, text):
        if i.response.is_done():
            await i.followup.send(text, ephemeral=True)
        else:
            await i.response.send_message(text, ephemeral=True)

    async def test_founder_is_not_discord_owner_on_spark_and_reports(self):
        g = SimpleNamespace(id=GUILD_ID, owner_id=OWNER_ID, fetch_member=AsyncMock(), fetch_roles=AsyncMock())
        self.bot.fetch_guild.return_value = g

        # Spark owner-only commands deny Founder
        sstore = SparkStore(self.root / 'spark.sqlite3')
        ssvc = SparkIntelligence(sstore, config=SparkConfig(env_enabled=False))
        sgrp = register_spark(self.bot, self.gobj, ssvc, SimpleNamespace(latest=lambda *a, **kw: []), self._respond, lambda i: True)
        founder = self._member(500, ('Founder',))
        fi = self._interaction(g, founder)
        await sgrp.get_command('stav').callback(fi)
        self.assertIn('Pouze vlastník serveru.', fi._sent[-1][0][0])

        # Command reference never grants Founder the owner tab
        ref = build_command_reference_view(g, founder, self.rmap, tab='owner')
        self.assertNotIn('/jmenovat', str(ref.to_components()))

        # Intelligence owner-only reports deny Founder & Administrator; allow real Owner
        intel = MagicMock()
        intel.aggregate.return_value = dict.fromkeys(AGG, 1)
        intel.operations_detail.return_value = {k: dict.fromkeys([m for m, _ in ms], 0) for k, (_, ms, _) in WORK_GROUPS.items()}
        intel.moderation_backlog.return_value = {k: 0 for k, _, _ in MOD_TASKS}
        intel.personal.return_value = dict.fromkeys(PERSONAL, 1)
        intel.achievements.return_value = []
        igrp = register_intelligence(
            self.bot, self.gobj, intel,
            lambda t, d, c, s: discord.Embed(title=t, description=d, color=c),
            self._respond, lambda i: self.rmap['Community'] in i.user._roles or i.user.id == OWNER_ID,
            self.rmap, owner_check_guild=lambda i: i.guild.id == GUILD_ID,
        )
        for non_owner in (founder, self._member(501, ('Administrator',), perms=discord.Permissions(administrator=True))):
            ni = self._interaction(g, non_owner)
            await igrp.get_command('provoz').callback(ni)
            intel.operations_detail.assert_not_called()

        # Unverified member (even with Recognition/ACL role) is blocked from /prehledy moje & odznaky
        unverified_acl = self._member(502, ('Mentor', 'ACL · CYRIS'))
        ui = self._interaction(g, unverified_acl)
        await igrp.get_command('moje').callback(ui, 2026, 0)
        intel.personal.assert_not_called()

        # Community Manager IS permitted on /prehledy moderace (with fresh REST moderate_members)
        cm = self._member(503, ('Community Manager',), perms=discord.Permissions(moderate_members=True))
        g.fetch_member.return_value = cm
        g.fetch_roles.return_value = [
            SimpleNamespace(id=GUILD_ID, permissions=discord.Permissions.none()),
            SimpleNamespace(id=self.rmap['Administrator'], permissions=discord.Permissions(moderate_members=True)),
            SimpleNamespace(id=self.rmap['Moderator'], permissions=discord.Permissions(moderate_members=True)),
            SimpleNamespace(id=self.rmap['Community Manager'], permissions=discord.Permissions(moderate_members=True)),
        ]
        cmi = self._interaction(g, cm)
        await igrp.get_command('moderace').callback(cmi)
        intel.moderation_backlog.assert_called_once_with(cm.id)
        sstore.close()

    async def test_community_manager_excluded_from_base_private_tickets(self):
        # verified_queue_actor allows Community Manager ONLY for collab specialist cases, NEVER support/safety/lab
        cm = self._member(600, ('Community Manager',))
        acl_cyris = self._member(601, ('ACL · CYRIS',))
        role_objs = [SimpleNamespace(id=GUILD_ID), *(SimpleNamespace(id=rid) for rid in self.rmap.values())]
        g = SimpleNamespace(
            id=GUILD_ID, owner_id=OWNER_ID,
            fetch_roles=AsyncMock(return_value=role_objs),
            fetch_member=AsyncMock(side_effect=lambda uid: cm if uid == 600 else acl_cyris),
        )
        self.bot.fetch_guild.return_value = SimpleNamespace(id=GUILD_ID, owner_id=OWNER_ID)

        # ACL · CYRIS is completely rejected from Desk queue
        with self.assertRaises(ValueError):
            await verified_queue_actor(self.bot, g, 601, GUILD_ID, self.rmap)

        # Community Manager passes actor check only as collab specialist, and queue_rows hides non-consented support/safety tickets
        actor, fresh, base, raw = await verified_queue_actor(self.bot, g, 600, GUILD_ID, self.rmap)
        self.assertNotIn(self.rmap['Community Manager'], base)
        support_ch = MagicMock(spec=discord.TextChannel)
        support_ch.id = 700
        support_ch.guild = g
        support_ch.category_id = 800
        support_ch.topic = 'POLYGON-TICKET:v1:100000000000000010:support'
        support_ch.permissions_for.return_value = SimpleNamespace(view_channel=False)
        fake_store = SimpleNamespace(phase=lambda cid: 'open', route=lambda cid, kind, roles: set(), meta=lambda cid: None)
        rows, skipped = queue_rows(g, actor, fresh, base, raw, [support_ch], 800, fake_store, self.rmap)
        self.assertEqual(rows, [])
        self.assertEqual(skipped, 0)

    async def test_knowledge_timeout_community_manager_and_fresh_role_revocation(self):
        kstore = Knowledge(self.root / 'knowledge.sqlite3')
        try:
            forum = MagicMock(spec=discord.ForumChannel)
            forum.id = 900
            forum.permissions_for.return_value = SimpleNamespace(view_channel=True)
            g = SimpleNamespace(id=GUILD_ID, owner_id=OWNER_ID, get_channel=lambda cid: forum if cid == 900 else None, fetch_member=AsyncMock())
            self.bot.fetch_guild.return_value = SimpleNamespace(id=GUILD_ID, owner_id=OWNER_ID)
            kgrp = register_knowledge(
                self.bot, self.gobj, self.rmap, {'archive': 900}, kstore,
                lambda t, d, c, s: discord.Embed(title=t, description=d, color=c),
                self._respond, lambda i: i.guild.id == GUILD_ID,
            )
            sub = kstore.submit(100000000000000010, 'Linux návod', 'Přehledný popis práce v terminálu.', 'https://example.org/linux', 'systems', 'cs', 'own', 'Vlastní', 'CC-BY-SA', True)

            # Timed-out Education Team cannot open /znalosti posoudit
            timed_edu = self._member(701, ('Education Team',), timed_out=True)
            ti = self._interaction(g, timed_edu)
            await kgrp.get_command('posoudit').callback(ti, sub['id'], True, '')
            self.assertIn('není dostupná', ti._sent[-1][0][0])

            # Education Team opens confirm button, then loses role before clicking confirm -> fresh REST check denies!
            edu = self._member(702, ('Education Team',))
            ei = self._interaction(g, edu)
            await kgrp.get_command('posoudit').callback(ei, sub['id'], True, '')
            confirm_view = ei._sent[-1][1]['view']
            g.fetch_member.return_value = self._member(702, ())  # role revoked!
            click_i = self._interaction(g, edu)
            await confirm_view.children[0].callback(click_i)
            self.assertEqual(kstore.get(sub['id'])['status'], 'pending')

            # Restored Education Team approves -> published
            g.fetch_member.return_value = edu
            ei2 = self._interaction(g, edu)
            await kgrp.get_command('posoudit').callback(ei2, sub['id'], True, '')
            await ei2._sent[-1][1]['view'].children[0].callback(self._interaction(g, edu))
            self.assertEqual(kstore.get(sub['id'])['status'], 'published')

            # Community Manager inherits Moderator removal of published knowledge
            cm = self._member(703, ('Community Manager',))
            g.fetch_member.return_value = cm
            cmi = self._interaction(g, cm)
            await kgrp.get_command('odstranit').callback(cmi, sub['id'])
            await cmi._sent[-1][1]['view'].children[0].callback(self._interaction(g, cm))
            with self.assertRaises(ValueError):
                kstore.get(sub['id'])
        finally:
            kstore.db.close()

    async def test_moderation_context_menu_timeout_and_fresh_role_revocation(self):
        mod_store = SimpleNamespace(history=lambda uid: [{'id': 1, 'kind': 'warning', 'status': 'recorded', 'reason': 'Test', 'created': 1700000000}])
        g = SimpleNamespace(id=GUILD_ID, owner_id=OWNER_ID, fetch_member=AsyncMock(), fetch_roles=AsyncMock())
        cmd = register_moderation_context_menu(self.bot, self.gobj, self.rmap, mod_store, self._respond, lambda i: i.guild.id == GUILD_ID)
        target = SimpleNamespace(id=888, display_name='Member')

        # Timed-out moderator denied immediately
        tmod = self._member(801, ('Moderator',), timed_out=True, perms=discord.Permissions(moderate_members=True))
        ti = self._interaction(g, tmod)
        await cmd.callback(ti, target)
        self.assertIn('pouze pověřeným', ti._sent[-1][0][0])

        # Stale-cache moderator whose role was revoked on REST is denied
        smod = self._member(802, ('Moderator',), perms=discord.Permissions(moderate_members=True))
        g.fetch_member.return_value = self._member(802, ())
        g.fetch_roles.return_value = [SimpleNamespace(id=GUILD_ID, permissions=discord.Permissions.none())]
        si = self._interaction(g, smod)
        await cmd.callback(si, target)
        self.assertIn('pouze pověřeným', si._sent[-1][0][0])

        # Moderator with fresh REST moderate_members succeeds
        g.fetch_member.return_value = smod
        g.fetch_roles.return_value = [
            SimpleNamespace(id=GUILD_ID, permissions=discord.Permissions.none()),
            SimpleNamespace(id=self.rmap['Moderator'], permissions=discord.Permissions(moderate_members=True)),
        ]
        ok_i = self._interaction(g, smod)
        await cmd.callback(ok_i, target)
        self.assertIsInstance(ok_i._sent[-1][1]['view'], discord.ui.LayoutView)

    async def test_verification_gate_on_recognition_and_event_notifications_preserves_opt_out(self):
        cul = Culture(self.root / 'cul.sqlite3')
        ev = Events(self.root / 'ev.sqlite3')
        try:
            rec = Recognition(cul)
            noti_store = Notices(ev)
            self.tree.add_command(app_commands.Group(name='akce', description='ev'), guild=self.gobj)
            self.tree.add_command(app_commands.Group(name='system', description='sys'), guild=self.gobj)
            cal = MagicMock(spec=discord.TextChannel)
            cal.permissions_for.return_value = SimpleNamespace(view_channel=True)
            g = SimpleNamespace(id=GUILD_ID, owner_id=OWNER_ID, get_channel=lambda cid: cal if cid == 300 else None)

            verified_check = lambda i: i.guild.id == GUILD_ID and self.rmap['Community'] in i.user._roles
            guild_check = lambda i: i.guild.id == GUILD_ID

            rgrp = register_recognition(
                self.bot, self.gobj, self.rmap, {'general': 301}, rec,
                lambda t, d, c, s: discord.Embed(title=t, description=d, color=c),
                self._respond, verified_check, member_guild_ok=guild_check,
            )
            nsvc = NotificationService(self.bot, self.gobj, 300, noti_store, True)
            nsvc.register(lambda t, d, c, s: discord.Embed(title=t, description=d, color=c), self._respond, guild_check, member_verified=verified_check)

            unverified = self._member(901, ('Contributor',))
            # Unverified member cannot browse or nominate Starboard
            ri = self._interaction(g, unverified)
            await rgrp.get_command('prehled').callback(ri, 1)
            self.assertIn('není dostupný', ri._sent[-1][0][0])

            # Unverified member cannot opt IN to event DM notices, but CAN opt OUT
            ni_on = self._interaction(g, unverified)
            await self.tree.get_command('akce', guild=self.gobj).get_command('upozorneni').callback(ni_on, True)
            self.assertFalse(noti_store.enabled(901))
            noti_store.preference(901, True)
            ni_off = self._interaction(g, unverified)
            await self.tree.get_command('akce', guild=self.gobj).get_command('upozorneni').callback(ni_off, False)
            self.assertFalse(noti_store.enabled(901))

            # Timed-out member cannot mutate /uceni progress
            ch_store = Challenges(self.root / 'ch.sqlite3')
            l_store = Learning(ch_store)
            try:
                rid = l_store.add(
                    author=OWNER_ID, provider='NetAcad', title='Linux Basics', summary='Úvod do Linuxu.',
                    url='https://www.netacad.com/', subject='linux', difficulty='beginner', language='en',
                    duration='10 h', prerequisites='Žádné', access_req='Účet', pricing='free',
                    credential='digital_badge', verified_at='2026-12-01', status='published', reviewer=OWNER_ID,
                )['id']
                l_ui = register_learning(self.bot, self.gobj, self.rmap, {}, l_store, lambda t, d, c, s: discord.Embed(title=t, description=d, color=c), self._respond, guild_check)
                timed_member = self._member(902, ('Community',), timed_out=True)
                li = self._interaction(g, timed_member)
                await self.tree.get_command('uceni', guild=self.gobj).get_command('katalog').callback(li)
                # Open resource directly and press 'Uložit' while timed out -> progress not saved
                view = li._sent[-1][1]['view']
                det_btn = next(c for c in view.walk_children() if isinstance(c, discord.ui.Button) and c.label == 'Detail')
                di = self._interaction(g, timed_member)
                await det_btn.callback(di)
                save_btn = next(c for c in di._sent[-1][1]['view'].walk_children() if isinstance(c, discord.ui.Button) and c.label == 'Uložit')
                si = self._interaction(g, timed_member)
                await save_btn.callback(si)
                self.assertIsNone(l_store.progress_map(902).get(rid))
            finally:
                ch_store.db.close()
        finally:
            cul.db.close()
            ev.db.close()

    async def test_directorate_and_editorial_service_isolation(self):
        # Directorate can access 'news' ONLY; Infrastructure 'journal'/'labaccess' ONLY; Events Team 'events' ONLY.
        def role(rid, **p):
            return SimpleNamespace(id=rid, position=1, managed=False, permissions=discord.Permissions(**p))
        all_roles = [role(GUILD_ID, view_channel=True, send_messages=True), *(role(rid) for rid in self.rmap.values()), role(999, send_messages=True, embed_links=True, read_message_history=True)]
        dir_m = self._member(950, ('Directorate',))
        ev_m = self._member(951, ('Events Team',))
        inf_m = self._member(952, ('Infrastructure',))
        bot_m = self._member(BOT_ID, (), bot=True)
        bot_m._roles = [999]
        members = {950: dir_m, 951: ev_m, 952: inf_m, BOT_ID: bot_m}
        g = SimpleNamespace(id=GUILD_ID, owner_id=OWNER_ID, unavailable=False, fetch_roles=AsyncMock(return_value=all_roles), fetch_member=AsyncMock(side_effect=lambda uid: members[uid]))
        ch_map = {'news': 401, 'brief': 402, 'security': 403, 'events': 404, 'journal': 405, 'labaccess': 406}
        chs = {}
        for k, cid in ch_map.items():
            c = MagicMock(spec=discord.TextChannel)
            c.id = cid
            c.guild = g
            c.overwrites = {}
            chs[cid] = c
        self.bot.fetch_guild.return_value = SimpleNamespace(id=GUILD_ID, owner_id=OWNER_ID)
        self.bot.fetch_channel.side_effect = lambda cid: chs[cid]
        acc = PublicationAccess(self.bot, GUILD_ID, self.rmap, ch_map)

        # Directorate: news OK, security/events/journal DENIED
        self.assertIs(await acc.target(g, 'news', [950]), chs[401])
        for denied_svc in ('brief', 'security', 'events', 'journal', 'labaccess'):
            with self.assertRaises(ValueError):
                await acc.target(g, denied_svc, [950])

        # Events Team: events OK, news/security/journal DENIED
        self.assertIs(await acc.target(g, 'events', [951]), chs[404])
        for denied_svc in ('news', 'brief', 'security', 'journal', 'labaccess'):
            with self.assertRaises(ValueError):
                await acc.target(g, denied_svc, [951])

        # Infrastructure: journal & labaccess OK, news/security/events DENIED
        self.assertIs(await acc.target(g, 'journal', [952]), chs[405])
        self.assertIs(await acc.target(g, 'labaccess', [952]), chs[406])
        for denied_svc in ('news', 'brief', 'security', 'events'):
            with self.assertRaises(ValueError):
                await acc.target(g, denied_svc, [952])


if __name__ == '__main__':
    unittest.main()
