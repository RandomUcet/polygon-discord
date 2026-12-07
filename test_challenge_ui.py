import tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from challenges import Challenges
from challenge_ui import register
A=100000000000000001
B=100000000000000002
C=100000000000000003
D=100000000000000004
class ChallengeUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.s=Challenges(Path(self.tmp.name)/'c.db')
        self.client=discord.Client(intents=discord.Intents.none());self.tree=app_commands.CommandTree(self.client)
        self.forum=MagicMock(spec=discord.ForumChannel);self.forum.permissions_for.return_value=SimpleNamespace(view_channel=True)
        self.g=SimpleNamespace(id=123,owner_id=99,get_channel=lambda cid:self.forum if cid==200 else None)
        async def respond(i,text):await i.response.send_message(text,ephemeral=True)
        self.group,self.panel=register(SimpleNamespace(tree=self.tree),discord.Object(id=123),{'Education Team':111,'Administrator':112},{'challenges':200},self.s,lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123)
        self.a=self.member(A,[111]);self.b=self.member(B,[111]);self.c=self.member(C)
        self.cid=self.s.create(A,'Práce s daty','Vysvětli zpracování vlastních dat.','Vlastní izolované prostředí.','NEVEREJNE KRITERIUM HODNOCENI','data','beginner')['id']
    async def asyncTearDown(self):
        self.s.db.close();await self.client.close();self.tmp.cleanup()
    def member(self,uid,roles=(),pending=False,timed=False):
        return SimpleNamespace(id=uid,roles=[discord.Object(id=x) for x in roles],bot=False,pending=pending,is_timed_out=lambda:timed)
    def interaction(self,u):
        return SimpleNamespace(guild=self.g,user=u,response=SimpleNamespace(send_message=AsyncMock(),send_modal=AsyncMock(),edit_message=AsyncMock()))
    async def cmd(self,name,i,*args):await self.group.get_command(name).callback(i,*args)
    def publish(self):self.s.publish(self.cid,B,True,'Ověřeno')
    async def test_unpublished_and_rubric_private(self):
        i=self.interaction(self.c);await self.cmd('detail',i,self.cid)
        self.assertNotIn('embed',i.response.send_message.call_args.kwargs)
        self.publish()
        j=self.interaction(self.c);await self.cmd('detail',j,self.cid)
        self.assertNotIn('NEVEREJNE',str(j.response.send_message.call_args.kwargs['embed'].to_dict()))
        self.assertIn('view',j.response.send_message.call_args.kwargs)
    async def test_staff_has_no_solve_button(self):
        self.publish();i=self.interaction(self.b);await self.cmd('detail',i,self.cid)
        self.assertNotIn('view',i.response.send_message.call_args.kwargs)
        self.assertIn('NEVEREJNE',str(i.response.send_message.call_args.kwargs['embed'].to_dict()))
    async def test_role_change_before_submit_denies(self):
        self.publish();i=self.interaction(self.c);await self.cmd('detail',i,self.cid)
        v=i.response.send_message.call_args.kwargs['view']
        j=self.interaction(self.c);await v.children[0].callback(j)
        modal=j.response.send_modal.call_args.args[0]
        modal.answer._value='Vlastní vypracované řešení'
        self.c.roles=[discord.Object(id=111)]
        await modal.on_submit(self.interaction(self.c))
        self.assertEqual(self.s.attempts(member=C),[])
    async def test_submission_and_privacy(self):
        self.publish();i=self.interaction(self.c);await self.cmd('detail',i,self.cid)
        j=self.interaction(self.c);await i.response.send_message.call_args.kwargs['view'].children[0].callback(j)
        modal=j.response.send_modal.call_args.args[0];modal.answer._value='Vlastní vypracované řešení'
        await modal.on_submit(self.interaction(self.c))
        aid=self.s.attempts(member=C)[0]['id']
        k=self.interaction(self.member(D));await self.cmd('reseni',k,aid)
        self.assertNotIn('embed',k.response.send_message.call_args.kwargs)
    async def test_review_permission_rechecked(self):
        i=self.interaction(self.b);await self.cmd('schvalit',i,self.cid,True,'Ověřeno')
        v=i.response.send_message.call_args.kwargs['view'];self.b.roles=[]
        await v.children[0].callback(i)
        self.assertEqual(self.s.get(self.cid)['status'],'draft')
    async def test_access_denied(self):
        self.publish();self.forum.permissions_for.return_value.view_channel=False
        i=self.interaction(self.c);await self.cmd('detail',i,self.cid)
        self.assertNotIn('embed',i.response.send_message.call_args.kwargs)
    async def test_opt_in_requires_confirmation(self):
        self.publish();aid=self.s.submit(self.cid,C,'Vlastní vypracované řešení');self.s.grade(aid,B,True,'Ověřeno')
        i=self.interaction(self.c);await self.cmd('viditelnost',i,True)
        self.assertEqual(self.s.scoreboard(),[])
        await i.response.send_message.call_args.kwargs['view'].children[0].callback(i)
        self.assertEqual(self.s.scoreboard()[0]['points'],100)
    async def test_scoreboard_field_limits(self):
        self.publish()
        for uid in range(C,C+20):
            aid=self.s.submit(self.cid,uid,'Vlastní vypracované řešení');self.s.grade(aid,B,True,'Ověřeno');self.s.visibility(uid,True)
        i=self.interaction(self.c);await self.cmd('zebricek',i)
        e=i.response.send_message.call_args.kwargs['embed']
        self.assertTrue(all(len(x.value)<=1024 for x in e.fields))
        self.assertLessEqual(len(e),6000)

    async def test_persistent_panel_and_private_progress(self):
        self.assertTrue(self.panel().is_persistent())
        self.publish();aid=self.s.submit(self.cid,C,'Vlastní vypracované řešení');self.s.grade(aid,B,True,'Ověřeno')
        i=self.interaction(self.c);await self.panel().children[1].callback(i)
        e=i.response.send_message.call_args.kwargs['embed']
        self.assertIn('100 bodů',str(e.to_dict()))
        self.assertIn('Žebříček: skryto',str(e.to_dict()))
        j=self.interaction(self.c);await self.panel().children[0].callback(j)
        self.assertIn('Práce s daty',str(j.response.send_message.call_args.kwargs['embed'].to_dict()))
