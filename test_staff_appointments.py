import unittest
from types import SimpleNamespace as S
import discord
from staff_appointments import plan_role,POSITIONS
class AppointmentPolicyTests(unittest.TestCase):
    def setUp(self):
        def role(id,name,position,**kw):return S(id=id,name=name,position=position,managed=False,permissions=discord.Permissions(**kw))
        self.roles={1:role(1,'@everyone',0),2:role(2,'Community Manager',2,moderate_members=True),3:role(3,'bot',5,manage_roles=True)}
    def test_manager_allowed_no_other_role(self):
        self.assertEqual(plan_role({'Community Manager':2},'Community Manager',self.roles,{3},1,set()).id,2)
        self.assertNotIn('Community',POSITIONS)
        self.assertNotIn('Administrator',POSITIONS)
    def test_existing_styled_role_name_preserves_id_binding(self):
        self.roles[2].name='◆ Community Manager'
        self.assertEqual(plan_role({'Community Manager':2},'Community Manager',self.roles,{3},1,set()).id,2)
        self.roles[2].name='◆ Moderator'
        with self.assertRaises(ValueError):plan_role({'Community Manager':2},'Community Manager',self.roles,{3},1,set())
    def test_privilege_and_hierarchy(self):
        self.roles[2].permissions=discord.Permissions(administrator=True)
        with self.assertRaises(ValueError):plan_role({'Community Manager':2},'Community Manager',self.roles,{3},1,set())
        self.roles[2].permissions=discord.Permissions.none();self.roles[2].position=9
        with self.assertRaises(ValueError):plan_role({'Community Manager':2},'Community Manager',self.roles,{3},1,set())
    def test_unknown_role_and_duplicate_mapping(self):
        with self.assertRaises(ValueError):plan_role({'Community Manager':2,'Other':2},'Community Manager',self.roles,{3},1,set())
        with self.assertRaises(ValueError):plan_role({'Community Manager':2},'Community Manager',self.roles,{3},1,{99})

    def test_project_and_recognition_roles_have_no_global_permissions(self):
        for key in ('Founder','Directorate','Mentor','ACL · Internal','ACL · CYRIS','ACL · EXCON','ACL · Beta Testing'):
            self.assertIn(key,POSITIONS)
            self.roles[2].name=key
            self.roles[2].permissions=discord.Permissions.none()
            self.assertEqual(plan_role({key:2},key,self.roles,{3},1,set()).id,2)
            self.roles[2].permissions=discord.Permissions(ban_members=True)
            with self.assertRaises(ValueError):plan_role({key:2},key,self.roles,{3},1,set())
    def test_moderator_cannot_inherit_event_privilege(self):
        self.roles[2].name='Moderator'
        self.roles[2].permissions=discord.Permissions(manage_events=True)
        with self.assertRaises(ValueError):plan_role({'Moderator':2},'Moderator',self.roles,{3},1,set())
    def test_acl_report_shows_exact_allow_deny(self):
        from staff_appointments import acl_report
        report=acl_report([(42,1024,2048)])
        self.assertIn('42',report)
        self.assertTrue('view_channel' in report or 'read_messages' in report)
        self.assertIn('send_messages',report)
        self.assertIn('mask 2048',report)


class AppointmentLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_single_role_grant_and_revoke_readback(self):
        from unittest.mock import AsyncMock
        from staff_appointments import Appointments
        for remove in (False,True):
            service=Appointments(None,None,{})
            member=S(_roles=[2] if remove else [],add_roles=AsyncMock(),remove_roles=AsyncMock())
            guild=S(fetch_member=AsyncMock(return_value=S(id=9,_roles=[] if remove else [2])))
            role=S(id=2)
            service.snapshot=AsyncMock(return_value=(guild,member,role,('same',)))
            result=await service.apply(None,9,'ACL · CYRIS',('same',),remove=remove)
            self.assertIn('ověřena',result)
            operation=member.remove_roles if remove else member.add_roles
            operation.assert_awaited_once()
            other=member.add_roles if remove else member.remove_roles
            other.assert_not_awaited()
    async def test_changed_fingerprint_blocks_write(self):
        from unittest.mock import AsyncMock
        from staff_appointments import Appointments
        service=Appointments(None,None,{})
        member=S(_roles=[2],remove_roles=AsyncMock())
        service.snapshot=AsyncMock(return_value=(None,member,S(id=2),('changed',)))
        with self.assertRaises(ValueError):
            await service.apply(None,9,'ACL · CYRIS',('old',),remove=True)
        member.remove_roles.assert_not_awaited()
    async def test_unavailable_readback_is_not_success(self):
        import asyncio
        from unittest.mock import AsyncMock
        from staff_appointments import Appointments
        service=Appointments(None,None,{})
        member=S(_roles=[2],remove_roles=AsyncMock(side_effect=asyncio.TimeoutError()))
        guild=S(fetch_member=AsyncMock(side_effect=asyncio.TimeoutError()))
        service.snapshot=AsyncMock(return_value=(guild,member,S(id=2),('same',)))
        result=await service.apply(None,9,'ACL · CYRIS',('same',),remove=True)
        self.assertIn('není ověřen',result)
        member.remove_roles.assert_awaited_once()

    async def test_projected_access_keeps_other_role_grants(self):
        from staff_appointments import access_projection
        from permission_audit import Overwrite
        def role(id,**p):return S(position=id,permissions=discord.Permissions(**p),managed=False)
        roles={1:role(1),2:role(2),3:role(3)}
        view=discord.Permissions(view_channel=True).value
        channels=[(10,[Overwrite('role',1,0,view),Overwrite('role',2,view,0)]),
                  (11,[Overwrite('role',1,0,view),Overwrite('role',2,view,0),Overwrite('role',3,view,0)])]
        result=access_projection(1,9,99,roles,{2,3},2,channels,True)
        self.assertEqual(result[2],((10,True,False,0,0),))
    async def test_owner_and_member_specific_denial(self):
        from staff_appointments import access_projection
        from permission_audit import Overwrite
        roles={1:S(position=0,permissions=discord.Permissions.none(),managed=False),2:S(position=1,permissions=discord.Permissions.none(),managed=False)}
        view=discord.Permissions(view_channel=True).value
        channels=[(10,[Overwrite('role',1,0,view),Overwrite('role',2,view,0),Overwrite('member',9,0,view)])]
        self.assertEqual(access_projection(1,9,99,roles,set(),2,channels)[2],())
        self.assertEqual(access_projection(1,9,9,roles,set(),2,channels)[2],())

class DriftedRoleRevocationTests(unittest.TestCase):
    def test_only_revoke_privileged_drift(self):
        def role(id,name,**p):return S(id=id,name=name,position=id,managed=False,permissions=discord.Permissions(**p))
        roles={1:role(1,'@everyone'),2:role(2,'◆ Moderator',manage_roles=True),3:role(3,'bot',manage_roles=True)}
        with self.assertRaises(ValueError):plan_role({'Moderator':2},'Moderator',roles,{3},1,{2})
        self.assertEqual(plan_role({'Moderator':2},'Moderator',roles,{3},1,{2},remove=True).id,2)

class OwnerProfileTests(unittest.IsolatedAsyncioTestCase):
    def fixture(self):
        from staff_appointments import OWNER_PROFILE
        roles={1:S(id=1,name='@everyone',position=0,managed=False,permissions=discord.Permissions.none()),
               50:S(id=50,name='CYLAB',position=50,managed=True,permissions=discord.Permissions(manage_roles=True))}
        rm={key:idx for idx,key in enumerate(OWNER_PROFILE,2)}
        for key,rid in rm.items():
            roles[rid]=S(id=rid,name=key,position=rid,managed=False,permissions=discord.Permissions.none())
        return roles,rm
    async def test_owner_only_adds_missing_profile_without_replacing_roles(self):
        from unittest.mock import AsyncMock
        from staff_appointments import Appointments,OWNER_PROFILE
        roles,rm=self.fixture()
        owner=S(id=99,bot=False,pending=False,is_timed_out=lambda:False,_roles=[rm['Founder']])
        async def add(*new,**kw):
            self.assertTrue(kw['atomic'])
            owner._roles.extend(x.id for x in new)
        owner.add_roles=AsyncMock(side_effect=add)
        bot_member=S(id=55,bot=True,_roles=[50])
        g=S(id=1,owner_id=99,fetch_roles=AsyncMock(return_value=list(roles.values())),fetch_member=AsyncMock(side_effect=lambda uid:owner if uid==99 else bot_member))
        bot=S(user=S(id=55),fetch_guild=AsyncMock(return_value=g))
        svc=Appointments(bot,S(id=1),rm)
        with self.assertRaises(ValueError):
            await svc.owner_profile(S(guild=g,user=S(id=98,bot=False,pending=False,is_timed_out=lambda:False)))
        bot.fetch_guild.assert_not_awaited()
        result=await svc.owner_profile(S(guild=g,user=owner))
        self.assertEqual(result['Founder'],'Ponecháno')
        self.assertTrue(all(result[k]=='Přiděleno' for k in OWNER_PROFILE if k!='Founder'))
        self.assertEqual(set(owner._roles),set(rm.values()))
        owner.add_roles.assert_awaited_once()
        result=await svc.owner_profile(S(guild=g,user=owner))
        self.assertTrue(all(v=='Ponecháno' for v in result.values()))
        owner.add_roles.assert_awaited_once()
    async def test_above_bot_and_unsafe_community_are_reported(self):
        from staff_appointments import owner_role_plan
        roles,rm=self.fixture()
        roles[rm['Founder']].position=99
        roles[rm['Community']].permissions=discord.Permissions(manage_roles=True)
        pending,blocked=owner_role_plan(rm,roles,1,{50},set())
        self.assertEqual(set(blocked),{'Founder','Community'})
        self.assertEqual({r.id for r in pending},{rm[k] for k in ('Directorate','Administrator','Infrastructure')})
