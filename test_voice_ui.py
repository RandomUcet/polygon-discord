import tempfile,unittest,asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from voice import VoiceRooms
from voice_ui import DynamicVoice

class VoiceUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.store=VoiceRooms(Path(self.tmp.name)/'voice.sqlite3')
        self.client=discord.Client(intents=discord.Intents.none())
        self.tree=app_commands.CommandTree(self.client)
        self.gobj=discord.Object(id=123)
        self.g=SimpleNamespace(id=123,owner_id=99,unavailable=False,default_role=discord.Object(id=123),me=discord.Object(id=900))
        self.member=self.make_member(10);self.other=self.make_member(20)
        self.members={10:self.member,20:self.other}
        self.g.fetch_member=AsyncMock(side_effect=lambda uid:self.members[uid])
        self.cat=MagicMock(spec=discord.CategoryChannel);self.cat.id=200;self.cat.guild=self.g
        self.entry=self.channel(201,'Entry')
        self.room=self.channel(202,'Temporary')
        self.channels={200:self.cat,201:self.entry,202:self.room}
        self.g.fetch_channels=AsyncMock(side_effect=lambda:list(self.channels.values()))
        self.g.create_voice_channel=AsyncMock(side_effect=self.create)
        self.bot=SimpleNamespace(tree=self.tree,installed=True,is_ready=lambda:True,fetch_channel=AsyncMock(side_effect=lambda cid:self.channels[cid]),fetch_guild=AsyncMock(return_value=self.g))
        self.state=SimpleNamespace(get=lambda k:{'voice_category':200,'voice_entry':201}.get(k))
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.svc=DynamicVoice(self.bot,self.gobj,self.state,self.store,lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123)
        self.group=self.svc.register()
        for c in self.channels.values():c.overwrites=self.svc.base_acl(self.g)
    async def asyncTearDown(self):
        self.store.db.close();await self.client.close();self.tmp.cleanup()
    def channel(self,cid,name):
        c=MagicMock(spec=discord.VoiceChannel)
        c.id=cid;c.guild=self.g;c.category_id=200;c.name=name;c.voice_states={};c.user_limit=8;c.mention=f'<#{cid}>'
        c.permissions_for.return_value=SimpleNamespace(view_channel=True,connect=True)
        async def edit(**kwargs):
            for key in ('name','overwrites','user_limit'):
                if key in kwargs:setattr(c,key,kwargs[key])
        c.edit=AsyncMock(side_effect=edit);c.delete=AsyncMock()
        return c
    async def create(self,name,**kwargs):
        self.room.name=name;self.room.overwrites=kwargs['overwrites'];return self.room
    def make_member(self,uid):
        return SimpleNamespace(id=uid,guild=self.g,bot=False,pending=False,is_timed_out=lambda:False,move_to=AsyncMock())
    def interaction(self,user=None):
        response=SimpleNamespace(send_message=AsyncMock(),defer=AsyncMock())
        response.is_done=lambda:bool(response.defer.await_count or response.send_message.await_count)
        return SimpleNamespace(guild=self.g,user=user or self.member,response=response,followup=SimpleNamespace(send=AsyncMock()))
    def track(self):
        r=self.store.reserve(10);self.room.name=r['name'];return self.store.attach(r['key'],202)
    async def join(self):
        self.entry.voice_states={10:object()}
        await self.svc.joined(self.member,SimpleNamespace(channel=None),SimpleNamespace(channel=self.entry))
    async def cmd(self,name,i,*args):await self.group.get_command(name).callback(i,*args)
    async def test_auto_creation_and_move(self):
        await self.join()
        self.g.create_voice_channel.assert_awaited_once()
        self.member.move_to.assert_awaited_once()
        self.assertEqual(self.store.by_owner(10)['channel'],'202')
    async def test_pending_prevents_duplicate_creation(self):
        self.g.create_voice_channel.side_effect=discord.HTTPException(SimpleNamespace(status=500,reason='test'),'test')
        await self.join();await self.join()
        self.g.create_voice_channel.assert_awaited_once()
        self.assertIsNone(self.store.by_owner(10)['channel'])
    async def test_no_move_when_destination_denied(self):
        self.room.permissions_for.return_value.connect=False
        await self.join();self.member.move_to.assert_not_awaited()
    async def test_existing_room_reused(self):
        self.track();await self.join()
        self.g.create_voice_channel.assert_not_awaited();self.member.move_to.assert_awaited_once()
    async def test_cleanup_known_empty_only(self):
        r=self.track();self.store.observe(r['key'],False,1)
        await self.svc.sweep(self.g)
        self.room.delete.assert_awaited_once();self.entry.delete.assert_not_awaited()
        self.assertIsNone(self.store.by_owner(10))
    async def test_cleanup_never_occupied(self):
        r=self.track();self.store.observe(r['key'],False,1);self.room.voice_states={20:object()}
        await self.svc.sweep(self.g)
        self.room.delete.assert_not_awaited()
        self.assertIsNone(self.store.get(r['key'])['empty_since'])
    async def test_cleanup_never_custom_acl(self):
        r=self.track();self.store.observe(r['key'],False,1)
        self.room.overwrites[discord.Object(id=888)]=discord.PermissionOverwrite(connect=True)
        await self.svc.sweep(self.g);self.room.delete.assert_not_awaited()
    async def test_cleanup_never_renamed_externally(self):
        r=self.track();self.store.observe(r['key'],False,1);self.room.name='Manual change'
        await self.svc.sweep(self.g);self.room.delete.assert_not_awaited()
    async def test_unavailable_resets_grace(self):
        r=self.track();self.store.observe(r['key'],False,1);self.g.unavailable=True
        await self.svc.sweep(self.g)
        self.assertIsNone(self.store.get(r['key'])['empty_since'])
        self.room.delete.assert_not_awaited()
    async def test_join_between_sweeps_resets_grace(self):
        r=self.track();self.store.observe(r['key'],False,1)
        await self.svc.joined(self.other,SimpleNamespace(channel=None),SimpleNamespace(channel=self.room))
        self.assertIsNone(self.store.get(r['key'])['empty_since'])
    async def test_owner_rename_and_limit(self):
        r=self.track();self.room.voice_states={10:object()}
        await self.cmd('nazev',self.interaction(),'Linux lab')
        self.assertEqual(self.store.get(r['key'])['name'],'「🎙」 Linux lab')
        await self.cmd('limit',self.interaction(),12)
        self.assertEqual(self.room.user_limit,12)
    async def test_nonowner_cannot_edit(self):
        self.track();self.room.voice_states={20:object()}
        await self.cmd('limit',self.interaction(self.other),12)
        self.room.edit.assert_not_awaited()
    async def test_owner_remote_unlock(self):
        self.track();self.room.overwrites=self.svc.base_acl(self.g,True);self.room.voice_states={20:object()}
        i=self.interaction();await self.cmd('panel',i)
        v=i.followup.send.call_args.kwargs['view']
        await v.children[0].callback(i)
        self.room.edit.assert_not_awaited()
        await v.children[1].callback(i)
        self.assertFalse(self.svc.locked(self.g,self.room))
    async def test_transfer_requires_present_member(self):
        r=self.track();self.room.voice_states={10:object()}
        await self.cmd('predat',self.interaction(),self.other)
        self.assertEqual(self.store.get(r['key'])['owner'],'10')
        self.room.voice_states[20]=object()
        await self.cmd('predat',self.interaction(),self.other)
        self.assertEqual(self.store.get(r['key'])['owner'],'20')

    async def test_lost_rename_response_reconciled_without_second_edit(self):
        r=self.track();self.room.voice_states={10:object()}
        async def lost(**kwargs):
            self.room.name=kwargs['name'];raise asyncio.TimeoutError()
        self.room.edit.side_effect=lost
        await self.cmd('nazev',self.interaction(),'Linux lab')
        self.assertEqual(self.store.pending(r['key'])['action'],'name')
        await self.cmd('nazev',self.interaction(),'Other lab')
        self.room.edit.assert_awaited_once()
        self.room.voice_states={};await self.svc.sweep(self.g)
        self.room.delete.assert_not_awaited()
        owner=self.make_member(99);self.members[99]=owner
        await self.cmd('overit-zmenu',self.interaction(owner),r['key'],False)
        self.assertIsNotNone(self.store.pending(r['key']))
        await self.cmd('overit-zmenu',self.interaction(owner),r['key'],True)
        self.assertIsNone(self.store.pending(r['key']))
        self.assertEqual(self.store.get(r['key'])['name'],'「🎙」 Linux lab')
        self.room.edit.assert_awaited_once()
    async def test_reconcile_denies_owner_drift_and_foreign_state(self):
        r=self.track();self.store.begin_change(r['key'],'limit',8,12)
        owner=self.make_member(99);self.members[99]=owner
        self.bot.fetch_guild.return_value=SimpleNamespace(id=123,owner_id=20)
        await self.cmd('overit-zmenu',self.interaction(owner),r['key'],True)
        self.assertIsNotNone(self.store.pending(r['key']))
        self.bot.fetch_guild.return_value=self.g;self.room.user_limit=9
        await self.cmd('overit-zmenu',self.interaction(owner),r['key'],True)
        self.assertIsNotNone(self.store.pending(r['key']))
        self.room.edit.assert_not_awaited()
    async def test_wrong_channel_identity_denies_mutation(self):
        self.track();self.room.voice_states={10:object()};self.room.id=999
        await self.cmd('limit',self.interaction(),12)
        self.room.edit.assert_not_awaited()
    async def test_private_mode_and_member_access_and_claim_abandoned(self):
        r=self.track();self.room.voice_states={10:object(),20:object()}
        await self.cmd('rezim',self.interaction(),app_commands.Choice(name='Soukromá',value='private'))
        self.assertEqual(self.store.get(r['key'])['mode'],'private')
        self.assertEqual(self.svc.room_mode(self.g,self.room,self.store.get(r['key'])),'private')
        self.other.guild_permissions=discord.Permissions.none()
        await self.cmd('pristup',self.interaction(),self.other,app_commands.Choice(name='Povolit vstup',value='allow'))
        self.assertEqual(self.store.access_list(r['key']),{'allow':['20'],'deny':[]})
        # Private room ownership cannot be taken just because the owner left.
        self.room.voice_states={20:object()}
        await self.cmd('prevzit',self.interaction(self.other))
        self.assertEqual(self.store.get(r['key'])['owner'],'10')
        self.room.voice_states={10:object(),20:object()}
        await self.cmd('predat',self.interaction(),self.other)
        self.assertEqual(self.store.get(r['key'])['owner'],'20')
        self.assertEqual(self.store.access_list(r['key']),{'allow':[],'deny':[]})
        self.assertEqual(self.svc.room_mode(self.g,self.room,self.store.get(r['key'])),'private')
    async def test_owner_can_adopt_unattached_matching_channel(self):
        r=self.store.reserve(10);self.room.name=r['name']
        owner=self.make_member(99);self.members[99]=owner
        await self.cmd('pripojit-kanal',self.interaction(owner),r['key'],self.room,False)
        self.assertIsNone(self.store.get(r['key'])['channel'])
        await self.cmd('pripojit-kanal',self.interaction(owner),r['key'],self.room,True)
        self.assertEqual(self.store.get(r['key'])['channel'],'202')

    async def test_access_lost_response_keeps_recoverable_record(self):
        r=self.track();self.room.voice_states={10:object(),20:object()}
        self.other.guild_permissions=discord.Permissions.none()
        async def lost(**kwargs):
            self.room.overwrites=kwargs['overwrites'];raise asyncio.TimeoutError()
        self.room.edit.side_effect=lost
        await self.cmd('pristup',self.interaction(),self.other,app_commands.Choice(name='Povolit',value='allow'))
        self.assertEqual(self.store.access_list(r['key']),{'allow':[],'deny':[]})
        self.assertEqual(self.store.pending(r['key'])['action'],'acl')
        owner=self.make_member(99);self.members[99]=owner
        await self.cmd('overit-zmenu',self.interaction(owner),r['key'],True)
        self.assertIsNone(self.store.pending(r['key']))
        self.assertEqual(self.store.access_list(r['key']),{'allow':['20'],'deny':[]})
        self.room.edit.assert_awaited_once()
