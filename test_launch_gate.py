import unittest
from types import SimpleNamespace as S
import discord
from launch_gate import public_plan,TEXT_MEMBER
from topology_migration import KEEP
from verification_grant import VIEW

class PublicLaunchTests(unittest.TestCase):
    def fixture(self):
        roles={1:S(permissions=discord.Permissions(view_channel=True)),10:S(permissions=discord.Permissions.none(),managed=False,position=1),11:S(permissions=discord.Permissions.none())}
        cm={k:100+i for i,k in enumerate(sorted(KEEP))}
        sm={'panel':200}
        channels={v:S(id=v,guild=S(id=1),name=k,_overwrites=[]) for k,v in {**cm,**sm}.items()}
        return roles,cm,sm,channels
    def test_public_gate_only_changes_mapped_channels(self):
        roles,cm,sm,channels=self.fixture()
        private=S(id=999,guild=S(id=1),name='audit',_overwrites=[S(id=1,allow=0,deny=VIEW,is_role=lambda:True,is_member=lambda:False)])
        channels[999]=private
        policy,changes,expected=public_plan(1,99,{'Community':10,'Moderator':11},cm,sm,roles,channels,55)
        self.assertNotIn(999,{x[0] for x in changes})
        self.assertEqual(expected[cm['welcome']],(True,False))
        self.assertEqual(expected[sm['panel']],(True,True))
        self.assertEqual(expected[cm['general']],(False,True))
        self.assertEqual(expected[cm['labaccess']],(False,False))
        self.assertEqual(policy.checked_acl()[cm['general']],(TEXT_MEMBER,0))
    def test_refuses_unmapped_public_channel_without_touching_it(self):
        roles,cm,sm,channels=self.fixture()
        channels[999]=S(id=999,guild=S(id=1),name='unknown',_overwrites=[])
        with self.assertRaisesRegex(ValueError,'mimo známou mapu'):public_plan(1,99,{'Community':10},cm,sm,roles,channels,55)

class LaunchFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_action_publishes_panel_edits_public_acl_and_enables(self):
        import sqlite3
        from unittest.mock import AsyncMock,patch
        from launch_gate import launch
        from verification_service import VerificationStore
        roles,cm,sm,channels=PublicLaunchTests().fixture()
        roles[1].id=1;roles[1].position=0
        roles[10].id=10
        roles[11].id=11;roles[11].position=5
        roles[11].permissions=discord.Permissions(manage_roles=True)
        owner=S(id=99,bot=False,pending=False,is_timed_out=lambda:False)
        bot_member=S(id=55,bot=True,_roles=[11])
        g=S(id=1,owner_id=99,fetch_roles=AsyncMock(return_value=list(roles.values())),
            fetch_channels=AsyncMock(side_effect=lambda:list(channels.values())),
            fetch_channel=AsyncMock(side_effect=lambda id:channels[id]),
            fetch_member=AsyncMock(side_effect=lambda id:owner if id==99 else bot_member))
        def ow(row):
            return S(id=row['id'],allow=row['allow'],deny=row['deny'],is_role=lambda:row['type']=='role',is_member=lambda:row['type']=='member')
        for ch in channels.values():
            ch.guild=g
            async def edit(ch=ch,**kwargs):ch._overwrites=[ow(row) for row in kwargs['overwrites']]
            ch.edit=AsyncMock(side_effect=edit)
        db=sqlite3.connect(':memory:');db.row_factory=sqlite3.Row
        try:
            store=VerificationStore(S(db=db))
            svc=S(bot=S(user=S(id=55),fetch_guild=AsyncMock(return_value=g)),guild_id=1,
                  roles={'Community':10,'Moderator':11},channels=cm,state=S(data={'objects':sm}),
                  voice=None,lab_enabled=lambda:False,store=store)
            ob={'enabled':False,'mode':0,'default_channel_ids':[],'prompts':[]}
            with patch('launch_gate.ensure_panel',new_callable=AsyncMock) as panel,patch('launch_gate._fetch_onboarding_safe',new_callable=AsyncMock,return_value=ob),patch('launch_gate._build_discord_overwrites',side_effect=lambda g,rows,roles,gid:rows):
                result=await launch(svc,S(user=owner))
                panel.assert_awaited_once()
                self.assertEqual(result['welcome'],cm['welcome'])
                self.assertEqual(store.state()['enabled'],1)
                self.assertEqual(store.state()['enforce_commands'],1)
                self.assertEqual(store.load_policy().checked_acl()[cm['general']],(TEXT_MEMBER,0))
                from verification_grant import check_channel_acl
                check_channel_acl(channels.values(),store.load_policy())
                result2=await launch(svc,S(user=owner))
                self.assertEqual(result2['changed'],0)
        finally:db.close()

class EntryAccessTests(unittest.TestCase):
    def test_welcome_rules_and_desk_are_read_only_with_application_commands(self):
        from launch_gate import READ,ENTRY_WRITE
        from topology_migration import effective_bits
        roles,cm,sm,channels=PublicLaunchTests().fixture()
        roles[1].permissions=discord.Permissions.all();roles[1].permissions.administrator=False
        policy,changes,expected=public_plan(1,99,{'Community':10,'Moderator':11},cm,sm,roles,channels,55)
        rows={id:after for id,before,after in changes}
        for id in (cm['welcome'],cm['rules'],sm['panel']):
            p=effective_bits(1,set(),roles,rows[id])
            self.assertEqual(p&READ,READ)
            self.assertFalse(p&ENTRY_WRITE)

class PublishGateTests(unittest.TestCase):
    def test_bot_retains_publish_access_without_opening_gate(self):
        from launch_gate import PUBLISH_BOT
        from topology_migration import effective_bits
        from core import PUBLISH
        roles,cm,sm,channels=PublicLaunchTests().fixture()
        _,changes,_=public_plan(1,99,{'Community':10,'Moderator':11},cm,sm,roles,channels,55)
        rows={cid:after for cid,before,after in changes}
        for key in set(PUBLISH)-{'labaccess'}:
            cid=cm[key];after=rows[cid]
            self.assertEqual(effective_bits(1,set(),roles,after,member_id=55)&PUBLISH_BOT,PUBLISH_BOT)
            self.assertFalse(effective_bits(1,set(),roles,after)&VIEW)
            self.assertTrue(effective_bits(1,{10},roles,after)&VIEW)
            self.assertFalse(effective_bits(1,set(),roles,after,member_id=56)&VIEW)
        self.assertFalse(any(x['type']=='member' and x['id']==55 for x in rows[cm['labaccess']]))

class CommunityRightsTests(unittest.TestCase):
    def test_explicit_member_rights_and_publisher_cannot_bypass(self):
        from topology_migration import effective_bits
        from launch_gate import PUBLISH_WRITE
        roles,cm,sm,channels=PublicLaunchTests().fixture()
        roles[1].permissions=discord.Permissions.none()
        roles[12]=S(permissions=discord.Permissions.none())
        policy,changes,_=public_plan(1,99,{'Community':10,'Moderator':11,'ACL · Editorial':12},cm,sm,roles,channels,55)
        rows={cid:after for cid,before,after in changes}
        p=lambda key,ids:discord.Permissions(effective_bits(1,ids,roles,rows[cm[key]]))
        self.assertTrue(p('general',{10}).send_messages)
        self.assertTrue(p('help',{10}).create_public_threads)
        self.assertTrue(p('lobby',{10}).connect)
        self.assertTrue(p('news',{10}).view_channel)
        self.assertFalse(p('news',{10}).send_messages)
        self.assertTrue(p('news',{10,12}).send_messages)
        self.assertFalse(p('news',{12}).view_channel)
        self.assertFalse(p('general',set()).view_channel)

    def test_profile_role_has_no_channel_overwrite(self):
        roles,cm,sm,channels=PublicLaunchTests().fixture()
        roles[12]=S(permissions=discord.Permissions.none())
        channels[cm['general']]._overwrites=[S(id=12,allow=discord.Permissions(send_messages=True).value,deny=0,is_role=lambda:True,is_member=lambda:False)]
        _,changes,_=public_plan(1,99,{'Community':10,'Moderator':11,'Linux':12},cm,sm,roles,channels,55)
        rows={cid:after for cid,before,after in changes}
        self.assertFalse(any(x['id']==12 for x in rows[cm['general']]))

class ExactPublicPolicyTests(unittest.TestCase):
    def test_exact_static_rows_remove_legacy_grants_preserve_member_denials(self):
        from launch_gate import static_public_rows,PUBLIC_USAGE
        rm={'Community':10,'Moderator':11,'ACL · Editorial':12,'Linux':13}
        before=[dict(type='role',id=13,allow=VIEW,deny=0),dict(type='role',id=14,allow=VIEW,deny=0),dict(type='member',id=77,allow=VIEW,deny=0),dict(type='member',id=78,allow=0,deny=VIEW)]
        rows=static_public_rows(1,rm,'news',55,before)
        self.assertEqual({x['id'] for x in rows},{1,10,11,12,55,78})
        self.assertFalse(next(x for x in rows if x['id']==12)['allow']&VIEW)
        self.assertEqual(next(x for x in rows if x['id']==1)['deny'],PUBLIC_USAGE)
        self.assertEqual(next(x for x in rows if x['id']==78)['deny'],VIEW)
        self.assertEqual(rows,static_public_rows(1,rm,'news',55,rows))

    def test_all_39_roles_against_all_static_public_channels(self):
        from role_permissions import GLOBAL_POLICY,EVERYONE_BITS
        from launch_gate import static_public_rows,READ_ONLY,PUBLIC_USAGE
        from core import MODERATION_STAFF,PUBLISH
        from topology_migration import effective_bits
        rm={k:10+n for n,k in enumerate(sorted(GLOBAL_POLICY))}
        roles={1:S(permissions=discord.Permissions(EVERYONE_BITS))}
        roles.update({rid:S(permissions=discord.Permissions(GLOBAL_POLICY[k])) for k,rid in rm.items()})
        staff={*MODERATION_STAFF,'Founder','Directorate'}
        for key in sorted(KEEP|{'panel'}):
            rows=static_public_rows(1,rm,key,99,[])
            for k,rid in rm.items():
                for verified in (False,True):
                    ids={rid}|({rm['Community']} if verified else set())
                    p=discord.Permissions(effective_bits(1,ids,roles,rows))
                    member=verified or k=='Community';expected=(key in ('rules','panel') or (key=='welcome' and (not member or k in staff)) or (key not in ('welcome','rules','panel','labaccess') and (member or k in staff)) or (key=='labaccess' and k=='Administrator'))
                    self.assertEqual(p.view_channel,expected,(key,k,verified))
                    if p.view_channel and key in READ_ONLY|{'rules','panel','welcome'}:
                        writer=key in PUBLISH and k in PUBLISH[key][2] and key!='labaccess'
                        self.assertEqual(p.send_messages,writer,(key,k,verified))
                    if p.view_channel and key=='general':self.assertTrue(p.send_messages,(key,k,verified))

    def test_directorate_may_write_official_news_only(self):
        from launch_gate import static_public_rows
        from role_permissions import GLOBAL_POLICY,EVERYONE_BITS
        from topology_migration import effective_bits
        rm={'Community':10,'Directorate':11,'Founder':12}
        roles={1:S(permissions=discord.Permissions(EVERYONE_BITS)),**{rid:S(permissions=discord.Permissions(GLOBAL_POLICY[k])) for k,rid in rm.items()}}
        for k in ('news','brief','security','events','journal','labaccess'):
            rows=static_public_rows(1,rm,k,55,[])
            p=discord.Permissions(effective_bits(1,{11},roles,rows))
            self.assertEqual(p.view_channel and p.send_messages,k=='news',k)
            self.assertFalse(discord.Permissions(effective_bits(1,{12},roles,rows)).send_messages,k)

class CommunityInvitePolicyTests(unittest.TestCase):
    def test_invites_enabled_only_in_writable_public_channels(self):
        from launch_gate import static_public_rows
        from topology_migration import effective_bits
        invite=discord.Permissions(create_instant_invite=True).value
        roles={1:S(permissions=discord.Permissions.none()),10:S(permissions=discord.Permissions(invite))}
        for k in ('general','news','welcome','rules','panel','labaccess'):
            rows=static_public_rows(1,{'Community':10},k,55,[])
            bits=effective_bits(1,{10},roles,rows)
            self.assertEqual(bool(bits&invite),k=='general',k)
            self.assertFalse(effective_bits(1,set(),roles,rows)&invite,k)
            # Revoking the global permission must remove it immediately, without ACL rewrite.
            revoked={**roles,10:S(permissions=discord.Permissions.none())}
            self.assertFalse(effective_bits(1,{10},revoked,rows)&invite,k)
