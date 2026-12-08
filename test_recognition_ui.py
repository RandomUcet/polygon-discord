import tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from culture import Culture
from recognition import Recognition
from recognition_ui import register
G=100000000000000000
CH=G+1
M=G+2
A=G+3
B=G+4
C=G+5
D=G+6
R=G+7
class RecognitionUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.c=Culture(Path(self.tmp.name)/'c.sqlite3');self.s=Recognition(self.c)
        self.client=discord.Client(intents=discord.Intents.none());self.tree=app_commands.CommandTree(self.client)
        self.g=SimpleNamespace(id=G,owner_id=G+10,default_role=discord.Object(id=G),me=discord.Object(id=G+11))
        self.ch=MagicMock(spec=discord.TextChannel);self.ch.guild=self.g
        self.ch.permissions_for.return_value=SimpleNamespace(view_channel=True,read_message_history=True)
        self.msg=SimpleNamespace(author=SimpleNamespace(id=A,bot=False),webhook_id=None,type=discord.MessageType.default,edited_at=None,content='DO NOT COPY THIS')
        self.ch.fetch_message=AsyncMock(return_value=self.msg)
        self.bot=SimpleNamespace(tree=self.tree,installed=True,fetch_channel=AsyncMock(return_value=self.ch))
        self.mod=self.member(R,[111]);self.g.fetch_member=AsyncMock(return_value=self.mod)
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.group=register(self.bot,discord.Object(id=G),{'Moderator':111},{'show':CH},self.s,lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==G)
    async def asyncTearDown(self):
        self.c.db.close();await self.client.close();self.tmp.cleanup()
    def member(self,uid,roles=(),timed=False):
        return SimpleNamespace(id=uid,bot=False,pending=False,roles=[discord.Object(id=x) for x in roles],is_timed_out=lambda:timed)
    def interaction(self,u):
        response=SimpleNamespace(send_message=AsyncMock(),defer=AsyncMock())
        response.is_done=lambda:bool(response.defer.await_count or response.send_message.await_count)
        return SimpleNamespace(guild=self.g,user=u,response=response,followup=SimpleNamespace(send=AsyncMock()))
    async def cmd(self,name,i,*args):await self.group.get_command(name).callback(i,*args)
    def ready(self):
        for uid in (B,C,D):cid=self.s.nominate(CH,M,A,uid)
        self.s.consent(cid,A,True);return cid
    def url(self,cid=CH):return f'https://discord.com/channels/{G}/{cid}/{M}'
    async def test_unmapped_source_never_fetched(self):
        await self.cmd('nominovat',self.interaction(self.member(B)),self.url(CH+20))
        self.bot.fetch_channel.assert_not_awaited()
    async def test_private_source_denied(self):
        self.ch.permissions_for.return_value.view_channel=False
        await self.cmd('nominovat',self.interaction(self.member(B)),self.url())
        self.ch.fetch_message.assert_not_awaited()
    async def test_bot_message_denied(self):
        self.msg.author.bot=True
        await self.cmd('nominovat',self.interaction(self.member(B)),self.url())
        self.assertEqual(self.s.listing('votes',B),[])
    async def test_nomination_valid(self):
        await self.cmd('nominovat',self.interaction(self.member(B)),self.url())
        self.assertEqual(self.s.listing('votes',B)[0]['n'],1)
    async def test_approval_rechecks_staff(self):
        cid=self.ready();self.g.fetch_member.return_value=self.member(R)
        await self.cmd('schvalit',self.interaction(self.mod),cid,True)
        self.assertEqual(self.s.get(cid)['status'],'pending')
    async def test_live_link_only(self):
        cid=self.ready();self.s.approve(cid,R)
        i=self.interaction(self.member(B));await self.cmd('prehled',i)
        card=str(i.followup.send.call_args.kwargs['embed'].to_dict())
        self.assertIn(self.url(),card);self.assertNotIn(self.msg.content,card)
        self.ch.permissions_for.return_value.read_message_history=False
        j=self.interaction(self.member(B));await self.cmd('prehled',j)
        self.assertNotIn(self.url(),str(j.followup.send.call_args.kwargs['embed'].to_dict()))
    async def test_deleted_message_not_listed(self):
        cid=self.ready();self.s.approve(cid,R)
        self.ch.fetch_message.side_effect=discord.NotFound(SimpleNamespace(status=404,reason='test'),'missing')
        i=self.interaction(self.member(B));await self.cmd('prehled',i)
        self.assertNotIn(self.url(),str(i.followup.send.call_args.kwargs['embed'].to_dict()))
    async def test_author_can_revoke_while_timed_out(self):
        cid=self.ready();self.s.approve(cid,R)
        await self.cmd('souhlas',self.interaction(self.member(A,timed=True)),cid,False)
        self.assertEqual(self.s.listing('public'),[])
    async def test_nonstaff_cannot_hide(self):
        cid=self.ready();self.s.approve(cid,R)
        await self.cmd('skryt',self.interaction(self.member(B)),cid,True)
        self.assertEqual(self.s.get(cid)['status'],'published')

    async def test_changed_source_requires_review(self):
        from datetime import datetime,timezone
        cid=self.ready();self.s.approve(cid,R)
        self.msg.edited_at=datetime(2026,12,7,10,tzinfo=timezone.utc)
        i=self.interaction(self.member(B));await self.cmd('prehled',i)
        self.assertNotIn(self.url(),str(i.followup.send.call_args.kwargs['embed'].to_dict()))
        j=self.interaction(self.mod);await self.cmd('fronta',j)
        self.assertIn('nutná nová kontrola',str(j.followup.send.call_args.kwargs['embed'].to_dict()))
        await self.cmd('schvalit',self.interaction(self.mod),cid,True)
        k=self.interaction(self.member(B));await self.cmd('prehled',k)
        self.assertIn(self.url(),str(k.followup.send.call_args.kwargs['embed'].to_dict()))
