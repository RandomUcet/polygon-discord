"""Offline interaction regression tests for the public opportunities catalogue."""
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
from opportunities_ui import register

UID=100000000000000001
GID=100000000000000002
CID=100000000000000003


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
            self.open=register(self.client,self.guild,{}, {'events':CID},self.store,MagicMock(),self.respond,lambda i:i.guild.id==GID)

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
