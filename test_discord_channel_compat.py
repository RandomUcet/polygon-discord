"""Real discord.py guild-channel conversion over a synthetic REST response."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
import discord
from discord_channel_compat import ServerHubInventory,fetch_channels_compat,install_channel_compat,SUPPORTED_VERSION

G=100000000000000000
H=G+1
T=G+2
class ServerHubTests(unittest.IsolatedAsyncioTestCase):
    def fixture(self,*rows):
        g=object.__new__(discord.Guild)
        g.id=G
        g._state=SimpleNamespace(http=SimpleNamespace(get_all_guild_channels=AsyncMock(return_value=list(rows))))
        return g
    def hub(self,**changes):
        return dict(id=str(H),type=20,name='Synthetic hub',permission_overwrites=[],parent_id=None,**{})|changes
    def text(self):
        return dict(id=str(T),type=0,name='synthetic',position=0,permission_overwrites=[],parent_id=None)
    async def test_real_native_and_opaque_inventory(self):
        g=self.fixture(self.hub(),self.text())
        rows=await fetch_channels_compat(g)
        g._state.http.get_all_guild_channels.assert_awaited_once_with(G)
        self.assertEqual([x.id for x in rows],[H,T])
        self.assertIsInstance(rows[0],ServerHubInventory)
        self.assertIsInstance(rows[1],discord.TextChannel)
        self.assertIs(rows[0].guild,g)
        self.assertEqual(rows[0]._overwrites,())
        self.assertEqual(rows[0].permissions_for(None).value,0)
        for action in ('edit','delete','send','set_permissions','create_invite'):
            self.assertFalse(hasattr(rows[0],action))
    async def test_unknown_type_is_not_skipped(self):
        with self.assertRaises(discord.InvalidData):
            await fetch_channels_compat(self.fixture(self.text(),self.hub(type=99)))
    async def test_malformed_or_unsupported_hub_fails_closed(self):
        cases=[self.hub(permission_overwrites=None),self.hub(permission_overwrites={}),
               self.hub(permission_overwrites=[{'id':str(G),'type':0,'allow':'0','deny':'1024'}]),
               self.hub(parent_id=str(T)),self.hub(guild_id=str(G+9)),self.hub(id=str(G))]
        missing=self.hub();del missing['permission_overwrites'];cases.append(missing)
        for row in cases:
            with self.subTest(row=row),self.assertRaises(discord.InvalidData):
                await fetch_channels_compat(self.fixture(row))
    async def test_duplicate_identity_rejected(self):
        with self.assertRaises(discord.InvalidData):
            await fetch_channels_compat(self.fixture(self.hub(),self.text()|{'id':str(H)}))
    async def test_install_version_bound_and_idempotent(self):
        original=discord.Guild.fetch_channels
        try:
            with patch.object(discord,'__version__','99.0'):
                self.assertFalse(install_channel_compat())
                self.assertIs(discord.Guild.fetch_channels,original)
            with patch.object(discord,'__version__',SUPPORTED_VERSION):
                self.assertTrue(install_channel_compat())
                self.assertTrue(install_channel_compat())
                g=self.fixture(self.hub())
                rows=await g.fetch_channels()
                self.assertEqual(rows[0].id,H)
        finally:discord.Guild.fetch_channels=original
