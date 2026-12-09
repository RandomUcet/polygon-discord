"""Regression tests for CYLAB 3.0.1 Components V2 Community Directory (/rozcestnik)."""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
import discord

from directory_ui import (
    DIRECTORY_SECTIONS,
    TAB_LABELS,
    OFFICIAL_LINKS,
    visible_public_channels,
    build_directory_view,
    build_command_reference_view,
    register as register_directory,
    register_moderation_context_menu,
)
from design import notice_embed
from topology_migration import KEEP, PRIVATE_KEYS, PRIVATE_RUNTIME_KEYS, REDIRECTS


class FakeCh:
    def __init__(self, cid, name, can_view=True, guild=None, ch_type=discord.ChannelType.text):
        self.id = cid
        self.name = name
        self.mention = f'<#{cid}>'
        self.type = ch_type
        self.guild = guild
        self._can_view = can_view

    def permissions_for(self, member):
        return discord.Permissions(view_channel=self._can_view)


class FakeGuild:
    def __init__(self, channels):
        self.id = 100000000000000001
        self._channels = {}
        for c in channels:
            c.guild = self
            self._channels[c.id] = c

    def get_channel(self, cid):
        return self._channels.get(cid)


def _extract_v2_texts(view):
    """Collect all TextDisplay content from a Components V2 LayoutView."""
    texts = []
    def walk(node):
        if isinstance(node, discord.ui.TextDisplay):
            texts.append(node.content)
        for attr in ('children', 'items'):
            children = getattr(node, attr, None)
            if callable(children):
                children = children()
            if isinstance(children, (list, tuple)):
                for ch in children:
                    walk(ch)
        if hasattr(node, 'accessory') and node.accessory is not None:
            walk(node.accessory)
    walk(view)
    return '\n'.join(texts)


def _build_channels_fixture(hidden_keys=()):
    channels_map = {}
    state_map = {}
    objs = []
    cid = 400000000000000000
    for key in sorted(KEEP | set(REDIRECTS.keys()) | PRIVATE_KEYS):
        cid += 1
        channels_map[key] = cid
        objs.append(FakeCh(cid, key, can_view=(key not in hidden_keys)))
    for rkey in ('panel', 'cases', 'cases_archive', 'ticketlog', 'audit_category'):
        cid += 1
        state_map[rkey] = cid
        objs.append(FakeCh(cid, rkey, can_view=(rkey not in hidden_keys)))
    return FakeGuild(objs), channels_map, state_map


class DirectoryUITests(unittest.TestCase):
    def test_every_retained_public_channel_is_explained_and_no_private_or_archived_keys_exist(self):
        described = set()
        for _, _, _, entries in DIRECTORY_SECTIONS.values():
            for key, desc in entries:
                self.assertTrue(desc.strip())
                described.add(key)
        # All 17 retained public channels + Community Desk panel
        self.assertEqual(described, set(KEEP) | {'panel'})
        self.assertFalse(described & PRIVATE_KEYS)
        self.assertFalse(described & PRIVATE_RUNTIME_KEYS)
        self.assertFalse(described & set(REDIRECTS.keys()))

    def test_visible_public_channels_strictly_hides_inaccessible_and_private_destinations(self):
        guild, cmap, smap = _build_channels_fixture(hidden_keys={'labaccess', 'events'})
        member = SimpleNamespace(id=42, bot=False, pending=False)
        vis = visible_public_channels(guild, member, cmap, smap)

        # Retained visible channels are included
        self.assertIn('general', vis)
        self.assertIn('projects', vis)
        self.assertIn('panel', vis)

        # Inaccessible channels are hidden
        self.assertNotIn('labaccess', vis)
        self.assertNotIn('events', vis)

        # Private/internal channels are NEVER included even though FakeCh had view_channel=True!
        for priv in PRIVATE_KEYS | PRIVATE_RUNTIME_KEYS:
            self.assertNotIn(priv, vis)

        # Archived redirect channels are NEVER included
        for arch in REDIRECTS:
            self.assertNotIn(arch, vis)

    def test_all_five_v2_tabs_serialize_under_discord_limits_and_preserve_cylab_brand(self):
        async def run():
            guild, cmap, smap = _build_channels_fixture(hidden_keys={'labaccess'})
            member = SimpleNamespace(id=42, bot=False, pending=False)
            actions = {k: (lambda i: None) for k in ('learning', 'challenges', 'opportunities', 'radar', 'navigator', 'lab', 'ticket')}

            for tab_key, _ in TAB_LABELS:
                view = build_directory_view(guild, member, cmap, smap, actions, tab=tab_key)
                self.assertTrue(view.has_components_v2())
                self.assertLessEqual(view.total_children_count, 40)
                payload = view.to_components()
                self.assertTrue(isinstance(payload, list) and len(payload) > 0)

                text = _extract_v2_texts(view)
                # CYLAB is the sole public brand
                self.assertNotIn('polygon', text.lower())
                self.assertIn('CYLAB', text)
                # Hidden channel must NOT appear anywhere
                self.assertNotIn(f"<#{cmap['labaccess']}>", text)
                # Private channels must NEVER appear anywhere
                for priv in ('cylab', 'cyris', 'excon', 'staff-chat', 'modlog'):
                    self.assertNotIn(f'<#{cmap[priv]}>', text)
                self.assertNotIn(f"<#{smap['ticketlog']}>", text)

            # Overview & network tabs preserve official links
            ov_text = _extract_v2_texts(build_directory_view(guild, member, cmap, smap, actions, tab='overview'))
            for url in ('https://www.instagram.com/sposdk_cylab/', 'https://sposdk.cz/', 'https://www.czechcybertron.cz/'):
                self.assertIn(url, ov_text)
            self.assertIn(f"<#{cmap['general']}>", ov_text)
            self.assertIn(f"<#{cmap['projects']}>", ov_text)

            # Detail tabs explain every visible retained channel with real <#id> mentions
            edu_text = _extract_v2_texts(build_directory_view(guild, member, cmap, smap, actions, tab='education'))
            for key in ('archive', 'challenges', 'brief', 'security'):
                self.assertIn(f'<#{cmap[key]}>', edu_text)

        asyncio.run(run())

    def test_empty_access_state_renders_cleanly_without_crashing(self):
        async def run():
            guild, cmap, smap = _build_channels_fixture(hidden_keys=set(KEEP) | {'panel'})
            member = SimpleNamespace(id=42, bot=False, pending=False)
            view = build_directory_view(guild, member, cmap, smap, tab='overview')
            self.assertTrue(view.has_components_v2())
            self.assertLessEqual(view.total_children_count, 40)
            text = _extract_v2_texts(view)
            self.assertIn('nemáš přístup', text)
        asyncio.run(run())

    def test_command_registration_denies_pending_and_allows_verified_member(self):
        async def run():
            guild, cmap, smap = _build_channels_fixture()
            client = discord.Client(intents=discord.Intents.none())
            client.tree = discord.app_commands.CommandTree(client)
            gobj = discord.Object(id=guild.id)
            sent = []
            async def respond(i, msg):
                sent.append(msg)
            opener = register_directory(client, gobj, cmap, smap, respond, lambda i: True)
            cmds = {c.name for c in client.tree.get_commands(guild=gobj)}
            self.assertIn('rozcestnik', cmds)

            # Pending user is denied
            pending_user = SimpleNamespace(id=55, bot=False, pending=True)
            await opener(SimpleNamespace(guild=guild, user=pending_user))
            self.assertEqual(len(sent), 1)
            self.assertIn('po dokončení vstupu', sent[0])

            # Eligible user receives Components V2 ephemeral message
            v2_sent = []
            async def fake_send(*, view, ephemeral, allowed_mentions):
                v2_sent.append((view, ephemeral))
            ok_user = SimpleNamespace(id=42, bot=False, pending=False)
            inter = SimpleNamespace(guild=guild, user=ok_user, response=SimpleNamespace(send_message=fake_send))
            await opener(inter)
            self.assertEqual(len(v2_sent), 1)
            self.assertTrue(v2_sent[0][0].has_components_v2())
            self.assertTrue(v2_sent[0][1])

        asyncio.run(run())

    def test_bot_managed_directory_entry_omits_archived_channels_and_preserves_legacy_snapshot(self):
        code = """
import json, os, tempfile
from pathlib import Path
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp); state = root / 'state'; state.mkdir(); guild = 100000000000000000
    from core import ROLE_KEYS, CHANNEL_KEYS
    roles = {k: str(guild + 1 + i) for i, k in enumerate(sorted(ROLE_KEYS))}
    all_ch = sorted(CHANNEL_KEYS | {'welcome', 'intro', 'show', 'projects', 'archive', 'challenges', 'opportunities', 'schools', 'suggestions', 'lobby', 'journal'})
    channels = {k: str(guild + 100 + i) for i, k in enumerate(all_ch)}
    (state / f'{guild}.json').write_text(json.dumps(roles))
    (state / f'{guild}-server.json').write_text(json.dumps({'channels': channels}))
    os.environ.update(POLYGON_INSTALLER=tmp, POLYGON_GUILD=str(guild), POLYGON_DATA=str(root / 'data'), POLYGON_WELCOME='0')
    import bot
    d = bot.public_entry('directory').description
    # Archived channels show & schools must no longer appear in managed directory panel
    assert f"<#{channels['show']}>" not in d
    assert f"<#{channels['schools']}>" not in d
    # Retained channels & /rozcestnik must appear (labaccess is paused & no longer required)
    for k in ('general', 'help', 'suggestions', 'lobby', 'archive', 'challenges', 'brief', 'security', 'news', 'projects', 'journal', 'opportunities', 'events'):
        assert f"<#{channels[k]}>" in d, f'Missing retained channel {k}'
    assert '/rozcestnik' in d
    # Exact prior 6ca3844 snapshot (referencing show & schools) must remain in old_entry_embeds for in-place migration
    legacy = bot.old_entry_embeds('directory')
    assert len(legacy) >= 3
    assert any(f"<#{channels['show']}>" in e.description and f"<#{channels['schools']}>" in e.description for e in legacy)
    cmds = {c.name for c in bot.bot.tree.get_commands(guild=bot.GUILD_OBJ)}
    assert 'rozcestnik' in cmds
    for s in (bot.CHALLENGES, bot.EVENTS, bot.VOICE_ROOMS, bot.CULTURE, bot.CASES, bot.ARTICLES, bot.KNOWLEDGE, bot.MODERATION):
        s.db.close()
    print('DIRECTORY_UPGRADE_OK')
"""
        res = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=True)
        self.assertIn('DIRECTORY_UPGRADE_OK', res.stdout)

    def test_paused_open_lab_hides_channel_and_action_across_directory_and_help(self):
        async def run():
            guild, cmap, smap = _build_channels_fixture()
            guild.owner_id = 999
            member = SimpleNamespace(id=42, bot=False, pending=False, roles=[])
            actions = {k: (lambda i: None) for k in ('learning', 'challenges', 'opportunities', 'radar', 'navigator', 'lab', 'ticket')}

            # When Open Lab is paused, labaccess is excluded from visible channels & Lab tab
            vis = visible_public_channels(guild, member, cmap, smap, lab_enabled=False)
            self.assertNotIn('labaccess', vis)
            self.assertIn('projects', vis)
            lab_view = build_directory_view(guild, member, cmap, smap, actions, tab='lab', lab_enabled=False)
            self.assertTrue(lab_view.has_components_v2())
            self.assertLessEqual(lab_view.total_children_count, 40)
            lab_txt = _extract_v2_texts(lab_view)
            self.assertNotIn(f"<#{cmap['labaccess']}>", lab_txt)
            # Button 'Žádost o Open Lab' must NOT appear in serialized components
            payload_str = json.dumps(lab_view.to_components(), ensure_ascii=False)
            self.assertNotIn('Žádost o Open Lab', payload_str)

            # Ordinary member command reference shows ONLY Člen tab and hides /vyzvy lab when paused
            roles_map = {'Moderator': 10, 'Community Manager': 11, 'Administrator': 12}
            help_member = build_command_reference_view(guild, member, roles_map, tab='owner', lab_enabled=False)
            self.assertTrue(help_member.has_components_v2())
            hm_txt = _extract_v2_texts(help_member)
            self.assertIn('Přehled pro členy', hm_txt)
            self.assertNotIn('/vyzvy lab', hm_txt)
            self.assertNotIn('/jmenovat', hm_txt)

            # Moderator sees Člen + Moderace tabs, NOT Vlastník
            mod = SimpleNamespace(id=50, bot=False, pending=False, roles=[SimpleNamespace(id=10)])
            help_mod = build_command_reference_view(guild, mod, roles_map, tab='mod', lab_enabled=False)
            self.assertIn('/moderace centrum', _extract_v2_texts(help_mod))
            self.assertNotIn('/jmenovat', json.dumps(help_mod.to_components(), ensure_ascii=False))

            # Owner sees Vlastník tab including /jmenovat and /vyzvy lab-rezim
            owner = SimpleNamespace(id=999, bot=False, pending=False, roles=[])
            help_owner = build_command_reference_view(guild, owner, roles_map, tab='owner', lab_enabled=False)
            ho_txt = _extract_v2_texts(help_owner)
            self.assertIn('/jmenovat', ho_txt)
            self.assertIn('/vyzvy lab-rezim', ho_txt)

        asyncio.run(run())

    def test_readonly_moderation_context_menu_and_notice_embed(self):
        async def run():
            guild, _, _ = _build_channels_fixture()
            guild.owner_id = 999
            client = discord.Client(intents=discord.Intents.none())
            client.tree = discord.app_commands.CommandTree(client)
            gobj = discord.Object(id=guild.id)
            roles_map = {'Moderator': 10, 'Community Manager': 11}
            fake_store = SimpleNamespace(history=lambda uid: [{'id': 7, 'kind': 'warning', 'status': 'recorded', 'reason': 'Test důvod', 'created': 1700000000}])
            denied = []
            async def respond(i, msg):
                denied.append(msg)
            cmd = register_moderation_context_menu(client, gobj, roles_map, fake_store, respond, lambda i: True)

            target = SimpleNamespace(id=88, display_name='TestUser')
            # Ordinary member denied
            ordinary = SimpleNamespace(id=42, bot=False, pending=False, roles=[], guild_permissions=discord.Permissions.none())
            await cmd.callback(SimpleNamespace(guild=guild, user=ordinary), target)
            self.assertEqual(len(denied), 1)

            # Authorized moderator receives Components V2 read-only summary
            sent = []
            async def fake_send(*, view, ephemeral, allowed_mentions):
                sent.append((view, ephemeral))
            mod = SimpleNamespace(id=50, bot=False, pending=False, roles=[SimpleNamespace(id=10)], guild_permissions=discord.Permissions(moderate_members=True))
            await cmd.callback(SimpleNamespace(guild=guild, user=mod, response=SimpleNamespace(send_message=fake_send)), target)
            self.assertEqual(len(sent), 1)
            self.assertTrue(sent[0][0].has_components_v2())
            self.assertTrue(sent[0][1])
            txt = _extract_v2_texts(sent[0][0])
            self.assertIn('#7', txt)
            self.assertIn('/moderace centrum', txt)

            # Semantic notice_embed helper
            for k in ('ok', 'info', 'warn', 'error'):
                e = notice_embed(k, 'Stav', 'Popis akce', next_step='Otevři /rozcestnik')
                self.assertIn('CYLAB', e.footer.text)

        asyncio.run(run())


if __name__ == '__main__':
    unittest.main()
