"""Exercise actual discord.py command callbacks with mock interactions, no gateway."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
from discord import app_commands

from knowledge import Knowledge
from knowledge_ui import register

class KnowledgeUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.store=Knowledge(Path(self.tmp.name)/'catalog.sqlite3')
        self.client=discord.Client(intents=discord.Intents.none())
        self.client.tree=app_commands.CommandTree(self.client)
        self.guild=discord.Object(id=123)
        self.roles={'Administrator':10,'Education Team':11,'Moderator':12}
        async def respond(i,text):await i.response.send_message(text,ephemeral=True)
        self.group=register(self.client,self.guild,self.roles,{'archive':20},self.store,
            lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,
            lambda i:i.guild.id==123)
        self.record=self.store.submit(1,'Síťový návod','Úvod do sítí','https://example.org/guide','network','cs','own','','CC BY 4.0',True)

    async def asyncTearDown(self):
        self.store.db.close();await self.client.close();self.tmp.cleanup()

    def interaction(self,uid=2,roles=(),visible=True,pending=False,guild_id=123):
        ch=MagicMock(spec=discord.ForumChannel)
        ch.permissions_for.return_value=SimpleNamespace(view_channel=visible)
        g=SimpleNamespace(id=guild_id,owner_id=99,get_channel=lambda cid:ch if cid==20 else None)
        return SimpleNamespace(guild=g,user=SimpleNamespace(id=uid,roles=[SimpleNamespace(id=r) for r in roles],pending=pending),
            response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock(),send_modal=AsyncMock()))

    async def invoke(self,name,i,*args,**kwargs):
        await self.group.get_command(name).callback(i,*args,**kwargs)

    async def test_unapproved_not_visible(self):
        i=self.interaction()
        await self.invoke('detail',i,self.record['id'])
        i.response.send_message.assert_awaited_once_with('Položka není dostupná.',ephemeral=True)

    async def test_owner_sees_own_pending(self):
        i=self.interaction(uid=1)
        await self.invoke('detail',i,self.record['id'])
        self.assertIn('Čeká na posouzení',str(i.response.send_message.call_args.kwargs['embed'].to_dict()))

    async def test_no_archive_visibility(self):
        i=self.interaction(visible=False,roles=(11,))
        await self.invoke('fronta',i)
        i.response.send_message.assert_awaited_once_with('Tento přehled není dostupný.',ephemeral=True)

    async def test_pending_and_wrong_guild(self):
        for i in [self.interaction(pending=True),self.interaction(guild_id=999)]:
            await self.invoke('hledat',i)
            i.response.send_message.assert_awaited_once_with('Znalostní katalog není dostupný.',ephemeral=True)

    async def test_member_cannot_review(self):
        i=self.interaction()
        await self.invoke('posoudit',i,self.record['id'],True)
        i.response.send_message.assert_awaited_once_with('Redakce znalostí není dostupná.',ephemeral=True)

    async def test_permission_lost_before_confirmation(self):
        i=self.interaction(roles=(11,))
        await self.invoke('posoudit',i,self.record['id'],True)
        view=i.response.send_message.call_args.kwargs['view']
        i.user.roles=[]
        await view.children[0].callback(i)
        self.assertEqual(self.store.get(self.record['id'])['status'],'pending')

    async def test_approval_and_public_result(self):
        i=self.interaction(roles=(11,))
        await self.invoke('posoudit',i,self.record['id'],True)
        view=i.response.send_message.call_args.kwargs['view']
        await view.children[0].callback(i)
        self.assertEqual(self.store.get(self.record['id'])['status'],'published')
        reader=self.interaction(uid=5)
        await self.invoke('detail',reader,self.record['id'])
        e=reader.response.send_message.call_args.kwargs['embed'].to_dict()
        self.assertIn('https://example.org/guide',str(e))
        self.assertNotIn('Poznámka k posouzení',str(e))

    async def test_consent_does_not_create_before_form(self):
        i=self.interaction()
        await self.invoke('pridat',i,app_commands.Choice(name='Sítě',value='network'),app_commands.Choice(name='Čeština',value='cs'),app_commands.Choice(name='Vlastní materiál',value='own'))
        view=i.response.send_message.call_args.kwargs['view']
        await view.children[0].callback(i)
        i.response.send_modal.assert_awaited_once()
        self.assertEqual(self.store.listing(author=2),[])
