"""Independent #58 public catalogue acceptance using real permission projection."""
import unittest
from types import SimpleNamespace as S
from unittest.mock import AsyncMock, MagicMock
import discord
import test_opportunities_ui as fixture
from opportunities_ui import register

UID,GID,CID=fixture.UID,fixture.GID,fixture.CID
FORUM=CID+10
BOT=CID+11
OWNER=CID+12


class OpportunitiesAccessQA(unittest.IsolatedAsyncioTestCase):
    asyncSetUp=fixture.OpportunitiesUITests.asyncSetUp
    interaction=fixture.OpportunitiesUITests.interaction

    async def configure(self,mapped=True,forum_visible=True,events_visible=False):
        self.addAsyncCleanup(self.client.close)
        # Re-register the real command on a fresh tree, without patching
        # PublicationAccess or effective-permission checks.
        self.client.tree.remove_command("akce",guild=self.guild)
        self.client.tree.add_command(discord.app_commands.Group(name="akce",description="Akce"),guild=self.guild)
        self.client.is_ready=lambda:True
        self.client._connection.user=S(id=BOT)
        def member(uid):
            return S(id=uid,bot=uid==BOT,pending=False,_roles=[],is_timed_out=lambda:False)
        self.live=S(id=GID,owner_id=OWNER,unavailable=False,
                    fetch_roles=AsyncMock(return_value=[
                        S(id=GID,position=0,permissions=discord.Permissions.none(),managed=False)]),
                    fetch_member=AsyncMock(side_effect=member))
        self.client.fetch_guild=AsyncMock(return_value=self.live)
        def channel(cid,cls,visible):
            c=MagicMock(spec=cls)
            c.id=cid;c.guild=self.live
            c.overwrites={discord.Object(id=GID,type=discord.Role):
                          discord.PermissionOverwrite(view_channel=visible,read_message_history=visible)}
            return c
        self.events=channel(CID,discord.TextChannel,events_visible)
        self.forum=channel(FORUM,discord.ForumChannel,forum_visible)
        self.client.fetch_channel=AsyncMock(side_effect=lambda cid:{CID:self.events,FORUM:self.forum}[cid])
        self.open=register(self.client,self.guild,{},{"events":CID,**({"opportunities":FORUM} if mapped else {})},
                           self.store,MagicMock(),self.respond,lambda i:i.guild.id==GID)

    def interaction(self,uid=UID,gid=GID):
        i=fixture.OpportunitiesUITests.interaction(self,uid,gid)
        if gid==GID:i.guild=self.live
        return i

    async def open_catalogue(self):
        i=self.interaction()
        await self.open(i,strana=1)
        return i

    async def test_forum_visible_events_hidden_catalogue_opens(self):
        await self.configure()
        i=await self.open_catalogue()
        i.followup.send.assert_awaited_once()
        self.assertIn("view",i.followup.send.call_args.kwargs)

    async def test_forum_hidden_events_visible_catalogue_denied(self):
        await self.configure(forum_visible=False,events_visible=True)
        i=await self.open_catalogue()
        i.followup.send.assert_not_awaited()
        self.store.list.assert_not_called()

    async def test_missing_mapped_forum_does_not_fall_back(self):
        await self.configure(events_visible=True)
        self.forum.id=FORUM+1
        i=await self.open_catalogue()
        i.followup.send.assert_not_awaited()
        self.store.list.assert_not_called()

    async def test_legacy_map_events_fallback_still_available(self):
        await self.configure(mapped=False,events_visible=True)
        i=await self.open_catalogue()
        i.followup.send.assert_awaited_once()
        self.assertIn("view",i.followup.send.call_args.kwargs)

    async def test_revoked_forum_access_denies_existing_detail(self):
        await self.configure(events_visible=True)
        i=await self.open_catalogue()
        view=i.followup.send.call_args.kwargs["view"]
        self.forum.overwrites[discord.Object(id=GID,type=discord.Role)]=discord.PermissionOverwrite(view_channel=False)
        j=self.interaction()
        await fixture.buttons(view,"Detail")[0].callback(j)
        j.edit_original_response.assert_not_awaited()
