import tempfile,unittest,asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from desk import Desk
from moderation import Moderation
from desk_ui import register,ticket_acl,detect_acl

class DeskUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.store=Desk(Path(self.tmp.name)/'cases.sqlite3');self.moderation=Moderation(Path(self.tmp.name)/'moderation.sqlite3')
        self.client=discord.Client(intents=discord.Intents.none())
        self.tree=app_commands.CommandTree(self.client)
        self.gobj=discord.Object(id=123)
        self.uid=200000000000000001
        self.requester=self.member(self.uid,[])
        self.moderator=self.member(10,[discord.Object(id=111)])
        self.manager=self.member(11,[discord.Object(id=112)])
        self.other=self.member(12,[])
        self.me=discord.Object(id=900)
        self.roles=[discord.Object(id=111),discord.Object(id=112)]
        self.g=SimpleNamespace(id=123,owner_id=99,default_role=discord.Object(id=123),me=self.me)
        self.members={x.id:x for x in [self.requester,self.moderator,self.manager,self.other]}
        self.g.fetch_member=AsyncMock(side_effect=lambda uid:self.members[uid])
        self.c=MagicMock(spec=discord.TextChannel)
        self.c.id=300;self.c.guild=self.g;self.c.category_id=400;self.c.topic=f'POLYGON-TICKET:v1:{self.uid}:support'
        self.c.overwrites=ticket_acl(self.g,self.requester,self.roles,False)
        self.c.permissions_for.return_value=SimpleNamespace(view_channel=True)
        async def edit(**kwargs):self.c.overwrites=kwargs['overwrites']
        self.c.edit=AsyncMock(side_effect=edit)
        self.g.fetch_channels=AsyncMock(return_value=[self.c])
        self.g.fetch_roles=AsyncMock(return_value=[self.g.default_role,*self.roles])
        self.bot=SimpleNamespace(tree=self.tree,installed=True,lock=asyncio.Lock(),fetch_channel=AsyncMock(return_value=self.c),fetch_guild=AsyncMock(return_value=self.g))
        self.state=SimpleNamespace(get=lambda k:400 if k=='cases' else None)
        self.refresh=AsyncMock()
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.mapped={'Moderator':111,'Administrator':112,'Infrastructure':113,'Engineering':114,'Community Manager':115}
        self.group=register(self.bot,self.gobj,self.mapped,self.state,self.store,
            lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123,
            lambda g:self.roles,self.refresh,self.moderation)
        self.store.save(300,'active',10,42);self.store.track(300,self.uid,'support')
    async def asyncTearDown(self):
        self.store.db.close();self.moderation.db.close();await self.client.close();self.tmp.cleanup()
    def member(self,uid,roles):
        # Discord role and member objects are hashable by ID; preserve that behavior.
        m=MagicMock(spec=discord.Member)
        m.id=uid;m.roles=roles;m._roles=[r.id for r in roles];m.bot=False;m.pending=False;m.is_timed_out.return_value=False
        return m
    def interaction(self,user=None):
        response=SimpleNamespace(send_message=AsyncMock(),defer=AsyncMock(),edit_message=AsyncMock())
        response.is_done=lambda:bool(response.defer.await_count or response.send_message.await_count)
        return SimpleNamespace(guild=self.g,user=user or self.requester,channel_id=300,response=response,followup=SimpleNamespace(send=AsyncMock()),edit_original_response=AsyncMock())
    async def cmd(self,name,i,*args):await self.group.get_command(name).callback(i,*args)
    async def confirm(self,i,action='uzavrit'):
        await self.cmd(action,i,'Případ vyřešen')
        v=i.followup.send.call_args.kwargs['view']
        await v.children[0].callback(i)
    def scope_fixture(self):
        owner=self.member(99,[])
        self.members[99]=owner
        self.mapped['Directorate']=116
        self.g.fetch_roles.return_value=[self.g.default_role,*self.roles,discord.Object(id=115),discord.Object(id=116)]
        return owner
    async def test_scope_preview_owner_read_only(self):
        owner=self.scope_fixture()
        before=self.store.meta(300),self.store.history(300),self.store.db.total_changes
        i=self.interaction(owner);await self.cmd('rozsah-nahled',i,'300')
        kw=i.followup.send.call_args.kwargs
        self.assertTrue(kw['ephemeral'])
        body=str(kw['embed'].to_dict())
        self.assertIn('Directorate',body)
        self.assertIn('výslovný souhlas',body)
        self.assertEqual((self.store.meta(300),self.store.history(300),self.store.db.total_changes),before)
        self.c.edit.assert_not_awaited();self.refresh.assert_not_awaited()
    async def test_scope_preview_rejects_nonowner_acl_drift_and_missing_role(self):
        owner=self.scope_fixture()
        j=self.interaction(self.manager);await self.cmd('rozsah-nahled',j,'300')
        self.assertNotIn('embed',j.followup.send.call_args.kwargs)
        self.c.overwrites[discord.Object(id=999)]=discord.PermissionOverwrite(view_channel=True)
        i=self.interaction(owner);await self.cmd('rozsah-nahled',i,'300')
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
        self.c.overwrites=ticket_acl(self.g,self.requester,self.roles,False)
        self.g.fetch_roles.return_value=[self.g.default_role,*self.roles,discord.Object(id=115)]
        k=self.interaction(owner);await self.cmd('rozsah-nahled',k,'300')
        self.assertNotIn('embed',k.followup.send.call_args.kwargs)
        self.c.edit.assert_not_awaited()
    async def test_scope_preview_blocks_consent_role_promotion(self):
        owner=self.scope_fixture()
        self.route_fixture('collab')
        self.g.fetch_roles.return_value=[*self.g.fetch_roles.return_value,discord.Object(id=116)]
        i=self.interaction(owner);await self.cmd('rozsah-nahled',i,'300')
        body=str(i.followup.send.call_args.kwargs['embed'].to_dict())
        self.assertIn('Migrace blokována',body)
        self.assertIn('odvolatelného souhlasu',body)
        self.assertEqual(self.store.route(300,'collab',self.mapped),{115})
        self.assertEqual(self.store.meta(300)['staff_scope'],1)
        self.c.edit.assert_not_awaited()
    async def test_scope_preview_safety_is_protected(self):
        owner=self.scope_fixture()
        self.store.db.execute("UPDATE desk_cases SET kind='safety'");self.store.db.commit()
        self.c.topic=f'POLYGON-TICKET:v1:{self.uid}:safety'
        i=self.interaction(owner);await self.cmd('rozsah-nahled',i,'300')
        self.assertIn('migrace blokována',str(i.followup.send.call_args.kwargs['embed'].to_dict()))
        self.assertEqual(self.store.meta(300)['staff_scope'],1)
        self.c.edit.assert_not_awaited()
    async def test_reopen_routine_with_separate_open_safety_case(self):
        await self.confirm(self.interaction())
        other=MagicMock(spec=discord.TextChannel)
        other.id=301;other.category_id=400;other.topic=f'POLYGON-TICKET:v1:{self.uid}:safety'
        self.g.fetch_channels.return_value=[self.c,other]
        await self.confirm(self.interaction(),'otevrit')
        self.assertEqual(self.store.phase(300),'open')
    async def test_personal_cases_native_view_and_private_scope(self):
        self.c.mention='<#300>'
        i=self.interaction();await self.cmd('moje',i)
        kw=i.followup.send.call_args.kwargs
        self.assertTrue(kw['ephemeral'])
        self.assertIsInstance(kw['view'],discord.ui.LayoutView)
        self.assertIn('<#300>',str(kw['view'].to_components()))
        j=self.interaction(self.other);await self.cmd('moje',j)
        self.assertNotIn('<#300>',str(j.followup.send.call_args.kwargs['view'].to_components()))
        self.c.topic='unmanaged'
        k=self.interaction();await self.cmd('moje',k)
        self.assertNotIn('<#300>',str(k.followup.send.call_args.kwargs['view'].to_components()))
        self.assertIn('Kanál nedostupný',str(k.followup.send.call_args.kwargs['view'].to_components()))
    async def test_personal_cases_ack_before_fetch_and_no_replay(self):
        i=self.interaction();await self.cmd('moje',i)
        view=i.followup.send.call_args.kwargs['view']
        button=next(x for x in view.walk_children() if isinstance(x,discord.ui.Button) and x.label=='Obnovit')
        other=self.interaction(self.other);await button.callback(other)
        other.response.defer.assert_not_awaited()
        j=self.interaction()
        async def fetch(uid):
            j.response.defer.assert_awaited_once_with(thinking=False)
            return self.requester
        self.g.fetch_member.side_effect=fetch
        await button.callback(j)
        j.edit_original_response.assert_awaited_once()
        k=self.interaction();await button.callback(k)
        k.response.defer.assert_not_awaited()
    async def test_personal_cases_paging_and_filter(self):
        self.assertEqual(len(self.store.by_owner(self.uid,1,filter='open')),1)
        self.assertEqual(self.store.by_owner(self.uid,1,offset=1),[])
        self.assertEqual(self.store.by_owner(self.uid,1,filter='closed'),[])
        with self.assertRaises(ValueError):self.store.by_owner(self.uid,1,filter='unknown')
    async def test_confirmed_channel_delete_and_private_evidence(self):
        from audit_stream import AuditStream
        AuditStream(self.moderation,self.store)
        await self.confirm(self.interaction())
        self.c.webhooks=AsyncMock(return_value=[])
        async def remove(**kwargs):self.g.fetch_channels.return_value=[]
        self.c.delete=AsyncMock(side_effect=remove)
        await self.cmd('smazat',self.interaction(self.moderator),'Hotovo',True)
        self.c.delete.assert_not_awaited()
        await self.cmd('smazat',self.interaction(self.manager),'Hotovo',False)
        self.c.delete.assert_not_awaited()
        await self.cmd('smazat',self.interaction(self.manager),'Hotovo',True)
        self.c.delete.assert_awaited_once()
        self.assertIsNotNone(self.store.meta(300)['channel_deleted'])
        self.assertEqual(self.store.meta(300)['phase'],'closed')
        self.assertEqual(self.store.get(300)['intro'],'42')
        self.assertEqual(self.store.history(300)[0]['action'],'channel_deleted')
    async def test_delete_rechecks_protection_after_webhook_read(self):
        from audit_stream import AuditStream
        AuditStream(self.moderation,self.store)
        await self.confirm(self.interaction())
        async def webhooks():
            self.store.note_hold(300,99,True)
            return []
        self.c.webhooks=AsyncMock(side_effect=webhooks)
        self.c.delete=AsyncMock()
        await self.cmd('smazat',self.interaction(self.manager),'Hotovo',True)
        self.c.delete.assert_not_awaited()
        self.assertIsNone(self.store.meta(300)['delete_actor'])
        self.assertTrue(self.store.note_state(300)['hold'])
    async def test_delete_rechecks_timeout_after_webhook_read(self):
        from audit_stream import AuditStream
        AuditStream(self.moderation,self.store)
        await self.confirm(self.interaction())
        async def webhooks():
            self.manager.is_timed_out.return_value=True
            return []
        self.c.webhooks=AsyncMock(side_effect=webhooks)
        self.c.delete=AsyncMock()
        await self.cmd('smazat',self.interaction(self.manager),'Hotovo',True)
        self.c.delete.assert_not_awaited()
        self.assertIsNone(self.store.meta(300)['delete_actor'])
    async def test_uncertain_delete_requires_readback_and_no_retry(self):
        from audit_stream import AuditStream
        AuditStream(self.moderation,self.store)
        await self.confirm(self.interaction())
        self.c.webhooks=AsyncMock(return_value=[])
        self.c.delete=AsyncMock(side_effect=asyncio.TimeoutError)
        await self.cmd('smazat',self.interaction(self.manager),'Hotovo',True)
        self.assertEqual(self.store.meta(300)['delete_actor'],'11')
        await self.cmd('smazat',self.interaction(self.manager),'Hotovo',True)
        self.c.delete.assert_awaited_once()
        await self.cmd('smazani-overit',self.interaction(self.moderator),'300')
        self.assertEqual(self.store.meta(300)['delete_actor'],'11')
        self.g.fetch_channels.return_value=[]
        await self.cmd('smazani-overit',self.interaction(self.manager),'300')
        self.assertIsNotNone(self.store.meta(300)['channel_deleted'])
        self.c.delete.assert_awaited_once()
    async def test_close_committed_even_if_panel_refresh_fails(self):
        self.refresh.side_effect=asyncio.TimeoutError
        i=self.interaction()
        await self.confirm(i)
        self.assertEqual(self.store.phase(300),'closed')
        self.c.edit.assert_awaited_once()
        self.assertIn('Stav je uložený',i.followup.send.call_args.args[0])
    async def test_reopen_blocked_by_uncertain_same_lane_creation(self):
        await self.confirm(self.interaction())
        self.store.intake_begin(self.uid,'support')
        await self.confirm(self.interaction(),'otevrit')
        self.assertEqual(self.store.phase(300),'closed')
        self.c.edit.assert_awaited_once()
    async def test_close_then_reopen_same_channel(self):
        i=self.interaction();await self.confirm(i)
        self.assertEqual(self.store.phase(300),'closed')
        self.assertTrue(detect_acl(self.c.overwrites,ticket_acl(self.g,self.requester,self.roles,False),ticket_acl(self.g,self.requester,self.roles,True)))
        self.assertEqual(self.c.edit.await_count,1)
        self.assertEqual(self.store.get(300)['intro'],'42')
        j=self.interaction();await self.confirm(j,'otevrit')
        self.assertEqual(self.store.phase(300),'open')
        self.assertEqual(self.store.get(300)['status'],'open')
        self.assertEqual(self.c.edit.await_count,2)
    async def test_owner_without_desk_role_cannot_close_or_reconcile(self):
        owner=self.member(99,[])
        self.members[99]=owner
        i=self.interaction(owner)
        await self.cmd('uzavrit',i,'Hotovo')
        self.assertNotIn('view',i.followup.send.call_args.kwargs)
        self.store.begin(300,self.uid,'close','Hotovo')
        await self.cmd('overit',self.interaction(owner))
        self.assertEqual(self.store.phase(300),'closing')
        self.c.edit.assert_not_awaited()
    async def test_lower_rank_cannot_close_assigned_case(self):
        self.store.transfer(300,10,11,'Předáno')
        i=self.interaction(self.moderator)
        await self.cmd('uzavrit',i,'Hotovo')
        self.assertNotIn('view',i.followup.send.call_args.kwargs)
        self.c.edit.assert_not_awaited()
        self.assertEqual(self.store.phase(300),'open')
    async def test_confirmation_rechecks_changed_assignee(self):
        i=self.interaction(self.moderator)
        await self.cmd('uzavrit',i,'Hotovo')
        view=i.followup.send.call_args.kwargs['view']
        self.store.transfer(300,10,11,'Předáno')
        await view.children[0].callback(i)
        self.c.edit.assert_not_awaited()
        self.assertEqual(self.store.phase(300),'open')
    async def test_requires_confirmation(self):
        i=self.interaction();await self.cmd('uzavrit',i,'Hotovo')
        self.c.edit.assert_not_awaited();self.assertEqual(self.store.phase(300),'open')
    async def test_unknown_acl_never_overwritten(self):
        self.c.overwrites[discord.Object(id=999)]=discord.PermissionOverwrite(view_channel=True)
        i=self.interaction();await self.cmd('uzavrit',i,'Hotovo')
        self.c.edit.assert_not_awaited();self.assertNotIn('view',i.followup.send.call_args.kwargs)
    async def test_ambiguous_edit_not_retried(self):
        self.c.edit.side_effect=RuntimeError('connection failed')
        i=self.interaction();await self.confirm(i)
        self.assertEqual(self.store.phase(300),'closing')
        j=self.interaction();await self.cmd('uzavrit',j,'Hotovo')
        self.c.edit.assert_awaited_once()
        k=self.interaction(self.manager);await self.cmd('overit',k)
        self.assertEqual(self.store.phase(300),'open')
        self.c.edit.assert_awaited_once()
    async def test_unrelated_member_denied(self):
        i=self.interaction(self.other);await self.cmd('historie',i)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
    async def test_staff_role_loss_after_preview(self):
        i=self.interaction(self.moderator);await self.cmd('uzavrit',i,'Hotovo')
        v=i.followup.send.call_args.kwargs['view'];self.moderator.roles=[];self.moderator._roles=[]
        await v.children[0].callback(i)
        self.c.edit.assert_not_awaited()
    async def test_transfer_only_current_staff(self):
        i=self.interaction(self.moderator);await self.cmd('predat',i,self.other,'Předání')
        self.assertEqual(self.store.get(300)['assignee'],'10')
        j=self.interaction(self.moderator);await self.cmd('predat',j,self.manager,'Předání')
        self.assertEqual(self.store.get(300)['assignee'],'11')
        self.c.edit.assert_not_awaited()
    async def test_duplicate_active_case_prevents_reopen(self):
        await self.confirm(self.interaction())
        other=MagicMock(spec=discord.TextChannel)
        other.id=301;other.category_id=400;other.topic=self.c.topic
        self.g.fetch_channels.return_value=[self.c,other]
        await self.confirm(self.interaction(),'otevrit')
        self.assertEqual(self.store.phase(300),'closed')
        self.c.edit.assert_awaited_once()
    async def test_rating_private_and_only_owner(self):
        await self.confirm(self.interaction())
        await self.cmd('hodnoceni',self.interaction(self.moderator),5)
        self.assertIsNone(self.store.meta(300)['rating'])
        await self.cmd('hodnoceni',self.interaction(),4)
        self.assertEqual(self.store.meta(300)['rating'],4)
    async def test_closed_acl_blocks_threads(self):
        mapping=ticket_acl(self.g,self.requester,self.roles,True)
        ow=mapping[self.requester]
        self.assertFalse(ow.send_messages)
        self.assertFalse(ow.send_messages_in_threads)
        self.assertFalse(ow.create_private_threads)
        self.assertFalse(ow.create_public_threads)
        self.assertTrue(ow.read_message_history)

    async def test_timeout_after_confirmation_blocks_lifecycle(self):
        i=self.interaction(self.moderator);await self.cmd('uzavrit',i,'Hotovo')
        view=i.followup.send.call_args.kwargs['view']
        self.moderator.is_timed_out.return_value=True
        await view.children[0].callback(i)
        self.c.edit.assert_not_awaited();self.assertEqual(self.store.phase(300),'open')
    async def test_timed_out_staff_cannot_transfer(self):
        self.moderator.is_timed_out.return_value=True
        await self.cmd('predat',self.interaction(self.moderator),self.manager,'Předání')
        self.assertEqual(self.store.get(300)['assignee'],'10')
    async def test_timed_out_target_cannot_receive_case(self):
        self.manager.is_timed_out.return_value=True
        await self.cmd('predat',self.interaction(self.moderator),self.manager,'Předání')
        self.assertEqual(self.store.get(300)['assignee'],'10')
    async def test_stale_cached_staff_role_not_authoritative(self):
        self.moderator._roles=[]
        i=self.interaction(self.moderator);await self.cmd('historie',i)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
    async def test_unknown_raw_role_fails_closed(self):
        self.requester._roles=[999]
        i=self.interaction();await self.cmd('uzavrit',i,'Hotovo')
        self.assertNotIn('view',i.followup.send.call_args.kwargs)
    async def test_readback_identity_drift_leaves_pending(self):
        async def edit(**kwargs):
            self.c.overwrites=kwargs['overwrites'];self.c.topic='unexpected'
        self.c.edit.side_effect=edit
        await self.confirm(self.interaction())
        self.assertEqual(self.store.phase(300),'closing')
    async def test_timed_out_requester_can_read_history(self):
        self.requester.is_timed_out.return_value=True
        i=self.interaction();await self.cmd('historie',i)
        self.assertIn('embed',i.followup.send.call_args.kwargs)

    async def archive_fixture(self):
        self.owner=self.member(99,[])
        self.members[99]=self.owner
        self.bot.fetch_guild=AsyncMock(return_value=self.g)
        self.archive=MagicMock(spec=discord.CategoryChannel);self.archive.id=401;self.archive.guild=self.g
        self.archive.overwrites=ticket_acl(self.g,None,self.roles,True)
        self.active=MagicMock(spec=discord.CategoryChannel);self.active.id=400;self.active.guild=self.g
        self.active.overwrites=ticket_acl(self.g,None,self.roles,False)
        self.state.get=lambda k:{'cases':400,'cases_archive':401}.get(k)
        self.bot.fetch_channel.side_effect=lambda cid:{300:self.c,400:self.active,401:self.archive}[cid]
        self.c.webhooks=AsyncMock(return_value=[])
        async def edit(**kwargs):
            self.c.overwrites=kwargs['overwrites']
            if 'category' in kwargs:self.c.category_id=kwargs['category'].id
        self.c.edit.side_effect=edit
        await self.confirm(self.interaction())
        self.c.edit.reset_mock()
    async def test_archive_return_preserves_identity_and_history(self):
        await self.archive_fixture()
        await self.cmd('archivovat',self.interaction(self.manager),True)
        self.assertEqual(self.c.category_id,401)
        self.assertEqual(self.store.archive_state(300),{'location':'archive','pending':None})
        self.assertEqual(self.store.get(300)['intro'],'42')
        self.assertEqual(self.store.phase(300),'closed')
        self.assertFalse(self.c.edit.call_args.kwargs['sync_permissions'])
        i=self.interaction();await self.cmd('historie',i)
        self.assertIn('embed',i.followup.send.call_args.kwargs)
        await self.cmd('vratit',self.interaction(self.manager),True)
        self.assertEqual(self.c.category_id,400)
        await self.confirm(self.interaction(),'otevrit')
        self.assertEqual(self.store.phase(300),'open')
    async def test_archive_requires_scoped_supervisor_and_confirmation(self):
        await self.archive_fixture()
        await self.cmd('archivovat',self.interaction(self.moderator),True)
        await self.cmd('archivovat',self.interaction(self.owner),True)
        await self.cmd('archivovat',self.interaction(self.manager),False)
        self.c.edit.assert_not_awaited()
    async def test_archive_acl_drift_blocks_move(self):
        await self.archive_fixture()
        self.archive.overwrites[discord.Object(id=999)]=discord.PermissionOverwrite(view_channel=True)
        await self.cmd('archivovat',self.interaction(self.manager),True)
        self.c.edit.assert_not_awaited()
    async def test_archive_rechecks_case_acl_after_webhook_read(self):
        await self.archive_fixture()
        async def webhooks():
            self.c.overwrites[discord.Object(id=999)]=discord.PermissionOverwrite(view_channel=True)
            return []
        self.c.webhooks.side_effect=webhooks
        await self.cmd('archivovat',self.interaction(self.manager),True)
        self.c.edit.assert_not_awaited()
        self.assertEqual(self.store.archive_state(300),{'location':'active','pending':None})
    async def test_archive_ambiguous_move_requires_manual_reconciliation(self):
        await self.archive_fixture()
        async def edit(**kwargs):
            self.c.category_id=401
            raise RuntimeError('lost response')
        self.c.edit.side_effect=edit
        await self.cmd('archivovat',self.interaction(self.manager),True)
        self.assertEqual(self.store.archive_state(300)['pending'],'archive')
        await self.cmd('archivovat',self.interaction(self.manager),True)
        self.c.edit.assert_awaited_once()
        await self.cmd('presun-overit',self.interaction(self.manager))
        self.assertEqual(self.store.archive_state(300),{'location':'archive','pending':None})
        self.c.edit.assert_awaited_once()
    async def test_archive_with_webhook_denied(self):
        await self.archive_fixture();self.c.webhooks.return_value=[object()]
        await self.cmd('archivovat',self.interaction(self.manager),True)
        self.c.edit.assert_not_awaited()
    async def test_archive_full_denied(self):
        await self.archive_fixture()
        self.g.fetch_channels.return_value=[SimpleNamespace(category_id=401) for _ in range(40)]
        await self.cmd('archivovat',self.interaction(self.manager),True)
        self.c.edit.assert_not_awaited()
    async def test_archived_reopen_requires_return(self):
        await self.archive_fixture()
        await self.cmd('archivovat',self.interaction(self.manager),True)
        self.c.edit.reset_mock()
        i=self.interaction();await self.cmd('otevrit',i,'Pokračujeme')
        self.assertNotIn('view',i.followup.send.call_args.kwargs)
        self.c.edit.assert_not_awaited()

    def route_fixture(self,kind='lab',consent=True):
        self.store.db.execute('UPDATE desk_cases SET kind=? WHERE id=?',(kind,'300'))
        self.store.db.execute('UPDATE cases SET intro=NULL WHERE id=?',('300',));self.store.db.commit()
        self.c.topic=f'POLYGON-TICKET:v1:{self.uid}:{kind}'
        extras=[discord.Object(id=x) for x in (113,114,115)]
        self.g.fetch_roles.return_value=[self.g.default_role,*self.roles,*extras]
        self.technician=self.member(13,[extras[0]])
        self.partner=self.member(14,[extras[2]])
        self.members.update({13:self.technician,14:self.partner})
        if consent:self.store.record_route(300,self.uid,kind,self.mapped)
        ids=self.store.route(300,kind,self.mapped)
        self.c.overwrites=ticket_acl(self.g,self.requester,[*self.roles,*(r for r in extras if r.id in ids)],False)
    async def test_lab_consent_grants_only_lab_team(self):
        self.route_fixture()
        i=self.interaction(self.technician);await self.cmd('historie',i)
        self.assertIn('embed',i.followup.send.call_args.kwargs)
        j=self.interaction(self.partner);await self.cmd('historie',j)
        self.assertNotIn('embed',j.followup.send.call_args.kwargs)
    async def test_no_consent_no_specialist_access(self):
        self.route_fixture(consent=False)
        i=self.interaction(self.technician);await self.cmd('historie',i)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
    async def test_safety_never_routes_to_specialists(self):
        self.route_fixture('safety',False)
        with self.assertRaises(ValueError):self.store.record_route(300,self.uid,'safety',self.mapped)
        i=self.interaction(self.technician);await self.cmd('historie',i)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
    async def test_collab_only_community_manager(self):
        self.route_fixture('collab')
        i=self.interaction(self.partner);await self.cmd('historie',i)
        self.assertIn('embed',i.followup.send.call_args.kwargs)
        j=self.interaction(self.technician);await self.cmd('historie',j)
        self.assertNotIn('embed',j.followup.send.call_args.kwargs)
    async def test_routed_close_preserves_specialist_acl(self):
        self.route_fixture()
        self.store.transfer(300,10,13,'Předáno technikovi')
        await self.confirm(self.interaction(self.technician))
        self.assertEqual(self.store.phase(300),'closed')
        self.assertEqual({x.id for x in self.c.overwrites},{123,900,self.uid,111,112,113})
    async def test_route_role_revocation_denies_confirmation(self):
        self.route_fixture()
        self.store.transfer(300,10,13,'Předáno technikovi')
        i=self.interaction(self.technician);await self.cmd('uzavrit',i,'Hotovo')
        v=i.followup.send.call_args.kwargs['view']
        self.technician._roles=[]
        await v.children[0].callback(i)
        self.c.edit.assert_not_awaited()
    async def test_role_map_change_fails_closed(self):
        self.route_fixture();self.mapped['Infrastructure']=999
        i=self.interaction(self.technician);await self.cmd('historie',i)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
    async def test_existing_ticket_cannot_get_new_route(self):
        self.store.db.execute("UPDATE desk_cases SET kind='lab'");self.store.db.commit()
        with self.assertRaises(ValueError):self.store.record_route(300,self.uid,'lab',self.mapped)

    async def test_requester_revokes_specialist_acl_only_after_confirmation(self):
        self.route_fixture()
        self.store.save(300,'active',13,42)
        await self.cmd('odvolat-souhlas',self.interaction(),False)
        self.c.edit.assert_not_awaited()
        await self.cmd('odvolat-souhlas',self.interaction(),True)
        self.assertEqual({x.id for x in self.c.overwrites},{123,900,self.uid,111,112})
        self.assertEqual(self.store.route(300,'lab',self.mapped),set())
        self.assertEqual(self.store.get(300),{'status':'open','assignee':None,'intro':'42'})
        self.c.edit.assert_awaited_once()
        i=self.interaction(self.technician);await self.cmd('historie',i)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
    async def test_revocation_denies_nonrequester_and_acl_drift(self):
        self.route_fixture()
        await self.cmd('odvolat-souhlas',self.interaction(self.technician),True)
        self.c.overwrites[discord.Object(id=999)]=discord.PermissionOverwrite(view_channel=True)
        await self.cmd('odvolat-souhlas',self.interaction(),True)
        self.c.edit.assert_not_awaited()
        self.assertFalse(self.store.route_pending(300))
    async def test_revocation_lost_response_reconciles_without_second_edit(self):
        self.route_fixture()
        async def edit(**kwargs):
            self.c.overwrites=kwargs['overwrites']
            raise RuntimeError('lost response')
        self.c.edit.side_effect=edit
        await self.cmd('odvolat-souhlas',self.interaction(),True)
        self.assertTrue(self.store.route_pending(300))
        with self.assertRaises(ValueError):self.store.route(300,'lab',self.mapped)
        await self.cmd('odvolat-souhlas',self.interaction(),True)
        self.assertFalse(self.store.route_pending(300))
        self.c.edit.assert_awaited_once()
    async def test_revocation_retry_requires_exact_original_and_confirmation(self):
        self.route_fixture()
        self.c.edit.side_effect=RuntimeError('lost response')
        await self.cmd('odvolat-souhlas',self.interaction(),True)
        self.assertTrue(self.store.route_pending(300))
        await self.cmd('odvolat-souhlas',self.interaction(),False)
        self.c.edit.assert_awaited_once()
        async def edit(**kwargs):self.c.overwrites=kwargs['overwrites']
        self.c.edit.side_effect=edit
        await self.cmd('odvolat-souhlas',self.interaction(),True)
        self.assertFalse(self.store.route_pending(300))
        self.assertEqual(self.c.edit.await_count,2)
    async def test_closed_revocation_preserves_readonly_acl(self):
        self.route_fixture()
        await self.confirm(self.interaction())
        self.c.edit.reset_mock()
        await self.cmd('odvolat-souhlas',self.interaction(),True)
        self.assertEqual(self.store.phase(300),'closed')
        self.assertTrue(detect_acl(self.c.overwrites,ticket_acl(self.g,self.requester,self.roles,False),ticket_acl(self.g,self.requester,self.roles,True)))
        self.c.edit.assert_awaited_once()

    def safety_fixture(self):
        self.route_fixture('safety',False)
        self.bot.fetch_guild=AsyncMock(return_value=self.g)
        # REST roles are hashable Discord objects, including when used as
        # permission-overwrite keys. Keep permissions distinct from the cache.
        fresh=[]
        for rid,permissions in ((123,discord.Permissions.none()),(111,discord.Permissions(moderate_members=True)),(112,discord.Permissions(moderate_members=True))):
            role=MagicMock(spec=discord.Role)
            role.id=rid;role.permissions=permissions;role.guild=self.g
            fresh.append(role)
        self.g.fetch_roles.return_value=fresh
        return self.moderation.create(12,10,'warning',0,'Test')['id']
    async def test_safety_link_staff_only_and_explicit_confirmation(self):
        cid=self.safety_fixture()
        await self.cmd('moderace',self.interaction(self.moderator),cid,False,False)
        self.assertEqual(self.moderation.ticket_links(300),[])
        await self.cmd('moderace',self.interaction(self.requester),cid,False,True)
        self.assertEqual(self.moderation.ticket_links(300),[])
        await self.cmd('moderace',self.interaction(self.moderator),cid,False,True)
        self.assertEqual(self.moderation.ticket_links(300),[cid])
        i=self.interaction(self.manager);await self.cmd('moderace',i)
        self.assertIn(f'Případ #{cid}',str(i.followup.send.call_args.kwargs['embed'].to_dict()))
        j=self.interaction(self.requester);await self.cmd('historie',j)
        self.assertNotIn(f'Případ #{cid}',str(j.followup.send.call_args.kwargs['embed'].to_dict()))
        await self.cmd('moderace',self.interaction(self.manager),cid,True,True)
        self.assertEqual(self.moderation.ticket_links(300),[])
        self.c.edit.assert_not_awaited()
    async def test_safety_link_denies_acl_drift_and_native_permission_loss(self):
        cid=self.safety_fixture()
        self.g.fetch_roles.return_value[1].permissions=discord.Permissions.none()
        await self.cmd('moderace',self.interaction(self.moderator),cid,False,True)
        self.assertEqual(self.moderation.ticket_links(300),[])
        self.g.fetch_roles.return_value[1].permissions=discord.Permissions(moderate_members=True)
        self.c.overwrites[discord.Object(id=999)]=discord.PermissionOverwrite(view_channel=True)
        await self.cmd('moderace',self.interaction(self.moderator),cid,False,True)
        self.assertEqual(self.moderation.ticket_links(300),[])
    async def test_non_safety_ticket_never_links(self):
        cid=self.safety_fixture();self.route_fixture('lab',False)
        await self.cmd('moderace',self.interaction(self.moderator),cid,False,True)
        self.assertEqual(self.moderation.ticket_links(300),[])

    async def test_promoted_sanction_subject_cannot_see_own_safety_link(self):
        cid=self.safety_fixture()
        self.moderation.ticket_link(cid,300,10,self.uid)
        self.other.roles=[self.roles[0]];self.other._roles=[111]
        i=self.interaction(self.other);await self.cmd('moderace',i)
        self.assertNotIn(f'Případ #{cid}',str(i.followup.send.call_args.kwargs['embed'].to_dict()))
        await self.cmd('moderace',self.interaction(self.other),cid,True,True)
        self.assertEqual(self.moderation.ticket_links(300),[cid])

    async def aged_archive(self):
        import time
        from audit_stream import AuditStream
        self.audit=AuditStream(self.moderation,self.store)
        await self.archive_fixture()
        await self.cmd('archivovat',self.interaction(self.manager),True)
        now=int(time.time())
        with self.store.db:self.store.db.execute('UPDATE desk_cases SET created=?,closed=?',(now-92*86400,now-91*86400))
        self.c.edit.reset_mock()
    async def test_minimize_owner_preview_confirm_and_no_discord_edit(self):
        await self.aged_archive()
        await self.cmd('minimalizovat',self.interaction(self.moderator),True)
        await self.cmd('minimalizovat',self.interaction(self.owner),False)
        self.assertIsNotNone(self.store.meta(300)['resolution'])
        await self.cmd('minimalizovat',self.interaction(self.owner),True)
        self.assertIsNone(self.store.meta(300)['resolution'])
        self.assertEqual(self.store.get(300)['intro'],'42')
        self.c.edit.assert_not_awaited()
    async def test_note_hold_and_acl_drift_block_minimization(self):
        await self.aged_archive()
        await self.cmd('retence-ochrana',self.interaction(self.owner),True,True)
        await self.cmd('minimalizovat',self.interaction(self.owner),True)
        self.assertIsNotNone(self.store.meta(300)['resolution'])
        await self.cmd('retence-ochrana',self.interaction(self.owner),False,True)
        self.c.overwrites[discord.Object(id=999)]=discord.PermissionOverwrite(view_channel=True)
        await self.cmd('minimalizovat',self.interaction(self.owner),True)
        self.assertIsNotNone(self.store.meta(300)['resolution'])
        self.c.edit.assert_not_awaited()
    async def test_owner_capacity_report_counts_all_children(self):
        await self.archive_fixture()
        log=MagicMock(spec=discord.TextChannel);log.id=302;log.category_id=400;log.guild=self.g
        self.g.fetch_channels.return_value=[self.active,self.archive,self.c,log]
        i=self.interaction(self.owner);await self.cmd('prehled',i)
        card=str(i.followup.send.call_args.kwargs['embed'].to_dict())
        self.assertIn('2/40 kanálů',card);self.assertIn('0/40 kanálů',card)
        self.assertIn('0 nesrovnalostí',card)
        j=self.interaction(self.moderator);await self.cmd('prehled',j)
        self.assertNotIn('2/40 kanálů',str(j.followup.send.call_args.kwargs['embed'].to_dict()))

    async def test_context_owner_drift_denies_lifecycle(self):
        self.bot.fetch_guild.return_value=SimpleNamespace(id=123,owner_id=12)
        i=self.interaction();await self.cmd('uzavrit',i,'Hotovo')
        self.assertNotIn('view',i.followup.send.call_args.kwargs)
        self.c.edit.assert_not_awaited()
    async def test_context_wrong_channel_identity_denies_history(self):
        self.c.id=301
        i=self.interaction();await self.cmd('historie',i)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
    async def test_context_rest_timeout_denies_lifecycle(self):
        self.g.fetch_roles.side_effect=asyncio.TimeoutError()
        i=self.interaction();await self.cmd('uzavrit',i,'Hotovo')
        self.assertNotIn('view',i.followup.send.call_args.kwargs)
        self.c.edit.assert_not_awaited()
    async def test_fresh_roles_not_cached_team_definitions(self):
        self.roles.clear()
        # A missing mapped role must fail closed even if channel ACL is known.
        self.g.fetch_roles.return_value=[self.g.default_role]
        i=self.interaction();await self.cmd('historie',i)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)

    async def test_queue_actor_fresh_owner_and_role_identity(self):
        from desk_ui import verified_queue_actor
        who,rs,base,raw=await verified_queue_actor(self.bot,self.g,10,123,self.mapped)
        self.assertEqual(who.id,10);self.assertEqual(base,{111,112});self.assertEqual(raw,{111})
        self.bot.fetch_guild.return_value=SimpleNamespace(id=123,owner_id=12)
        with self.assertRaises(ValueError):await verified_queue_actor(self.bot,self.g,10,123,self.mapped)
        self.bot.fetch_guild.return_value=self.g;self.moderator._roles=[]
        with self.assertRaises(ValueError):await verified_queue_actor(self.bot,self.g,10,123,self.mapped)
    async def test_queue_projection_order_scope_and_no_write(self):
        from desk_ui import verified_queue_actor,queue_rows,queue_page
        actor,rs,base,raw=await verified_queue_actor(self.bot,self.g,10,123,self.mapped)
        # Match the raw REST ACL shape by exact IDs, not object identity.
        self.store.triage(300,10,'urgent','Naléhavé')
        snapshot=list(self.store.history(300))
        rows,skipped=queue_rows(self.g,actor,rs,base,raw,[self.c],400,self.store,self.mapped)
        self.assertEqual(skipped,0);self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['priority'],'urgent')
        self.assertEqual(queue_page(rows,1,'active',10),(rows,1))
        self.assertEqual(queue_page(rows,1,'waiting',10),([],0))
        self.assertEqual(self.store.history(300),snapshot)
        self.c.overwrites[discord.Object(id=999)]=discord.PermissionOverwrite(view_channel=True)
        self.assertEqual(queue_rows(self.g,actor,rs,base,raw,[self.c],400,self.store,self.mapped),([],1))
    async def test_queue_rejects_untracked_identity_and_specialist_has_no_base_counts(self):
        from desk_ui import verified_queue_actor,queue_rows
        actor,rs,base,raw=await verified_queue_actor(self.bot,self.g,10,123,self.mapped)
        self.c.id=301
        self.assertEqual(queue_rows(self.g,actor,rs,base,raw,[self.c],400,self.store,self.mapped),([],1))
        self.c.id=300;self.moderator._roles=[113]
        specialist=discord.Object(id=113);rs[113]=specialist
        self.assertEqual(queue_rows(self.g,self.moderator,rs,base,{113},[self.c],400,self.store,self.mapped),([],0))
    def test_queue_page_complete_capacity(self):
        from desk_ui import queue_page
        rows=[{'status':'open','assignee':None,'id':i} for i in range(40)]
        self.assertEqual([r['id'] for p in range(1,5) for r in queue_page(rows,p)[0]],list(range(40)))
        self.assertEqual(queue_page(rows,4)[1],40)
        with self.assertRaises(ValueError):queue_page(rows,5)

class ScopedDeskPolicyTests(unittest.IsolatedAsyncioTestCase):
    async def test_higher_rank_only_within_ticket_scope(self):
        from desk import desk_base_ids
        from desk_ui import case_override
        mapped={'Moderator':111,'Administrator':112,'Community Manager':115,'Directorate':116,'Infrastructure':113}
        support=desk_base_ids('support',mapped,2)
        safety=desk_base_ids('safety',mapped,2)
        self.assertEqual(desk_base_ids('support',mapped,1),{111,112})
        self.assertIn(115,support);self.assertIn(116,support);self.assertNotIn(116,safety)
        def member(uid,roles):
            return SimpleNamespace(id=uid,_roles=roles,bot=False,pending=False,is_timed_out=lambda:False)
        mod=member(10,[111]);manager=member(11,[115]);director=member(12,[116]);owner=member(99,[])
        members={x.id:x for x in (mod,manager,director,owner)}
        g=SimpleNamespace(owner_id=99,fetch_member=AsyncMock(side_effect=lambda uid:members[uid]))
        fresh={rid:object() for rid in mapped.values()}
        self.assertTrue(await case_override(g,manager,{'assignee':'10'},fresh,mapped,support))
        self.assertFalse(await case_override(g,mod,{'assignee':'11'},fresh,mapped,support))
        self.assertTrue(await case_override(g,director,{'assignee':'11'},fresh,mapped,support))
        with self.assertRaises(ValueError):await case_override(g,director,{'assignee':'10'},fresh,mapped,safety)
        with self.assertRaises(ValueError):await case_override(g,owner,{'assignee':'10'},fresh,mapped,support)

    async def test_scope_record_and_takeover_keep_history(self):
        from desk import case_base_ids
        with tempfile.TemporaryDirectory() as d:
            store=Desk(Path(d)/'cases.sqlite3')
            try:
                mapped={'Moderator':111,'Administrator':112,'Community Manager':115,'Directorate':116}
                store.save(1,'open');store.track(1,20,'support',staff_scope=2)
                store.change(1,'claim',10)
                with self.assertRaises(ValueError):store.change(1,'claim',11)
                store.change(1,'claim',11,True)
                self.assertEqual(store.get(1)['assignee'],'11')
                self.assertEqual(case_base_ids(store,1,'support',mapped),{111,112,115,116})
                store.save(2,'open');store.track(2,20,'support')
                self.assertEqual(case_base_ids(store,2,'support',mapped),{111,112})
            finally:store.db.close()
