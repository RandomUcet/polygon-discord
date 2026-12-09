import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from navigator import capabilities,missing_permissions,BASE_PERMISSIONS
from navigator_ui import register,safe_ticket_panel

class NavigatorPolicyTests(unittest.TestCase):
    roles={'Administrator':1,'Moderator':2,'ACL · Editorial':3,'Education Team':5,'Events Team':6,'Community Manager':7,'Infrastructure':9}
    def cap(self,roles=(),visible=(),write=(),owner=False,installed=True,mutations=True):
        return capabilities(roles,owner,self.roles,set(visible),set(write),installed,mutations,False)
    def test_member_only_visible_sections(self):
        sections,team=self.cap(visible=['help'])
        self.assertEqual(sections,{'start','learn','support'});self.assertEqual(team,set())
    def test_research_editorial_not_moderation(self):
        sections,team=self.cap([3],['security'],['security'])
        self.assertEqual(team,{'editorial','observatory'});self.assertIn('team',sections)
    def test_editorial_requires_writable_channel(self):
        self.assertEqual(self.cap([3],['brief'])[1],set())
    def test_education_only_visible_forums(self):
        self.assertEqual(self.cap([5],['archive'])[1],{'knowledge'})
    def test_timeout_and_uninstalled_hide_team(self):
        self.assertEqual(self.cap([1],owner=True,mutations=False)[1],set())
        self.assertEqual(self.cap([1],owner=True,installed=False)[1],set())
    def test_owner_control(self):
        self.assertIn('control',self.cap(owner=True)[1])
    def test_owner_control_separate_from_team(self):
        sections,team=self.cap(owner=True)
        self.assertIn('control',sections)
        self.assertNotIn('control',self.cap([1])[0])
    def test_discovery_only_showcase(self):
        self.assertIn('community',self.cap(visible=['show'])[0])
    def test_permission_flags(self):
        p=discord.Permissions.none()
        self.assertEqual(missing_permissions(p)['Základní provoz'],BASE_PERMISSIONS)
        p=discord.Permissions.all()
        self.assertTrue(all(not v for v in missing_permissions(p).values()))

class NavigatorUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client=discord.Client(intents=discord.Intents.none());self.tree=app_commands.CommandTree(self.client)
        self.roles=NavigatorPolicyTests.roles
        self.bot=SimpleNamespace(tree=self.tree,installed=True,user=SimpleNamespace(id=900),is_ready=lambda:True,latency=.01)
        self.g=SimpleNamespace(id=123,owner_id=99,me=SimpleNamespace(id=900))
        self.channels={}
        self.g.get_channel=lambda cid:self.channels.get(cid)
        self.g.fetch_member=AsyncMock()
        self.ids={'general':200,'archive':201,'security':202,'cylab':203}
        for k,cid in self.ids.items():
            c=MagicMock(spec=discord.ForumChannel if k=='archive' else discord.TextChannel);c.guild=self.g;c.mention=f'<#{cid}>'
            c.permissions_for.return_value=SimpleNamespace(view_channel=k!='cylab',send_messages=True)
            self.channels[cid]=c
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.open=register(self.bot,discord.Object(id=123),self.roles,self.ids,SimpleNamespace(get=lambda k:None),
            lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123,lambda:False)
        self.group=self.tree.get_command('system',guild=discord.Object(id=123))
    async def asyncTearDown(self):await self.client.close()
    def user(self,uid=10,roles=(),pending=False,timed=False):
        return SimpleNamespace(id=uid,roles=[discord.Object(id=x) for x in roles],bot=False,pending=pending,is_timed_out=lambda:timed,guild_permissions=discord.Permissions.none())
    def interaction(self,u=None):
        response=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock(),defer=AsyncMock())
        response.is_done=lambda:bool(response.defer.await_count or response.send_message.await_count)
        return SimpleNamespace(guild=self.g,user=u or self.user(),response=response,followup=SimpleNamespace(send=AsyncMock()))
    def selector(self,v):
        return next(x for x in v.walk_children() if isinstance(x,discord.ui.Select))
    def refresh(self,v):
        return next(x for x in v.walk_children() if isinstance(x,discord.ui.Button) and x.label=='Obnovit')
    def payload(self,kwargs):
        self.assertNotIn('embed',kwargs)
        self.assertIsInstance(kwargs['view'],discord.ui.LayoutView)
        return str(kwargs['view'].to_components())
    async def test_private_navigator(self):
        i=self.interaction();await self.open(i)
        kw=i.response.send_message.call_args.kwargs;self.assertTrue(kw['ephemeral'])
        self.assertNotIn('team',[o.value for o in self.selector(kw['view']).options])
        self.assertNotIn('<#203>','\n'.join(x.content for x in kw['view'].walk_children() if isinstance(x,discord.ui.TextDisplay)))
    async def test_research_sees_observatory(self):
        i=self.interaction(self.user(roles=[3]));await self.open(i)
        v=i.response.send_message.call_args.kwargs['view'];self.selector(v)._values=['team']
        j=self.interaction(i.user);await self.selector(v).callback(j)
        e=self.payload(j.response.edit_message.call_args.kwargs)
        self.assertIn('Observatory',e);self.assertNotIn('Moderace a podpora',e)
    async def test_selection_rechecks_roles(self):
        i=self.interaction(self.user(roles=[3]));await self.open(i)
        v=i.response.send_message.call_args.kwargs['view'];self.selector(v)._values=['team']
        i.user.roles=[];j=self.interaction(i.user);await self.selector(v).callback(j)
        self.assertIn('Můj CYLAB',self.payload(j.response.edit_message.call_args.kwargs))
    async def test_other_user_rejected(self):
        i=self.interaction();await self.open(i)
        v=i.response.send_message.call_args.kwargs['view'];self.selector(v)._values=['learn']
        j=self.interaction(self.user(20));await self.selector(v).callback(j)
        j.response.edit_message.assert_not_awaited()
    async def test_pending_member_rejected(self):
        i=self.interaction(self.user(pending=True));await self.open(i)
        self.assertNotIn('view',i.response.send_message.call_args.kwargs)
    async def test_diagnostics_role_loss(self):
        i=self.interaction(self.user(roles=[1]))
        self.g.fetch_member.side_effect=[self.user(),self.user(900)]
        await self.group.get_command('kontrola').callback(i)
        self.assertNotIn('embed',i.followup.send.call_args.kwargs)
    async def test_diagnostics_no_false_readiness(self):
        i=self.interaction(self.user(roles=[1]));me=self.user(900);me.guild_permissions=discord.Permissions.all()
        self.g.fetch_member.side_effect=[i.user,me]
        await self.group.get_command('kontrola').callback(i)
        e=str(i.followup.send.call_args.kwargs['embed'].to_dict())
        self.assertIn('Administrator',e);self.assertIn('Vypnuto konfigurací',e)
        self.assertTrue(i.followup.send.call_args.kwargs['ephemeral'])

    async def test_native_command_mentions(self):
        self.bot.command_ids={'zacni':100000000000000001}
        i=self.interaction();await self.open(i)
        e=self.payload(i.response.send_message.call_args.kwargs)
        self.assertIn('</zacni:100000000000000001>',e)
        self.assertIn('**/role**',e)
    async def test_admin_no_owner_only_links(self):
        i=self.interaction(self.user(roles=[1]));await self.open(i)
        v=i.response.send_message.call_args.kwargs['view']
        self.assertNotIn('control',[o.value for o in self.selector(v).options])
        self.selector(v)._values=['team']
        j=self.interaction(i.user);await self.selector(v).callback(j)
        e=self.payload(j.response.edit_message.call_args.kwargs)
        self.assertIn('/system kontrola',e);self.assertNotIn('/system retence',e)
    async def test_owner_control_compact(self):
        i=self.interaction(self.user(99));await self.open(i)
        v=i.response.send_message.call_args.kwargs['view']
        self.assertIn('control',[o.value for o in self.selector(v).options])
        self.selector(v)._values=['control']
        j=self.interaction(i.user);await self.selector(v).callback(j)
        kw=j.response.edit_message.call_args.kwargs
        e=self.payload(kw)
        self.assertIn('Control Centre',e)
        self.assertLessEqual(sum(isinstance(x,discord.ui.TextDisplay) for x in kw['view'].walk_children()),8)
        self.assertIn('/system retence',e)
    async def test_refresh_rechecks_access(self):
        i=self.interaction(self.user(99));await self.open(i)
        v=i.response.send_message.call_args.kwargs['view'];self.selector(v)._values=['control']
        j=self.interaction(i.user);await self.selector(v).callback(j)
        v=j.response.edit_message.call_args.kwargs['view']
        self.g.owner_id=88
        k=self.interaction(i.user);await self.refresh(v).callback(k)
        self.assertIn('Můj CYLAB',self.payload(k.response.edit_message.call_args.kwargs))
    async def test_other_user_refresh_denied(self):
        i=self.interaction();await self.open(i)
        v=i.response.send_message.call_args.kwargs['view']
        j=self.interaction(self.user(20));await self.refresh(v).callback(j)
        j.response.edit_message.assert_not_awaited()

class TicketPanelTests(unittest.TestCase):
    def message(self):
        return SimpleNamespace(author=SimpleNamespace(id=900),webhook_id=None,content='',attachments=[],
            embeds=[discord.Embed(title="Community Desk | Jak ti můžeme pomoci?").set_footer(text='POLYGON  /  COMMUNITY SERVICES / 01  •  Technologie patří všem.')],
            components=[SimpleNamespace(children=[SimpleNamespace(custom_id='polygon:ticket:open:v1')])])
    def test_known_panel(self):self.assertTrue(safe_ticket_panel(self.message(),900))
    def test_custom_content_and_components_preserved(self):
        m=self.message();m.content='Custom';self.assertFalse(safe_ticket_panel(m,900))
        m=self.message();m.components[0].children.append(SimpleNamespace(custom_id='custom'));self.assertFalse(safe_ticket_panel(m,900))
    def test_unknown_embed_and_author(self):
        m=self.message();m.embeds.append(discord.Embed());self.assertFalse(safe_ticket_panel(m,900))
        self.assertFalse(safe_ticket_panel(self.message(),901))

    def test_unknown_footer_preserved(self):
        m=self.message();m.embeds[0].set_footer(text='POLYGON / custom');self.assertFalse(safe_ticket_panel(m,900))


class ControlCentreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import tempfile
        from pathlib import Path
        from audit_stream import AuditStream
        from audit_retention import Retention
        from challenges import Challenges
        from culture import Culture
        from desk import Desk
        from digests import Digests
        from editorial import Editorial
        from event_notifications import Notices
        from events import Events
        from gateway import Gateway,config as gateway_config
        from guard import Guard
        from intelligence import Intelligence
        from knowledge import Knowledge
        from moderation import Moderation
        from navigator_ui import register_control_centre
        from voice import VoiceRooms
        from worker_health import WorkerHealth
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name)
        self.cases=Desk(root/'cases.sqlite3')
        self.articles=Editorial(root/'editorial.sqlite3')
        self.knowledge=Knowledge(root/'knowledge.sqlite3')
        self.moderation=Moderation(root/'moderation.sqlite3')
        self.culture=Culture(root/'culture.sqlite3')
        self.voice=VoiceRooms(root/'voice.sqlite3')
        self.events=Events(root/'events.sqlite3')
        self.challenges=Challenges(root/'challenges.sqlite3')
        self.audit_store=AuditStream(self.moderation,self.cases)
        self.retention=Retention(self.audit_store)
        self.guard_store=Guard(self.audit_store)
        self.notices=Notices(self.events)
        self.digests=Digests(self.culture)
        self.intel=Intelligence(self.cases,self.articles,self.knowledge,self.culture,self.events,self.challenges,self.voice,self.moderation)
        self.health=WorkerHealth();self.health.add('editorial',60,True)
        self.worker=SimpleNamespace(running=False,is_running=lambda:self.worker.running,start=lambda:setattr(self.worker,'running',True))
        self.client=discord.Client(intents=discord.Intents.none());self.tree=app_commands.CommandTree(self.client)
        self.gobj=discord.Object(id=123)
        self.owner_id=100000000000000099
        self.g=SimpleNamespace(id=123,owner_id=self.owner_id,me=SimpleNamespace(id=900))
        self.g.fetch_member=AsyncMock()
        self.g.fetch_roles=AsyncMock(return_value=[SimpleNamespace(id=123),SimpleNamespace(id=1)])
        self.bot=SimpleNamespace(tree=self.tree,installed=True,user=SimpleNamespace(id=900),is_ready=lambda:True,latency=.02,panel_results={'desk':'already-current'},command_ids={},fetch_guild=AsyncMock(return_value=self.g))
        self.group=app_commands.Group(name='system',description='sys')
        self.tree.add_command(self.group,guild=self.gobj)
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.resync=AsyncMock(return_value={'desk':'updated'})
        self.audit_svc=SimpleNamespace(active=lambda:False,provision=AsyncMock())
        self.state=SimpleNamespace(get=lambda k:None)
        self.open_cc=register_control_centre(self.bot,self.gobj,{'Administrator':1},root,{
            'intelligence':self.intel,'desk':self.cases,'voice':self.voice,'state':self.state,'articles':self.articles,
            'audit_store':self.audit_store,'audit':self.audit_svc,'notices':self.notices,'digests':self.digests,
            'health':self.health,'workers':{'editorial':self.worker},'guard_store':self.guard_store,
            'retention':self.retention,'gateway':Gateway(gateway_config({})),'challenges':self.challenges,
            'flags':lambda:{'Uvítání':False},
        },lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123,self.resync)
    async def asyncTearDown(self):
        for s in (self.cases,self.articles,self.knowledge,self.moderation,self.culture,self.voice,self.events,self.challenges):s.db.close()
        await self.client.close();self.tmp.cleanup()
    def user(self,uid=99,roles=()):
        return SimpleNamespace(id=uid,roles=[discord.Object(id=r) for r in roles],_roles=list(roles),bot=False,pending=False,is_timed_out=lambda:False,guild_permissions=discord.Permissions.none())
    def interaction(self,u):
        resp=SimpleNamespace(send_message=AsyncMock(),edit_message=AsyncMock(),defer=AsyncMock(),send_modal=AsyncMock())
        resp.is_done=lambda:bool(resp.defer.await_count or resp.send_message.await_count)
        return SimpleNamespace(guild=self.g,user=u,response=resp,followup=SimpleNamespace(send=AsyncMock()),edit_original_response=AsyncMock())
    def _assert_v2(self,kwargs):
        self.assertNotIn('embed',kwargs)
        self.assertNotIn('embeds',kwargs)
        view=kwargs['view']
        self.assertIsInstance(view,discord.ui.LayoutView)
        self.assertLessEqual(view.total_children_count,40)
        for item in view.walk_children():
            if isinstance(item,discord.ui.ActionRow):
                self.assertLessEqual(len(item.children),5)
            elif isinstance(item,discord.ui.Container):
                self.assertIn(item.accent_colour.value,(0xE15C19,0x313131))
        return view,str(view.to_components())
    def _selects(self,view):
        return [c for c in view.walk_children() if isinstance(c,discord.ui.Select)]
    def _buttons(self,view):
        return [c for c in view.walk_children() if isinstance(c,discord.ui.Button)]
    async def test_owner_guard_toggle_worker_restart_and_open_lab_tab(self):
        owner=self.user(self.owner_id);self.g.fetch_member.return_value=owner
        # Security tab -> open flood rule -> toggle on
        i=self.interaction(owner);await self.open_cc(i,'security')
        view,_=self._assert_v2(i.followup.send.call_args.kwargs)
        rsel=[s for s in self._selects(view) if 'Guard' in (s.placeholder or '')][0]
        rsel._values=['flood']
        j=self.interaction(owner);await rsel.callback(j)
        rview,rtxt=self._assert_v2(j.edit_original_response.call_args.kwargs)
        self.assertIn('Zahlcení zprávami',rtxt)
        self.assertNotIn('Vypnuto · Vypnuto',rtxt)
        toggle=[b for b in self._buttons(rview) if b.label in ('Zapnout pravidlo','Vypnout pravidlo')][0]
        k=self.interaction(owner);await toggle.callback(k)
        self._assert_v2(k.edit_original_response.call_args.kwargs)
        self.assertEqual(self.guard_store.rules()['flood']['enabled'],1)
        # Workers tab -> start stopped loop
        w_i=self.interaction(owner);await self.open_cc(w_i,'workers')
        wview,_=self._assert_v2(w_i.followup.send.call_args.kwargs)
        btn=[b for b in self._buttons(wview) if 'Spustit' in (b.label or '')][0]
        w_j=self.interaction(owner);await btn.callback(w_j)
        self._assert_v2(w_j.edit_original_response.call_args.kwargs)
        self.assertTrue(self.worker.running)
        # Integrations / Open Lab tab renders pending lab requests using env_type
        self.challenges.create_lab_request(100000000000000010,'sandbox','Testování izolovaného Linux prostředí pro výuku.',4)
        l_i=self.interaction(owner);await self.open_cc(l_i,'integrations')
        _,ltxt=self._assert_v2(l_i.followup.send.call_args.kwargs)
        self.assertIn('Čekající žádosti Open Lab (1)',ltxt)
    async def test_admin_is_read_only_on_security_and_workers(self):
        adm=self.user(50,roles=(1,));self.g.fetch_member.return_value=adm
        for tab in ('security','workers'):
            i=self.interaction(adm);await self.open_cc(i,tab)
            view,_=self._assert_v2(i.followup.send.call_args.kwargs)
            # Admin only gets section selector + refresh button (no owner mutation controls)
            self.assertEqual(len(self._selects(view)),1)
            self.assertEqual([b.label for b in self._buttons(view)],['Obnovit'])
        # Non-staff member is rejected
        member=self.user(77);self.g.fetch_member.return_value=member
        m_i=self.interaction(member);await self.open_cc(m_i,'overview')
        self.assertTrue(m_i.followup.send.await_count)
        self.assertIn('vlastníkovi',m_i.followup.send.call_args.args[0].lower())
    async def test_all_tabs_render_v2_and_panel_resync_confirmation(self):
        owner=self.user(self.owner_id);self.g.fetch_member.return_value=owner
        for tab in ('overview','setup','content','news','security','capacity','workers'):
            i=self.interaction(owner);await self.open_cc(i,tab)
            _,txt=self._assert_v2(i.followup.send.call_args.kwargs)
            self.assertNotIn('Aktivní · Aktivní',txt)
            self.assertNotIn('Vypnuto · Vypnuto',txt)
        # Setup tab -> Obnovit panely -> ConfirmOp V2 -> Potvrdit executes resync
        s_i=self.interaction(owner);await self.open_cc(s_i,'setup')
        sview,_=self._assert_v2(s_i.followup.send.call_args.kwargs)
        resync_btn=[b for b in self._buttons(sview) if b.label=='Obnovit panely'][0]
        c_i=self.interaction(owner);await resync_btn.callback(c_i)
        cview,ctxt=self._assert_v2(c_i.edit_original_response.call_args.kwargs)
        self.assertIn('Obnova panelů',ctxt)
        confirm_btn=[b for b in self._buttons(cview) if b.label=='Potvrdit obnovu panelů'][0]
        done_i=self.interaction(owner);await confirm_btn.callback(done_i)
        _,dtxt=self._assert_v2(done_i.edit_original_response.call_args.kwargs)
        self.resync.assert_awaited_once()
        self.assertIn('Panely znovu ověřeny',dtxt)
        replay=self.interaction(owner);await confirm_btn.callback(replay)
        self.resync.assert_awaited_once()
        self.assertIn('již bylo použito',replay.followup.send.call_args.args[0])
