"""Offline interaction regression tests for the public opportunities catalogue."""
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
from opportunities_ui import register
from permission_audit import Role

UID=100000000000000001
GID=100000000000000002
CID=100000000000000003
FID=100000000000000004
RID=100000000000000005


def buttons(view,label):
    return [b for b in view.walk_children() if isinstance(b,discord.ui.Button) and b.label==label]


class OpportunitiesUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client=discord.Client(intents=discord.Intents.none())
        self.client.tree=discord.app_commands.CommandTree(self.client)
        self.client.installed=True
        self.guild=discord.Object(id=GID)
        self.client.tree.add_command(discord.app_commands.Group(name='akce',description='Akce'),guild=self.guild)
        channel=MagicMock(spec=discord.TextChannel)
        channel.id=CID
        channel.guild=self.guild
        self.client.fetch_channel=AsyncMock(return_value=channel)
        self.channels={'events':CID}
        self.store=MagicMock()
        now=int(time.time())
        self.rows=[dict(id=n,title=f'Nabídka {n}',kind='ctf',organizer='Pořadatel',
            body='Popis',url='https://example.org/ctf',ongoing=0,starts=now+7200,
            deadline=now+3600,status='published') for n in range(1,12)]
        self.store.list.side_effect=lambda mode,uid,page: [r for r in self.rows if r['status']=='published' and r['deadline']>time.time()][(page-1)*10:page*10]
        self.store.get.side_effect=lambda oid: next(r for r in self.rows if r['id']==oid)
        self.respond=AsyncMock()
        self.access=MagicMock()
        self.access.snapshot=AsyncMock(return_value=(UID,{},{}))
        with patch('opportunities_ui.PublicationAccess',return_value=self.access):
            self.open=register(self.client,self.guild,{},self.channels,self.store,MagicMock(),self.respond,lambda i:i.guild.id==GID)

    def interaction(self,uid=UID,gid=GID):
        return SimpleNamespace(
            user=SimpleNamespace(id=uid,bot=False,pending=False,is_timed_out=lambda:False),
            guild=discord.Object(id=gid),
            response=SimpleNamespace(is_done=lambda:False,defer=AsyncMock(),send_modal=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
            edit_original_response=AsyncMock(),
        )

    async def first(self,page=1):
        i=self.interaction()
        await self.open(i,strana=page)
        return i.followup.send.call_args.kwargs['view']

    async def test_pagination_all_ten_direct_details_and_limits(self):
        v=await self.first()
        self.assertTrue(v.has_components_v2())
        self.assertLessEqual(v.total_children_count,40)
        self.assertEqual(len(buttons(v,'Detail')),10)
        self.assertTrue(buttons(v,'Předchozí')[0].disabled)
        self.assertFalse(buttons(v,'Další')[0].disabled)
        i=self.interaction()
        await buttons(v,'Další')[0].callback(i)
        nxt=i.edit_original_response.call_args.kwargs['view']
        self.assertEqual(len(buttons(nxt,'Detail')),1)
        self.assertTrue(buttons(nxt,'Další')[0].disabled)
        self.assertFalse(buttons(nxt,'Předchozí')[0].disabled)
        j=self.interaction()
        await buttons(nxt,'Předchozí')[0].callback(j)
        self.assertEqual(len(buttons(j.edit_original_response.call_args.kwargs['view'],'Detail')),10)

    async def test_detail_and_back_refresh_from_store(self):
        v=await self.first()
        self.rows[0]['title']='Aktualizovaná nabídka'
        i=self.interaction()
        await buttons(v,'Detail')[0].callback(i)
        detail=i.edit_original_response.call_args.kwargs['view']
        self.assertIn('Aktualizovaná nabídka',str(detail.to_components()))
        self.rows[0]['status']='withdrawn'
        j=self.interaction()
        await buttons(detail,'Zpět na přehled')[0].callback(j)
        fresh=j.edit_original_response.call_args.kwargs['view']
        self.assertNotIn('Aktualizovaná nabídka',str(fresh.to_components()))

    async def test_stale_detail_and_access_denials(self):
        v=await self.first()
        self.rows[0]['status']='withdrawn'
        i=self.interaction()
        await buttons(v,'Detail')[0].callback(i)
        self.assertIn('obnoven',self.respond.call_args.args[1])
        self.assertNotIn('Nabídka 1**',str(i.edit_original_response.call_args.kwargs['view'].to_components()))
        fresh=await self.first()
        for bad in (self.interaction(uid=UID+9),self.interaction(gid=GID+9)):
            await buttons(fresh,'Detail')[0].callback(bad)
            bad.edit_original_response.assert_not_awaited()
        self.access.snapshot.side_effect=ValueError('access revoked')
        revoked=self.interaction()
        await buttons(fresh,'Detail')[0].callback(revoked)
        revoked.edit_original_response.assert_not_awaited()

    async def test_report_modal_rechecks_availability(self):
        v=await self.first()
        i=self.interaction()
        await buttons(v,'Detail')[0].callback(i)
        detail=i.edit_original_response.call_args.kwargs['view']
        j=self.interaction()
        await buttons(detail,'Nahlásit chybnou nabídku')[0].callback(j)
        modal=j.response.send_modal.call_args.args[0]
        self.rows[0]['deadline']=int(time.time())-1
        await modal.on_submit(self.interaction())
        self.store.report.assert_not_called()
        self.assertIn('již není dostupná',self.respond.call_args.args[1])


    def configure_divergent_access(self, *, forum_visible, events_visible, history=True, mapped=True):
        self.channels.clear()
        self.channels['events']=CID
        if mapped:
            self.channels['opportunities']=FID
        self.access.snapshot.return_value=(UID+99, {
            GID:Role(GID,0,discord.Permissions.none().value),
            RID:Role(RID,1,discord.Permissions.none().value),
        }, {UID:{RID}})
        def channel(cid, cls, allowed):
            ch=MagicMock(spec=cls)
            ch.id=cid
            ch.guild=self.guild
            ch._overwrites=[]
            if allowed:
                perms=discord.Permissions(view_channel=True,read_message_history=history)
                ch._overwrites=[SimpleNamespace(type=0,id=RID,allow=perms.value,deny=0)]
            return ch
        self.forum=channel(FID,discord.ForumChannel,forum_visible)
        self.events=channel(CID,discord.TextChannel,events_visible)
        self.client.fetch_channel.side_effect=lambda cid:{FID:self.forum,CID:self.events}[cid]

    async def test_mapped_forum_is_canonical_not_events(self):
        for forum,events in ((True,False),(False,True)):
            with self.subTest(forum=forum,events=events):
                self.configure_divergent_access(forum_visible=forum,events_visible=events)
                self.client.fetch_channel.reset_mock()
                i=self.interaction()
                await self.open(i)
                self.assertEqual(i.followup.send.await_count,int(forum))
                self.client.fetch_channel.assert_awaited_once_with(FID)

    async def test_legacy_fallback_only_for_absent_mapping(self):
        self.configure_divergent_access(forum_visible=False,events_visible=True,mapped=False)
        await self.first()
        self.client.fetch_channel.assert_awaited_once_with(CID)
        self.channels['opportunities']=None
        self.client.fetch_channel.reset_mock()
        i=self.interaction()
        await self.open(i)
        i.followup.send.assert_not_awaited()
        self.client.fetch_channel.assert_not_awaited()

    async def test_invalid_mapped_forum_never_falls_back(self):
        self.configure_divergent_access(forum_visible=True,events_visible=True)
        for channel in (None,self.events):
            self.client.fetch_channel.reset_mock()
            self.client.fetch_channel.side_effect=lambda cid:channel
            i=self.interaction()
            await self.open(i)
            i.followup.send.assert_not_awaited()
            self.client.fetch_channel.assert_awaited_once_with(FID)
        self.forum.guild=discord.Object(id=GID+1)
        self.client.fetch_channel.side_effect=lambda cid:self.forum
        i=self.interaction()
        await self.open(i)
        i.followup.send.assert_not_awaited()

    async def test_history_required_and_stale_forum_permissions(self):
        self.configure_divergent_access(forum_visible=True,events_visible=True,history=False)
        denied=self.interaction()
        await self.open(denied)
        denied.followup.send.assert_not_awaited()
        self.configure_divergent_access(forum_visible=True,events_visible=True)
        v=await self.first()
        detail=self.interaction()
        await buttons(v,'Detail')[0].callback(detail)
        dv=detail.edit_original_response.call_args.kwargs['view']
        report=self.interaction()
        await buttons(dv,'Nahlásit chybnou nabídku')[0].callback(report)
        modal=report.response.send_modal.call_args.args[0]
        self.forum._overwrites=[]
        stale=self.interaction()
        await buttons(dv,'Zpět na přehled')[0].callback(stale)
        stale.edit_original_response.assert_not_awaited()
        await modal.on_submit(self.interaction())
        self.store.report.assert_not_called()
        cmd=self.client.tree.get_command('akce',guild=self.guild).get_command('prilezitost-detail')
        direct=self.interaction()
        await cmd.callback(direct,1)
        direct.followup.send.assert_not_awaited()

    async def test_staff_queue_preserves_events_target(self):
        self.configure_divergent_access(forum_visible=False,events_visible=True)
        self.access.target=AsyncMock()
        self.store.list.side_effect=lambda *args: []
        # Stop after the authorization and listing step; the existing embed
        # path is not the subject of this regression.
        self.store.archive_expired.side_effect=RuntimeError('staff reached')
        with self.assertRaisesRegex(RuntimeError,'staff reached'):
            await self.open(self.interaction(),mode='pending')
        self.access.target.assert_awaited_once()
        self.assertEqual(self.access.target.call_args.args[1],'events')
        self.client.fetch_channel.assert_not_awaited()


    async def test_server_hub_cannot_replace_mapped_forum_or_trigger_legacy_fallback(self):
        self.configure_divergent_access(forum_visible=True,events_visible=True)
        for result in (SimpleNamespace(id=FID,guild=self.guild,type=20),
                       discord.InvalidData('synthetic unsupported type')):
            self.client.fetch_channel.reset_mock()
            self.client.fetch_channel.side_effect=(result if isinstance(result,Exception)
                                                   else lambda cid:result)
            i=self.interaction()
            await self.open(i)
            i.followup.send.assert_not_awaited()
            self.client.fetch_channel.assert_awaited_once_with(FID)
            self.store.list.assert_not_called()
