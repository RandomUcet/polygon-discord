import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from permission_audit import Role,Overwrite,base_bits,effective,missing,self_role_issues,private_issues,channel_plan,audit_private_issues,AUDIT_READ,AUDIT_WRITE
from permission_audit_ui import audit,acl,register
from community_roles import ALLOWED

def bits(**kwargs):return discord.Permissions(**kwargs).value

class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.roles={1:Role(1,0,bits(view_channel=True,send_messages=True)),
            2:Role(2,2,bits(administrator=True,manage_roles=True)),
            3:Role(3,1,0),4:Role(4,3,0)}
    def test_strip_admin_all_roles(self):
        self.assertTrue(discord.Permissions(base_bits(self.roles,1,[2],False)).administrator)
        p=discord.Permissions(base_bits(self.roles,1,[2]))
        self.assertFalse(p.administrator);self.assertTrue(p.manage_roles)
    def test_everyone_deny_not_bypassed(self):
        ow=[Overwrite('role',1,0,bits(view_channel=True))]
        self.assertIn('view_channel',missing(effective(self.roles,1,[2],100,ow),('view_channel',)))
    def test_role_allow_wins_conflicting_roles(self):
        ow=[Overwrite('role',1,0,bits(view_channel=True)),
            Overwrite('role',2,0,bits(view_channel=True)),Overwrite('role',3,bits(view_channel=True),0)]
        self.assertEqual(missing(effective(self.roles,1,[2,3],100,ow),('view_channel',)),())
    def test_member_deny_last(self):
        ow=[Overwrite('role',3,bits(view_channel=True),0),Overwrite('member',100,0,bits(view_channel=True))]
        self.assertEqual(missing(effective(self.roles,1,[3],100,ow),('view_channel','send_messages')),('view_channel','send_messages'))
    def test_member_allow_last(self):
        ow=[Overwrite('role',1,0,bits(view_channel=True)),Overwrite('member',100,bits(view_channel=True),0)]
        self.assertEqual(missing(effective(self.roles,1,[],100,ow),('view_channel',)),())
    def test_unrelated_member_overwrite_ignored(self):
        ow=[Overwrite('role',1,0,bits(view_channel=True)),Overwrite('member',101,bits(view_channel=True),0)]
        self.assertTrue(missing(effective(self.roles,1,[],100,ow),('view_channel',)))
    def test_missing_role_rejected(self):
        with self.assertRaises(ValueError):effective(self.roles,1,[999],100,[])
        with self.assertRaises(ValueError):effective(self.roles,1,[],100,[Overwrite('role',999,0,1)])
    def test_duplicate_and_conflicting_acl_rejected(self):
        o=Overwrite('role',1,0,1)
        with self.assertRaises(ValueError):effective(self.roles,1,[],100,[o,o])
        with self.assertRaises(ValueError):effective(self.roles,1,[],100,[Overwrite('role',1,1,1)])
    def test_send_and_connect_dependencies(self):
        p=bits(view_channel=True,embed_links=True,attach_files=True,move_members=True)
        self.assertEqual(missing(p,('embed_links','attach_files','move_members')),('embed_links','attach_files','move_members'))
    def test_profile_hierarchy_and_acl(self):
        mapped={'Linux':3,'Networking':4}
        issues=self_role_issues(self.roles,1,[2],mapped,[])
        self.assertNotIn('Linux',issues);self.assertIn('hierarchie / Manage Roles',issues['Networking'])
        issues=self_role_issues(self.roles,1,[2],mapped,[[Overwrite('role',3,0,bits(view_channel=True))]])
        self.assertIn('kanálové ACL',issues['Linux'])
    def test_profile_with_guild_permissions_rejected(self):
        issues=self_role_issues(self.roles,1,[2],{'Linux':2},[])
        self.assertIn('není čistě profilová',issues['Linux'])
    def private(self,closed=False):
        read=bits(view_channel=True,read_message_history=True)
        write=read|bits(send_messages=True)
        block=bits(send_messages=True,send_messages_in_threads=True,create_public_threads=True,create_private_threads=True)
        return [Overwrite('role',1,0,bits(view_channel=True)),Overwrite('member',100,write,0),
            Overwrite('role',2,read if closed else write,block if closed else 0),
            Overwrite('member',101,read if closed else write,block if closed else 0)]
    def test_private_open_and_closed(self):
        self.assertEqual(private_issues(self.private(),1,100,{2},101),())
        self.assertEqual(private_issues(self.private(True),1,100,{2},101,True),())
    def test_private_extra_grant_detected(self):
        ow=self.private()+[Overwrite('role',3,bits(view_channel=True),0)]
        self.assertTrue(private_issues(ow,1,100,{2},101))
    def test_closed_thread_write_detected(self):
        ow=self.private(True);ow[-1]=Overwrite('member',101,bits(view_channel=True,read_message_history=True),bits(send_messages=True))
        self.assertIn('uzavřený případ nemá zákaz zápisu do vláken',private_issues(ow,1,100,{2},101,True))
    def audit_acl(self):
        def ow(kind,id,**flags):
            a,d=discord.PermissionOverwrite(**flags).pair()
            return Overwrite(kind,id,a.value,d.value)
        return [ow('role',1,view_channel=False),ow('member',100,**AUDIT_WRITE),ow('role',2,**AUDIT_READ)]
    def test_audit_exact_private_policy(self):
        self.assertEqual(audit_private_issues(self.audit_acl(),1,100,{2}),())
    def test_audit_staff_write_drift(self):
        ow=self.audit_acl();r=ow[-1]
        ow[-1]=Overwrite(r.kind,r.id,r.allow|bits(send_messages=True),r.deny&~bits(send_messages=True))
        self.assertTrue(audit_private_issues(ow,1,100,{2}))
    def test_audit_extra_member_denied(self):
        ow=self.audit_acl()+[Overwrite('member',101,bits(view_channel=True),0)]
        self.assertTrue(audit_private_issues(ow,1,100,{2}))
    def test_audit_webhook_requires_view(self):
        self.assertEqual(missing(bits(manage_webhooks=True),('manage_webhooks',)),('manage_webhooks',))
    def test_channel_plan_opt_in(self):
        self.assertNotIn('voice_entry',[x[0] for x in channel_plan({}, {})])
        self.assertIn('voice_entry',[x[0] for x in channel_plan({}, {'voice_category':5})])

class AuditTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client=discord.Client(intents=discord.Intents.none())
        self.tree=app_commands.CommandTree(self.client)
        self.g=SimpleNamespace(id=1,owner_id=99)
        self.g.fetch_member=AsyncMock(return_value=SimpleNamespace(_roles=[2]))
        self.g.fetch_roles=AsyncMock(return_value=[
            SimpleNamespace(id=1,position=0,permissions=discord.Permissions(view_channel=True),managed=False),
            SimpleNamespace(id=2,position=2,permissions=discord.Permissions(administrator=True,manage_roles=True),managed=False)])
        self.g.fetch_channels=AsyncMock(return_value=[])
        self.state={}
        self.desk=SimpleNamespace(phase=lambda _: 'open')
        self.bot=SimpleNamespace(tree=self.tree,user=SimpleNamespace(id=100))
        group=app_commands.Group(name='system',description='test');self.tree.add_command(group,guild=discord.Object(id=1))
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.group=register(self.bot,discord.Object(id=1),{}, {},self.state,self.desk,lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==1)
    async def asyncTearDown(self):await self.client.close()
    async def test_report_missing_objects_no_mutation(self):
        r=await audit(self.g,100,{}, {},self.state,self.desk)
        self.assertTrue(r['administrator']);self.assertEqual(r['profile_roles_checked'],len(ALLOWED))
        self.assertTrue(any(x['area']=='kanály' for x in r['findings']))
    async def test_missing_raw_roles_fails_closed(self):
        self.g.fetch_member.return_value=SimpleNamespace(roles=[])
        with self.assertRaises(ValueError):await audit(self.g,100,{}, {},self.state,self.desk)
    async def test_acl_typed_object(self):
        c=SimpleNamespace(overwrites={discord.Object(id=1,type=discord.Role):discord.PermissionOverwrite(view_channel=False),discord.Object(id=100,type=discord.Member):discord.PermissionOverwrite(view_channel=True)})
        self.assertEqual({(o.kind,o.id) for o in acl(c)},{('role',1),('member',100)})
    async def test_acl_rest_uncached_user_object(self):
        c=SimpleNamespace(overwrites={discord.Object(id=100,type=discord.User):discord.PermissionOverwrite(view_channel=True)})
        self.assertEqual([(o.kind,o.id) for o in acl(c)],[('member',100)])
        c.overwrites={discord.Object(id=100):discord.PermissionOverwrite(view_channel=True)}
        with self.assertRaises(ValueError):acl(c)
    async def test_acl_raw_rest_overwrites_preserve_uncached_target_kind(self):
        c=SimpleNamespace(
            _overwrites=[SimpleNamespace(type=0,id=1,allow=0,deny=bits(view_channel=True)),
                         SimpleNamespace(type=1,id=100,allow=bits(view_channel=True),deny=0)],
            overwrites={discord.Object(id=100):discord.PermissionOverwrite(view_channel=True)})
        self.assertEqual([(o.kind,o.id) for o in acl(c)],[('role',1),('member',100)])
        c._overwrites[1].type=2
        with self.assertRaises(ValueError):acl(c)
    async def test_only_owner_can_audit(self):
        i=self.interaction(10)
        await self.group.get_command('opravneni').callback(i)
        self.g.fetch_member.assert_not_awaited()
    def interaction(self,uid):
        u=SimpleNamespace(id=uid,bot=False,pending=False,is_timed_out=lambda:False)
        response=SimpleNamespace(send_message=AsyncMock(),defer=AsyncMock())
        response.is_done=lambda:bool(response.defer.await_count or response.send_message.await_count)
        return SimpleNamespace(guild=self.g,user=u,response=response,followup=SimpleNamespace(send=AsyncMock()))
    async def test_owner_gets_private_report(self):
        i=self.interaction(99)
        self.g.fetch_member.side_effect=[i.user,SimpleNamespace(_roles=[2])]
        await self.group.get_command('opravneni').callback(i)
        kw=i.followup.send.call_args.kwargs
        self.assertTrue(kw['ephemeral']);self.assertEqual(kw['file'].filename,'polygon-permission-audit.json')
        kw['file'].close()

    async def test_real_channel_projection_and_parent_drift(self):
        channel=MagicMock(spec=discord.TextChannel)
        channel.id=300;channel.category_id=999
        channel.overwrites={discord.Object(id=1,type=discord.Role):discord.PermissionOverwrite(send_messages=False)}
        self.g.fetch_channels.return_value=[channel]
        self.state.update(panel=300)
        r=await audit(self.g,100,{}, {'feedback':301},self.state,self.desk)
        rows=[x for x in r['findings'] if x['object']=='panel']
        self.assertTrue(any('send_messages' in x['issues'] for x in rows))
        self.assertTrue(any('nesprávná rodičovská kategorie' in x['issues'] for x in rows))
    async def test_live_projection_uses_recorded_scope_not_legacy_staff(self):
        from desk import Desk,desk_base_ids
        from core import ticket_topic
        from pathlib import Path
        import tempfile
        gid=1;uid=100000000000000100;cid=100000000000000200
        mapped={'Administrator':2,'Moderator':3,'Community Manager':4,'Directorate':5}
        self.g.fetch_roles.return_value.extend(SimpleNamespace(id=rid,position=1,permissions=discord.Permissions.none(),managed=False) for rid in (3,4,5))
        self.state['cases']=300
        ch=MagicMock(spec=discord.TextChannel);ch.id=cid;ch.category_id=300;ch.topic=ticket_topic(uid,'support')
        allow=discord.PermissionOverwrite(view_channel=True,read_message_history=True,send_messages=True)
        ch.overwrites={discord.Object(id=gid,type=discord.Role):discord.PermissionOverwrite(view_channel=False),
                       discord.Object(id=100,type=discord.Member):allow,discord.Object(id=uid,type=discord.Member):allow}
        ch.overwrites.update({discord.Object(id=x,type=discord.Role):allow for x in desk_base_ids('support',mapped,2)})
        self.g.fetch_channels.return_value=[ch]
        with tempfile.TemporaryDirectory() as tmp:
            d=Desk(Path(tmp)/'cases.sqlite3');d.register_new(cid,uid,'support',mapped)
            try:
                report=await audit(self.g,100,mapped,{},self.state,d)
                self.assertFalse(any(x['area']=='soukromí' and x['object']==str(cid) for x in report['findings']))
                with d.db:d.db.execute('UPDATE desk_cases SET staff_scope=1')
                report=await audit(self.g,100,mapped,{},self.state,d)
                self.assertTrue(any(x['area']=='soukromí' and x['object']==str(cid) for x in report['findings']))
            finally:d.db.close()
    async def test_ticket_requires_acl_management(self):
        from permission_audit import CASE
        self.assertIn('manage_roles',CASE)
        self.assertIn('manage_roles',missing(bits(view_channel=True,send_messages=True),CASE))

    def audit_fixture(self):
        from audit_stream import STREAMS
        self.state.update(audit_category=300,audit_reports=301,audit_hook_reports=302)
        cat=MagicMock(spec=discord.CategoryChannel);cat.id=300
        ch=MagicMock(spec=discord.TextChannel);ch.id=301;ch.category_id=300
        for c in (cat,ch):
            c.overwrites={
                discord.Object(id=1,type=discord.Role):discord.PermissionOverwrite(view_channel=False),
                discord.Object(id=100,type=discord.Member):discord.PermissionOverwrite(**AUDIT_WRITE),
                discord.Object(id=2,type=discord.Role):discord.PermissionOverwrite(**AUDIT_READ),
                discord.Object(id=3,type=discord.Role):discord.PermissionOverwrite(**AUDIT_READ)}
        self.g.fetch_roles.return_value.append(SimpleNamespace(id=3,position=1,permissions=discord.Permissions.none(),managed=False))
        self.g.fetch_channels.return_value=[cat,ch]
        ch.webhooks=AsyncMock(return_value=[SimpleNamespace(id=302,type=discord.WebhookType.incoming,guild_id=1,channel_id=301,user=SimpleNamespace(id=100),token='SECRET_TEST_TOKEN')])
        return cat,ch,{'Administrator':2,'Moderator':3}
    async def test_audit_webhook_ownership_verified_no_secret(self):
        cat,ch,mapped=self.audit_fixture()
        r=await audit(self.g,100,mapped,{},self.state,self.desk)
        self.assertEqual(r['audit_webhook_lists_checked'],1)
        self.assertFalse(any(x['area'].startswith('audit /') for x in r['findings']))
        self.assertNotIn('SECRET_TEST_TOKEN',str(r))
    async def test_audit_webhook_foreign_owner_detected(self):
        cat,ch,mapped=self.audit_fixture()
        ch.webhooks.return_value[0].user.id=101
        r=await audit(self.g,100,mapped,{},self.state,self.desk)
        self.assertTrue(any(x['area']=='audit / webhooky' for x in r['findings']))
    async def test_audit_public_acl_detected(self):
        cat,ch,mapped=self.audit_fixture()
        ch.overwrites[discord.Object(id=1,type=discord.Role)]=discord.PermissionOverwrite(view_channel=True)
        r=await audit(self.g,100,mapped,{},self.state,self.desk)
        self.assertTrue(any(x['area']=='audit / soukromí' and x['object']=='audit_reports' for x in r['findings']))
    async def test_audit_moved_channel_not_queried(self):
        cat,ch,mapped=self.audit_fixture();ch.category_id=999
        r=await audit(self.g,100,mapped,{},self.state,self.desk)
        ch.webhooks.assert_not_awaited()
        self.assertTrue(any(x['area']=='audit / kanály' for x in r['findings']))
    async def test_audit_extra_webhook_detected(self):
        cat,ch,mapped=self.audit_fixture()
        ch.webhooks.return_value.append(SimpleNamespace(id=999))
        r=await audit(self.g,100,mapped,{},self.state,self.desk)
        self.assertTrue(any(x['area']=='audit / webhooky' for x in r['findings']))
