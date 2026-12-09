"""Actual discord.py callbacks with simulated REST state; never contact Discord."""
import tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
import discord
from discord import app_commands
from moderation import Moderation
from moderation_ui import register

class ModerationUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.store=Moderation(Path(self.tmp.name)/'moderation.sqlite3')
        self.client=discord.Client(intents=discord.Intents.none())
        self.tree=app_commands.CommandTree(self.client)
        self.bot=SimpleNamespace(tree=self.tree,user=SimpleNamespace(id=900),fetch_guild=AsyncMock())
        self.gobj=discord.Object(id=123)
        self.default=self.role(123,0)
        self.mod=self.role(111,5,moderate_members=True)
        self.admin=self.role(112,7,administrator=True)
        self.community_manager=self.role(113,6,moderate_members=True)
        self.supervisor=self.make_member(41,[self.default,self.community_manager])
        self.botrole=self.role(901,9,moderate_members=True)
        self.ordinary=self.role(101,1)
        self.actor=self.make_member(10,[self.default,self.mod])
        self.target=self.make_member(20,[self.default,self.ordinary])
        self.reviewer=self.make_member(30,[self.default,self.mod])
        self.manager=self.make_member(40,[self.default,self.admin])
        self.me=self.make_member(900,[self.default,self.botrole],True)
        self.all_roles=[self.default,self.mod,self.admin,self.community_manager,self.botrole,self.ordinary]
        self.members={m.id:m for m in [self.actor,self.target,self.reviewer,self.manager,self.supervisor,self.me]}
        self.guild=SimpleNamespace(id=123,owner_id=99,roles=self.all_roles,
            fetch_roles=AsyncMock(return_value=self.all_roles),
            fetch_member=AsyncMock(side_effect=lambda uid:self.members[uid]))
        self.bot.fetch_guild.return_value=self.guild
        async def timeout(until,**kwargs):self.target.timed_out_until=until
        self.target.timeout.side_effect=timeout
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.group=register(self.bot,self.gobj,{'Moderator':111,'Administrator':112,'Community Manager':113},self.store,
            lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,
            lambda i:i.guild.id==123)
    async def asyncTearDown(self):
        self.store.db.close();await self.client.close();self.tmp.cleanup()
    def role(self,id,position,**perms):
        return SimpleNamespace(id=id,position=position,permissions=discord.Permissions(**perms))
    def make_member(self,id,roles,bot=False):
        bits=0
        for r in roles:bits|=r.permissions.value
        p=discord.Permissions(bits)
        if p.administrator:p=discord.Permissions.all()
        return SimpleNamespace(id=id,roles=roles,_roles=[r.id for r in roles if r.id!=123],bot=bot,pending=False,guild_permissions=p,
            is_timed_out=lambda:False,timeout=AsyncMock(),timed_out_until=None)
    def interaction(self,user):
        response=SimpleNamespace(send_message=AsyncMock(),defer=AsyncMock(),edit_message=AsyncMock(),send_modal=AsyncMock())
        response.is_done=lambda:bool(response.defer.await_count or response.send_message.await_count)
        return SimpleNamespace(guild=self.guild,user=user,response=response,followup=SimpleNamespace(send=AsyncMock()))
    async def cmd(self,name,i,*args):await self.group.get_command(name).callback(i,*args)
    async def prepared(self,i,kind='timeout',minutes=10,target=None):
        await self.cmd('zasah',i,target or self.target,app_commands.Choice(name=kind,value=kind),'Porušení pravidla',minutes)
        return i.response.send_message.call_args.kwargs['view']
    async def test_manager_can_moderate_ordinary_member_not_staff(self):
        i=self.interaction(self.supervisor);v=await self.prepared(i,'warning',0)
        await v.children[0].callback(i)
        self.assertEqual(self.store.get(1)['actor'],str(self.supervisor.id))
        j=self.interaction(self.supervisor);v=await self.prepared(j,'warning',0,self.actor)
        await v.children[0].callback(j)
        self.assertEqual(len(self.store.listing(queue='all')),1)
    async def test_manager_revocation_before_confirmation_denies(self):
        i=self.interaction(self.supervisor);v=await self.prepared(i)
        self.supervisor._roles=[];self.supervisor.roles=[self.default]
        await v.children[0].callback(i)
        self.target.timeout.assert_not_awaited()
        self.assertEqual(self.store.listing(queue='all'),[])
    async def test_ban_requires_specific_permission_and_confirms_readback(self):
        self.mod.permissions=discord.Permissions(moderate_members=True,ban_members=True)
        self.botrole.permissions=discord.Permissions(moderate_members=True,ban_members=True)
        self.target.ban=AsyncMock()
        self.guild.fetch_ban=AsyncMock(return_value=SimpleNamespace(user=SimpleNamespace(id=self.target.id)))
        i=self.interaction(self.actor);await self.cmd('ban',i,self.target,'Porušení pravidla')
        self.target.ban.assert_not_awaited()
        await i.response.send_message.call_args.kwargs['view'].children[0].callback(i)
        self.target.ban.assert_awaited_once_with(reason='CYLAB case #1',delete_message_seconds=0)
        self.assertEqual(self.store.get(1)['kind'],'ban')
        self.assertEqual(self.store.get(1)['status'],'applied')
    async def test_ban_without_permission_is_denied(self):
        self.target.ban=AsyncMock()
        i=self.interaction(self.actor);await self.cmd('ban',i,self.target,'Porušení pravidla')
        await i.response.send_message.call_args.kwargs['view'].children[0].callback(i)
        self.target.ban.assert_not_awaited()
        self.assertEqual(self.store.listing(queue='all'),[])
    async def test_context_menu_mute_uses_existing_confirmation(self):
        menu=self.tree.get_command('Moderace člena',guild=self.gobj,type=discord.AppCommandType.user)
        i=self.interaction(self.actor);await menu.callback(i,self.target)
        v=i.followup.send.call_args.kwargs['view']
        j=self.interaction(self.actor);await v.children[1].callback(j)
        modal=j.response.send_modal.call_args.args[0]
        modal.children[0]._value='Porušení pravidla'
        modal.children[1]._value='10'
        k=self.interaction(self.actor);await modal.on_submit(k)
        self.target.timeout.assert_not_awaited()
        confirm=k.response.send_message.call_args.kwargs['view']
        await confirm.children[0].callback(k)
        self.target.timeout.assert_awaited_once()
        self.assertEqual(self.store.get(1)['kind'],'timeout')
    async def test_context_menu_denies_nonstaff(self):
        menu=self.tree.get_command('Moderace člena',guild=self.gobj,type=discord.AppCommandType.user)
        i=self.interaction(self.target);await menu.callback(i,self.actor)
        self.assertNotIn('view',i.response.send_message.call_args.kwargs)
    async def test_unmute_exact_active_timeout(self):
        import datetime
        self.target.timed_out_until=discord.utils.utcnow()+datetime.timedelta(minutes=5)
        self.target.is_timed_out=lambda:self.target.timed_out_until is not None
        i=self.interaction(self.actor);await self.cmd('unmute',i,self.target,'Omezení již není nutné')
        self.target.timeout.assert_not_awaited()
        await i.response.send_message.call_args.kwargs['view'].children[0].callback(i)
        self.target.timeout.assert_awaited_once_with(None,reason='CYLAB case #1')
        self.assertEqual(self.store.get(1)['kind'],'unmute')
        self.assertEqual(self.store.get(1)['status'],'applied')
    async def test_unmute_rejects_changed_timeout(self):
        import datetime
        self.target.timed_out_until=discord.utils.utcnow()+datetime.timedelta(minutes=5)
        i=self.interaction(self.actor);await self.cmd('unmute',i,self.target,'Omezení již není nutné')
        self.target.timed_out_until+=datetime.timedelta(minutes=5)
        await i.response.send_message.call_args.kwargs['view'].children[0].callback(i)
        self.target.timeout.assert_not_awaited()
        self.assertEqual(self.store.listing(queue='all'),[])
    async def test_unban_uses_recorded_ban_and_readback(self):
        uid=100000000000000020
        row=self.store.create(uid,self.actor.id,'ban',0,'Pravidlo');self.store.finish(row['id'],True)
        self.mod.permissions=discord.Permissions(moderate_members=True,ban_members=True)
        self.botrole.permissions=discord.Permissions(moderate_members=True,ban_members=True)
        entry=SimpleNamespace(user=SimpleNamespace(id=uid,bot=False),reason='CYLAB case #1')
        self.guild.fetch_ban=AsyncMock(side_effect=[entry,entry,discord.NotFound(SimpleNamespace(status=404,reason='Not Found'),{'code':10026,'message':'Unknown Ban'})])
        self.guild.unban=AsyncMock()
        i=self.interaction(self.actor);await self.cmd('unban',i,str(uid),'Povolit návrat')
        self.guild.unban.assert_not_awaited()
        await i.followup.send.call_args.kwargs['view'].children[0].callback(i)
        self.guild.unban.assert_awaited_once()
        self.assertEqual(self.store.get(2)['kind'],'unban')
        self.assertEqual(self.store.get(2)['status'],'applied')
    async def test_unban_external_ban_denied_to_moderator(self):
        uid=100000000000000020
        self.mod.permissions=discord.Permissions(moderate_members=True,ban_members=True)
        self.botrole.permissions=discord.Permissions(moderate_members=True,ban_members=True)
        self.guild.fetch_ban=AsyncMock(return_value=SimpleNamespace(user=SimpleNamespace(id=uid,bot=False),reason='External ban'))
        self.guild.unban=AsyncMock()
        i=self.interaction(self.actor);await self.cmd('unban',i,str(uid),'Povolit návrat')
        self.assertNotIn('view',i.followup.send.call_args.kwargs)
        self.guild.unban.assert_not_awaited()
    async def test_direct_mute_preserves_confirmation_and_evidence(self):
        i=self.interaction(self.actor);await self.cmd('mute',i,self.target,10,'Porušení pravidla')
        self.target.timeout.assert_not_awaited()
        view=i.response.send_message.call_args.kwargs['view']
        await view.children[0].callback(i)
        self.target.timeout.assert_awaited_once()
        self.assertEqual(self.store.get(1)['kind'],'timeout')
    async def test_direct_warn_denies_nonstaff(self):
        i=self.interaction(self.target);await self.cmd('warn',i,self.actor,'Porušení pravidla')
        self.assertNotIn('view',i.response.send_message.call_args.kwargs)
        self.assertEqual(self.store.listing(queue='all'),[])
    async def test_timeout_confirmed_not_before_confirmation(self):
        i=self.interaction(self.actor);v=await self.prepared(i)
        self.target.timeout.assert_not_awaited();self.assertEqual(self.store.listing(queue='all'),[])
        await v.children[0].callback(i)
        self.target.timeout.assert_awaited_once()
        self.assertEqual(self.store.get(1)['status'],'applied')
        await v.children[0].callback(i)
        self.target.timeout.assert_awaited_once()
    async def test_warning_only_database(self):
        i=self.interaction(self.actor);v=await self.prepared(i,'warning',0)
        await v.children[0].callback(i)
        self.target.timeout.assert_not_awaited()
        self.assertEqual(self.store.get(1)['kind'],'warning')
    async def test_lost_staff_role(self):
        i=self.interaction(self.actor);v=await self.prepared(i)
        self.actor.roles=[self.default];self.actor._roles=[]
        await v.children[0].callback(i)
        self.target.timeout.assert_not_awaited();self.assertEqual(self.store.listing(queue='all'),[])
    async def test_target_protected_after_preview(self):
        i=self.interaction(self.actor);v=await self.prepared(i)
        self.target.roles.append(self.admin);self.target._roles.append(self.admin.id)
        await v.children[0].callback(i)
        self.target.timeout.assert_not_awaited();self.assertEqual(self.store.listing(queue='all'),[])
    async def test_ambiguous_rest_not_retried(self):
        i=self.interaction(self.actor);v=await self.prepared(i)
        self.target.timeout.side_effect=RuntimeError('simulated transport error')
        await v.children[0].callback(i)
        self.assertEqual(self.store.get(1)['status'],'uncertain')
        j=self.interaction(self.actor);v=await self.prepared(j);await v.children[0].callback(j)
        self.target.timeout.assert_awaited_once()
    async def test_readback_mismatch_is_uncertain(self):
        i=self.interaction(self.actor);v=await self.prepared(i)
        self.target.timeout.side_effect=None
        await v.children[0].callback(i)
        self.assertEqual(self.store.get(1)['status'],'uncertain')
    async def test_other_member_cannot_read_case(self):
        r=self.store.create(20,10,'warning',0,'Test')
        i=self.interaction(self.make_member(25,[self.default]))
        await self.cmd('detail',i,r['id'])
        i.response.send_message.assert_awaited_once_with('Případ není dostupný.',ephemeral=True)
    async def test_subject_can_read_without_internal_ids(self):
        self.store.create(20,10,'warning',0,'Test')
        i=self.interaction(self.target);await self.cmd('detail',i,1)
        e=i.response.send_message.call_args.kwargs['embed'].to_dict()
        self.assertNotIn('Interní identifikátory',str(e));self.assertIn('Nesouhlasíš',str(e))
    async def test_appeal_independent_review(self):
        self.store.create(20,10,'warning',0,'Test')
        i=self.interaction(self.target);await self.cmd('odvolani',i,1,'Nesouhlasím')
        v=i.response.send_message.call_args.kwargs['view'];await v.children[0].callback(i)
        self.assertEqual(self.store.get_appeal(1)['status'],'pending')
        j=self.interaction(self.actor);await self.cmd('posoudit',j,1,True,'Oprava')
        self.assertNotIn('view',j.followup.send.call_args.kwargs)
        k=self.interaction(self.reviewer);await self.cmd('posoudit',k,1,True,'Oprava')
        v=k.followup.send.call_args.kwargs['view'];await v.children[0].callback(k)
        self.assertEqual(self.store.get_appeal(1)['status'],'accepted')
        self.target.timeout.assert_not_awaited()
    async def test_role_drift_denies_staff_listing(self):
        self.store.create(20,10,'warning',0,'Test')
        self.mod.permissions=discord.Permissions.none()
        i=self.interaction(self.actor)
        await self.cmd('fronta',i,app_commands.Choice(name='All',value='all'))
        i.followup.send.assert_awaited_once_with('Přehled není dostupný.',ephemeral=True)
    async def test_admin_reconciliation_no_repeat_timeout(self):
        self.store.create(20,10,'timeout',5,'Test');self.store.finish(1,False)
        i=self.interaction(self.manager);await self.cmd('overit',i,1,False,'Audit zkontrolován')
        v=i.followup.send.call_args.kwargs['view'];await v.children[0].callback(i)
        self.assertEqual(self.store.get(1)['status'],'not_applied');self.target.timeout.assert_not_awaited()

    async def test_staff_reads_defer_before_rest(self):
        self.store.create(20,10,'warning',0,'Test')
        i=self.interaction(self.actor)
        async def fetch():
            i.response.defer.assert_awaited_once_with(ephemeral=True,thinking=True)
            return self.all_roles
        self.guild.fetch_roles.side_effect=fetch
        await self.cmd('fronta',i,app_commands.Choice(name='All',value='all'))
        i.followup.send.assert_awaited_once()
        self.assertTrue(i.followup.send.call_args.kwargs['ephemeral'])
        self.assertIn('Moderátorské centrum',str(i.followup.send.call_args.kwargs['embed'].to_dict()))

    async def test_stale_cached_staff_role_cannot_authorize(self):
        i=self.interaction(self.actor);v=await self.prepared(i)
        self.actor._roles=[]
        await v.children[0].callback(i)
        self.target.timeout.assert_not_awaited();self.assertEqual(self.store.listing(queue='all'),[])
    async def test_raw_protected_role_missing_from_cache_blocks_target(self):
        i=self.interaction(self.actor);v=await self.prepared(i)
        self.target._roles.append(self.admin.id)
        await v.children[0].callback(i)
        self.target.timeout.assert_not_awaited();self.assertEqual(self.store.listing(queue='all'),[])
    async def test_unknown_raw_role_fails_closed(self):
        i=self.interaction(self.actor);v=await self.prepared(i)
        self.target._roles.append(999)
        await v.children[0].callback(i)
        self.target.timeout.assert_not_awaited();self.assertEqual(self.store.listing(queue='all'),[])
    async def test_fresh_owner_drift_denies_staff_action(self):
        i=self.interaction(self.actor);v=await self.prepared(i)
        self.bot.fetch_guild.return_value=SimpleNamespace(id=123,owner_id=20)
        await v.children[0].callback(i)
        self.target.timeout.assert_not_awaited();self.assertEqual(self.store.listing(queue='all'),[])
    async def test_missing_expected_role_denies_staff_listing(self):
        self.guild.fetch_roles.return_value=[r for r in self.all_roles if r.id!=112]
        i=self.interaction(self.actor)
        await self.cmd('fronta',i,app_commands.Choice(name='All',value='all'))
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
    async def test_wrong_target_identity_denies_action(self):
        i=self.interaction(self.actor);v=await self.prepared(i)
        self.members[20]=self.reviewer
        await v.children[0].callback(i)
        self.target.timeout.assert_not_awaited();self.assertEqual(self.store.listing(queue='all'),[])
    async def test_wrong_timeout_readback_identity_uncertain(self):
        i=self.interaction(self.actor);v=await self.prepared(i)
        async def timeout(until,**kwargs):
            self.members[20]=self.make_member(21,[self.default])
            self.members[20].timed_out_until=until
        self.target.timeout.side_effect=timeout
        await v.children[0].callback(i)
        self.assertEqual(self.store.get(1)['status'],'uncertain')
    async def test_cancelled_timeout_is_uncertain(self):
        import asyncio
        i=self.interaction(self.actor);v=await self.prepared(i)
        self.target.timeout.side_effect=asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):await v.children[0].callback(i)
        self.assertEqual(self.store.get(1)['status'],'uncertain')
    async def test_rest_timeout_no_action(self):
        import asyncio
        i=self.interaction(self.actor);v=await self.prepared(i)
        self.guild.fetch_roles.side_effect=asyncio.TimeoutError()
        await v.children[0].callback(i)
        self.target.timeout.assert_not_awaited();self.assertEqual(self.store.listing(queue='all'),[])

    def accepted(self,kind='warning'):
        r=self.store.create(20,10,kind,0 if kind=='warning' else 5,'Test')
        if kind=='timeout':self.store.finish(r['id'],True)
        self.store.appeal(r['id'],20,'Nesouhlas')
        self.store.decide(r['id'],30,True,'Uznáno')
        return r['id']
    async def test_warning_remedy_visible_and_no_discord_mutation(self):
        cid=self.accepted()
        i=self.interaction(self.reviewer);await self.cmd('naprava',i,cid,'Oprava evidence')
        self.assertIsNone(self.store.remedy(cid))
        await i.followup.send.call_args.kwargs['view'].children[0].callback(i)
        self.assertEqual(self.store.remedy(cid)['outcome'],'warning_invalidated')
        self.target.timeout.assert_not_awaited()
        j=self.interaction(self.target);await self.cmd('detail',j,cid)
        self.assertIn('Varování zneplatněno',str(j.response.send_message.call_args.kwargs['embed'].to_dict()))
    async def test_timeout_remedy_denies_active_timeout_then_records_inactive(self):
        import datetime
        cid=self.accepted('timeout')
        self.target.timed_out_until=discord.utils.utcnow()+datetime.timedelta(minutes=1)
        i=self.interaction(self.reviewer);await self.cmd('naprava',i,cid,'Ověřeno')
        await i.followup.send.call_args.kwargs['view'].children[0].callback(i)
        self.assertIsNone(self.store.remedy(cid))
        self.target.timed_out_until=None
        j=self.interaction(self.reviewer);await self.cmd('naprava',j,cid,'Ověřeno')
        await j.followup.send.call_args.kwargs['view'].children[0].callback(j)
        self.assertEqual(self.store.remedy(cid)['outcome'],'timeout_inactive')
        self.target.timeout.assert_not_awaited()
    async def test_original_moderator_and_role_loss_cannot_close_remedy(self):
        cid=self.accepted()
        i=self.interaction(self.actor);await self.cmd('naprava',i,cid,'Oprava')
        self.assertNotIn('view',i.followup.send.call_args.kwargs)
        j=self.interaction(self.reviewer);await self.cmd('naprava',j,cid,'Oprava')
        v=j.followup.send.call_args.kwargs['view'];self.reviewer._roles=[]
        await v.children[0].callback(j)
        self.assertIsNone(self.store.remedy(cid))

    async def test_ticket_link_not_disclosed_to_subject_or_staff_detail(self):
        cid=self.store.create(20,10,'warning',0,'Test')['id']
        self.store.ticket_link(cid,7654321,30,40)
        i=self.interaction(self.target);await self.cmd('detail',i,cid)
        e=str(i.response.send_message.call_args.kwargs['embed'].to_dict())
        self.assertNotIn('bezpečnostní hlášení',e);self.assertNotIn('7654321',e)
        j=self.interaction(self.reviewer);await self.cmd('detail',j,cid)
        e=str(j.followup.send.call_args.kwargs['embed'].to_dict())
        self.assertIn('Propojená bezpečnostní hlášení',e);self.assertNotIn('7654321',e)

    async def test_promoted_subject_does_not_see_safety_link_events(self):
        cid=self.store.create(20,10,'warning',0,'Test')['id']
        self.store.ticket_link(cid,7654321,30,40)
        self.target.roles.append(self.mod);self.target._roles.append(self.mod.id)
        self.target.guild_permissions=discord.Permissions(moderate_members=True)
        i=self.interaction(self.target);await self.cmd('detail',i,cid)
        e=str(i.followup.send.call_args.kwargs['embed'].to_dict())
        self.assertNotIn('bezpečnostní hlášení',e);self.assertNotIn('safety_ticket_',e)

    async def test_queue_selection_and_back_rechecks_staff(self):
        cid=self.store.create(20,10,'warning',0,'Test')['id']
        self.store.appeal(cid,20,'Nesouhlas')
        i=self.interaction(self.reviewer);await self.cmd('fronta',i,app_commands.Choice(name='Odvolání',value='appeals'))
        view=i.followup.send.call_args.kwargs['view'];view.children[0]._values=[str(cid)]
        j=self.interaction(self.reviewer);await view.children[0].callback(j)
        kw=j.followup.send.call_args.kwargs
        self.assertIn(f'#{cid}',kw['embed'].title)
        self.assertIn('/moderace posoudit',str(kw['embed'].to_dict()))
        self.assertTrue(kw['ephemeral'])
        self.reviewer._roles=[]
        k=self.interaction(self.reviewer);await kw['view'].children[0].callback(k)
        self.assertNotIn('embed',k.followup.send.call_args.kwargs)
    async def test_stale_case_selection_denied(self):
        cid=self.store.create(20,10,'warning',0,'Test')['id']
        self.store.appeal(cid,20,'Test')
        i=self.interaction(self.reviewer);await self.cmd('fronta',i,app_commands.Choice(name='Odvolání',value='appeals'))
        v=i.followup.send.call_args.kwargs['view'];v.children[0]._values=[str(cid)]
        self.store.decide(cid,40,True,'Oprava')
        j=self.interaction(self.reviewer);await v.children[0].callback(j)
        self.assertNotIn('embed',j.followup.send.call_args.kwargs)
    async def test_queue_cursor_and_foreign_view_denied(self):
        for _ in range(12):self.store.create(20,10,'warning',0,'Test')
        i=self.interaction(self.reviewer);await self.cmd('fronta',i,app_commands.Choice(name='All',value='all'))
        v=i.followup.send.call_args.kwargs['view']
        self.assertEqual(len(v.children[0].options),10)
        other=self.interaction(self.actor);await v.children[2].callback(other)
        self.assertNotIn('embed',other.response.send_message.call_args.kwargs)
        j=self.interaction(self.reviewer);await v.children[2].callback(j)
        self.assertEqual([o.value for o in j.followup.send.call_args.kwargs['view'].children[0].options],['2','1'])
    async def test_member_selects_own_case_only(self):
        cid=self.store.create(20,10,'warning',0,'Test')['id']
        self.store.create(30,10,'warning',0,'Jiný')
        i=self.interaction(self.target);await self.cmd('moje',i)
        v=i.response.send_message.call_args.kwargs['view']
        self.assertEqual([o.value for o in v.children[0].options],[str(cid)])
        v.children[0]._values=[str(cid)]
        j=self.interaction(self.target);await v.children[0].callback(j)
        self.assertNotIn('Interní identifikátory',str(j.response.send_message.call_args.kwargs['embed'].to_dict()))
    async def test_promoted_subject_gets_member_detail_only(self):
        cid=self.store.create(20,10,'warning',0,'Test')['id']
        self.target.roles.append(self.admin);self.target._roles.append(self.admin.id)
        self.target.guild_permissions=discord.Permissions.all()
        i=self.interaction(self.target);await self.cmd('detail',i,cid)
        card=str(i.followup.send.call_args.kwargs['embed'].to_dict())
        self.assertNotIn('Interní identifikátory',card);self.assertNotIn('Audit (poslední události)',card)
