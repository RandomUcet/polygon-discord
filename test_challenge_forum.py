import tempfile,unittest
from pathlib import Path
from unittest.mock import MagicMock,AsyncMock
from types import SimpleNamespace
import discord
from challenges import Challenges
from challenge_catalog import install
from challenge_forum import ChallengeForum,BUTTON

A=100000000000000001
B=100000000000000002
F=100000000000000003
T=100000000000000004
G=100000000000000005
class ForumTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.s=Challenges(Path(self.tmp.name)/'c.sqlite3');install(self.s,A,B)
        self.g=SimpleNamespace(id=G);self.ch=MagicMock(spec=discord.ForumChannel);self.ch.id=F;self.ch.guild=self.g
        self.ch.available_tags=[];self.ch.flags=SimpleNamespace(require_tag=False)
        self.g.get_channel=lambda cid:self.ch if cid==F else None
        self.ch.create_thread=AsyncMock()
        self.bot=SimpleNamespace(user=SimpleNamespace(id=A),fetch_channel=AsyncMock())
        def card(r,private):return discord.Embed(title=r['title'],description=r['task'])
        self.f=ChallengeForum(self.bot,self.s,F,card,lambda:discord.ui.View(timeout=None))
        self.cid=self.f.ids()[0]
        self.thread=MagicMock(spec=discord.Thread);self.thread.id=T;self.thread.guild=self.g;self.thread.parent_id=F;self.thread.owner_id=A;self.thread.archived=False;self.thread.locked=False
        self.msg=SimpleNamespace(author=SimpleNamespace(id=A),webhook_id=None,content=self.f.marker(self.cid),embeds=[card(self.s.get(self.cid),False)],components=[SimpleNamespace(children=[SimpleNamespace(custom_id=BUTTON)])])
        self.thread.fetch_message=AsyncMock(return_value=self.msg);self.bot.fetch_channel.return_value=self.thread
        self.ch.create_thread.return_value=SimpleNamespace(thread=self.thread)
    async def asyncTearDown(self):
        self.s.db.close();self.tmp.cleanup()
    async def test_publish_once(self):
        self.assertEqual(await self.f.publish(self.g,self.cid),'created')
        self.assertEqual(await self.f.publish(self.g,self.cid),'existing')
        self.assertEqual(self.f.mapped(T),self.cid)
        self.ch.create_thread.assert_awaited_once()
        self.assertNotIn(self.s.get(self.cid)['rubric'],str(self.ch.create_thread.call_args.kwargs['embed'].to_dict()))
    async def test_uncertain_send_requires_verified_attach(self):
        self.ch.create_thread.side_effect=TimeoutError()
        self.assertEqual(await self.f.publish(self.g,self.cid),'pending')
        self.assertEqual(await self.f.publish(self.g,self.cid),'pending')
        self.ch.create_thread.assert_awaited_once()
        self.msg.content='unmanaged'
        with self.assertRaises(ValueError):await self.f.attach(self.g,self.cid,T)
        self.msg.content=self.f.marker(self.cid)
        await self.f.attach(self.g,self.cid,T)
        self.assertEqual(self.f.mapped(T),self.cid)
