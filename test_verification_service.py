"""Focused regression tests for CYLAB 3.0.1 VerificationService, manual verification, command gate & recovery inventory."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
import discord

from core import CHANNEL_KEYS, ROLE_KEYS
from moderation import Moderation
from recovery import backup, inventory
from verification_grant import VIEW as GRANT_VIEW_BIT, GrantPolicy
from verification_service import VerificationService, VerificationStore, verification_panel_embed


class VerificationServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mod = Moderation(Path(self.tmp.name) / 'moderation.sqlite3')
        self.store = VerificationStore(self.mod)
        self.gid = 100000000000000001
        self.owner_id = 900000000000000001
        self.roles = {
            'Administrator': 10,
            'Community Manager': 11,
            'Moderator': 12,
            'Community Staff': 13,
            'Community': 20,
        }
        self.channels = {'welcome': 100, 'rules': 101, 'general': 102}
        self.state = {'panel': 103}
        self.policy = GrantPolicy(
            guild_id=self.gid,
            owner_id=self.owner_id,
            role_id=20,
            entry_channels=frozenset((100,)),
            community_acl=((100, 0, GRANT_VIEW_BIT), (102, GRANT_VIEW_BIT, 0)),
        )

    def tearDown(self):
        self.mod.db.close()
        self.tmp.cleanup()

    def test_fail_closed_defaults_and_policy_requirement(self):
        svc = VerificationService(SimpleNamespace(user=SimpleNamespace(id=1)), self.gid, self.roles, self.channels, self.state, self.store)
        self.assertFalse(svc.is_enabled())
        self.assertFalse(svc.is_command_gate_active())
        with self.assertRaises(ValueError):
            self.store.set_mode(self.owner_id, enabled=True, enforce_commands=True)

        # Save valid GrantPolicy -> activation succeeds
        saved = self.store.save_policy(self.policy, self.owner_id)
        self.assertEqual(saved, self.policy)
        self.store.set_mode(self.owner_id, enabled=True, enforce_commands=True)
        self.assertTrue(svc.is_enabled())
        self.assertTrue(svc.is_command_gate_active())

    def test_coordinated_command_gate_permits_verified_staff_owner_and_blocks_unverified(self):
        self.store.save_policy(self.policy, self.owner_id)
        self.store.set_mode(self.owner_id, enabled=True, enforce_commands=True)
        svc = VerificationService(SimpleNamespace(user=SimpleNamespace(id=1)), self.gid, self.roles, self.channels, self.state, self.store)
        g = SimpleNamespace(id=self.gid, owner_id=self.owner_id)

        unverified = SimpleNamespace(id=501, bot=False, roles=[])
        verified = SimpleNamespace(id=502, bot=False, roles=[SimpleNamespace(id=20)])
        mod = SimpleNamespace(id=503, bot=False, roles=[SimpleNamespace(id=12)])
        owner = SimpleNamespace(id=self.owner_id, bot=False, roles=[])

        self.assertFalse(svc.member_verified(g, unverified))
        self.assertTrue(svc.member_verified(g, verified))
        self.assertTrue(svc.member_verified(g, mod))
        self.assertTrue(svc.member_verified(g, owner))

        # Disabling command gate immediately re-opens public commands without lockout
        self.store.set_mode(self.owner_id, enabled=True, enforce_commands=False)
        self.assertTrue(svc.member_verified(g, unverified))

    def test_panel_embed_persistent_view_and_accessible_manual_verify_audit(self):
        async def run():
            e = verification_panel_embed(101, 103)
            self.assertIn('CYLAB', e.footer.text)
            self.assertIn('<#101>', e.description)
            self.assertIn('<#103>', e.description)
            self.assertIn('Nejde o ověření osobní identity', e.description)

            self.store.save_policy(self.policy, self.owner_id)
            self.store.set_mode(self.owner_id, enabled=True, enforce_commands=False)
            svc = VerificationService(SimpleNamespace(user=SimpleNamespace(id=1)), self.gid, self.roles, self.channels, self.state, self.store)
            view = svc.panel_view()
            ids = {c.custom_id for c in view.children}
            self.assertEqual(ids, {'cylab:verification:start:v1', 'cylab:verification:accessible:v1'})

            # Status view is valid Components V2 under 40 children
            sv = svc.status_view()
            self.assertTrue(sv.has_components_v2())
            self.assertLessEqual(sv.total_children_count, 40)

            # Manual verification reuses grant_adapter and writes audit record
            calls = []
            async def fake_grant(inter,*,authorize=None):
                self.assertIsNotNone(authorize)
                fresh=SimpleNamespace(owner_id=self.owner_id,fetch_member=lambda uid: owner_member(uid))
                async def owner_member(uid):return SimpleNamespace(id=uid,bot=False,pending=False,is_timed_out=lambda:False)
                await authorize(fresh,{})
                calls.append((inter.channel_id, inter.user.id))
                return 'granted'
            svc.grant_adapter = fake_grant
            res = await svc.manual_verify(
                SimpleNamespace(id=self.gid, owner_id=self.owner_id),
                SimpleNamespace(id=self.owner_id),
                SimpleNamespace(id=777),
                'Čtečka obrazovky — potvrzena pravidla v ticketu',
            )
            self.assertEqual(res, 'granted')
            self.assertEqual(calls, [(100, 777)])
            self.assertEqual(self.store.audit_counts().get('granted'), 1)

        asyncio.run(run())

    def test_disable_revokes_active_grant_policy_and_manual_staff_is_fresh(self):
        async def run():
            from unittest.mock import AsyncMock
            self.store.save_policy(self.policy,self.owner_id)
            self.store.set_mode(self.owner_id,enabled=True)
            svc=VerificationService(SimpleNamespace(user=SimpleNamespace(id=1)),self.gid,self.roles,self.channels,self.state,self.store)
            self.assertEqual(svc.active_policy(),self.policy)
            async def fake_grant(inter,*,authorize):
                actor=SimpleNamespace(id=503,bot=False,pending=False,is_timed_out=lambda:False,_roles=[])
                fresh=SimpleNamespace(owner_id=self.owner_id,fetch_member=AsyncMock(return_value=actor))
                await authorize(fresh,{})
                self.fail('Revoked moderator was accepted')
            svc.grant_adapter=fake_grant
            with self.assertRaises(ValueError):
                await svc.manual_verify(SimpleNamespace(id=self.gid,owner_id=self.owner_id),SimpleNamespace(id=503),SimpleNamespace(id=777),'Potvrzena pravidla')
            self.store.set_mode(self.owner_id,enabled=False)
            self.assertIsNone(svc.active_policy())
            with self.assertRaises(ValueError):self.store.set_mode(self.owner_id,enabled=False,enforce_commands=True)
        asyncio.run(run())
    def test_verification_tables_classified_in_recovery_inventory(self):
        root = Path(self.tmp.name) / 'inv'
        data = root / 'data'
        inst = root / 'installer'
        (inst / 'state').mkdir(parents=True)
        data.mkdir()
        roles = {k: str(self.gid + i + 1) for i, k in enumerate(sorted(ROLE_KEYS))}
        chans = {k: str(self.gid + 100 + i) for i, k in enumerate(sorted(CHANNEL_KEYS))}
        (inst / 'state' / f'{self.gid}.json').write_text(json.dumps(roles))
        (inst / 'state' / f'{self.gid}-server.json').write_text(json.dumps({'channels': chans}))
        (data / 'state.json').write_text(json.dumps({'guild': self.gid, 'objects': {}}))
        m = Moderation(data / 'moderation.sqlite3')
        VerificationStore(m)
        m.db.close()
        snap = root / 'snap'
        backup(data, inst, self.gid, snap)
        rep = inventory(snap, self.gid)
        mod_inv = rep['databases']['moderation.sqlite3']
        self.assertEqual(mod_inv['unclassified_table_count'], 0)
        self.assertEqual(mod_inv['tables']['verification_policy']['status'], 'present')
        self.assertEqual(mod_inv['tables']['verification_audit']['status'], 'present')


if __name__ == '__main__':
    unittest.main()

class VerificationReadinessTests(unittest.IsolatedAsyncioTestCase):
    async def test_member_coverage_separates_humans_and_bots(self):
        from unittest.mock import AsyncMock
        from verification_service import member_coverage
        rows=[{'user':{'id':str(uid),'bot':bot},'roles':ids,'pending':pending} for uid,bot,ids,pending in [
            (1,False,[],False),(2,False,['20'],False),(3,False,['10'],False),(4,False,[],True),(5,False,[],False),(6,True,[],False)]]
        g=SimpleNamespace(id=100,owner_id=1,_state=SimpleNamespace(http=SimpleNamespace(get_members=AsyncMock(return_value=rows))))
        counts=await member_coverage(g,{10:None,20:None},{'Community':20,'Administrator':10})
        self.assertEqual(counts,{'verified':1,'staff_or_owner':2,'pending':1,'unverified':1,'bots':1})
        rows[-1]['roles']=['999']
        with self.assertRaises(ValueError):await member_coverage(g,{10:None,20:None},{'Community':20})
    async def test_missing_role_fails_closed(self):
        from verification_service import gate_findings
        self.assertTrue(gate_findings(100,{'Community':20},{},{},{100:None},{},None))

class VerificationPanelAccessTests(unittest.IsolatedAsyncioTestCase):
    async def test_accessible_help_rejects_wrong_channel(self):
        from unittest.mock import AsyncMock
        svc=VerificationService(SimpleNamespace(user=SimpleNamespace(id=1)),123,{'Community':20},{'welcome':100},{},SimpleNamespace())
        view=svc.panel_view()
        btn=next(c for c in view.children if c.custom_id=='cylab:verification:accessible:v1')
        response=SimpleNamespace(send_message=AsyncMock(),is_done=lambda:False)
        i=SimpleNamespace(guild=SimpleNamespace(id=123),channel_id=101,user=SimpleNamespace(id=2,bot=False,pending=False,is_timed_out=lambda:False),response=response)
        await btn.callback(i)
        self.assertIn('není dostupný',response.send_message.call_args.args[0])
        i.channel_id=100
        await btn.callback(i)
        self.assertIn('sou kromý'.replace(' ',''),response.send_message.call_args.args[0])

class VerificationReadinessPermissionTests(unittest.TestCase):
    def role(self,id,position,**bits):
        return SimpleNamespace(id=id,position=position,managed=False,permissions=discord.Permissions(**bits))
    def test_bot_hierarchy_and_permissions(self):
        from verification_service import bot_grant_findings
        roles={1:self.role(1,0),10:self.role(10,2),11:self.role(11,5,manage_roles=True)}
        member=SimpleNamespace(id=20,bot=True,_roles=[11])
        self.assertEqual(bot_grant_findings(1,{'Community':10},roles,member,20),[])
        roles[11].position=1
        self.assertTrue(bot_grant_findings(1,{'Community':10},roles,member,20))
        roles[11].position=5;roles[11].permissions=discord.Permissions.none()
        self.assertTrue(bot_grant_findings(1,{'Community':10},roles,member,20))
    def test_additional_allow_detected_even_when_base_scenarios_pass(self):
        from verification_service import gate_findings
        from verification_grant import VIEW
        roles={1:self.role(1,0),10:self.role(10,2),11:self.role(11,3)}
        def ow(id,allow,deny,kind='role'):
            return SimpleNamespace(id=id,allow=allow,deny=deny,is_role=lambda:kind=='role',is_member=lambda:kind=='member')
        ch=SimpleNamespace(id=20,_overwrites=[ow(1,0,VIEW),ow(10,VIEW,0),ow(11,VIEW,0)])
        findings=gate_findings(1,{'Community':10},{'general':20},{},roles,{20:ch},None)
        self.assertTrue(any(x.startswith('general: další role') for x in findings))
        self.assertFalse(any(x.startswith('general: nový člen') for x in findings))

class ObservedGrantPolicyTests(unittest.TestCase):
    def fixture(self):
        from topology_migration import KEEP
        from verification_grant import VIEW
        gid=1;community=10
        roles={gid:SimpleNamespace(id=gid,position=0,managed=False,permissions=discord.Permissions.none()),
               community:SimpleNamespace(id=community,position=1,managed=False,permissions=discord.Permissions.none())}
        rm={'Community':community}
        cm={key:100+i for i,key in enumerate(sorted(KEEP))}
        state={'panel':200}
        guild=SimpleNamespace(id=gid)
        def ow(id,a,d):
            return SimpleNamespace(id=id,allow=a,deny=d,is_role=lambda:True,is_member=lambda:False)
        channels={}
        for key,id in {**cm,**state}.items():
            if key=='welcome':rows=[ow(gid,VIEW,0),ow(community,0,VIEW)]
            elif key in ('rules','panel'):rows=[ow(gid,VIEW,0)]
            elif key=='labaccess':rows=[ow(gid,0,VIEW)]
            else:rows=[ow(gid,0,VIEW),ow(community,VIEW,0)]
            channels[id]=SimpleNamespace(id=id,guild=guild,_overwrites=rows)
        return rm,cm,state,roles,channels,ow
    def test_retained_services_included(self):
        from verification_service import observed_grant_policy
        rm,cm,state,roles,channels,ow=self.fixture()
        acl=observed_grant_policy(1,99,rm,cm,state,roles,channels).checked_acl()
        for key in ('suggestions','journal','opportunities'):
            self.assertEqual(acl[cm[key]],(GRANT_VIEW_BIT,0))
        self.assertNotIn(cm['labaccess'],acl)
    def test_missing_and_unapproved_acl_rejected(self):
        from verification_service import observed_grant_policy
        rm,cm,state,roles,channels,ow=self.fixture()
        ch=channels[cm['journal']];saved=ch._overwrites
        ch._overwrites=saved[:1]
        with self.assertRaises(ValueError):observed_grant_policy(1,99,rm,cm,state,roles,channels)
        ch._overwrites=saved
        channels[999]=SimpleNamespace(id=999,guild=ch.guild,_overwrites=[ow(10,GRANT_VIEW_BIT,0)])
        with self.assertRaises(ValueError):observed_grant_policy(1,99,rm,cm,state,roles,channels)
    def test_direct_public_allow_rejected(self):
        from verification_service import observed_grant_policy
        rm,cm,state,roles,channels,ow=self.fixture()
        channels[cm['general']]._overwrites[0]=ow(1,GRANT_VIEW_BIT,0)
        with self.assertRaises(ValueError):observed_grant_policy(1,99,rm,cm,state,roles,channels)

class CustomChannelApprovalTests(unittest.IsolatedAsyncioTestCase):
    async def test_owner_approval_is_nonmutating_and_survives_removal(self):
        from unittest.mock import AsyncMock,MagicMock
        from verification_grant import check_channel_acl,VIEW
        with tempfile.TemporaryDirectory() as tmp:
            store=VerificationStore(Path(tmp)/'moderation.sqlite3')
            try:
                g=SimpleNamespace(id=1,owner_id=99)
                owner=SimpleNamespace(id=99,bot=False,pending=False,is_timed_out=lambda:False)
                outsider=SimpleNamespace(id=98,bot=False,pending=False,is_timed_out=lambda:False)
                def ch(id,category,send=False):
                    c=MagicMock(spec=discord.TextChannel)
                    c.id=id;c.guild=g;c.category_id=category;c.mention=f'<#{id}>'
                    c._overwrites=[SimpleNamespace(id=1,allow=0,deny=VIEW,is_role=lambda:True),
                        SimpleNamespace(id=10,allow=VIEW|discord.Permissions(send_messages=send).value,deny=0,is_role=lambda:True)]
                    return c
                entry=ch(2,70)
                entry._overwrites=[SimpleNamespace(id=10,allow=0,deny=VIEW,is_role=lambda:True)]
                general=ch(3,71);extra=ch(4,71,True);private=ch(5,72,True)
                channels=[entry,general,extra]
                p=GrantPolicy(1,99,10,frozenset({2}),((2,0,VIEW),(3,VIEW,0)))
                store.save_policy(p,99);store.set_mode(99,enabled=True,enforce_commands=True)
                g.fetch_member=AsyncMock(return_value=owner)
                g.fetch_roles=AsyncMock(return_value=[SimpleNamespace(id=1,managed=False,permissions=discord.Permissions.none()),SimpleNamespace(id=10,managed=False,permissions=discord.Permissions.none())])
                g.fetch_channels=AsyncMock(return_value=channels)
                bot=SimpleNamespace(user=SimpleNamespace(id=30),fetch_guild=AsyncMock(return_value=g),tree=SimpleNamespace(add_command=lambda *a,**kw:None))
                svc=VerificationService(bot,1,{'Community':10},{'welcome':2,'general':3},SimpleNamespace(data={'objects':{}}),store)
                respond=AsyncMock()
                cmd=svc.register(discord.Object(id=1),respond,lambda i:i.guild.id==1).get_command('kanal')
                def interaction(user):
                    return SimpleNamespace(guild=g,user=user,response=SimpleNamespace(defer=AsyncMock()),followup=SimpleNamespace(send=AsyncMock()))
                await cmd.callback(interaction(outsider),extra,True)
                self.assertEqual(store.load_policy(),p)
                bot.fetch_guild.assert_not_awaited()
                preview=interaction(owner);await cmd.callback(preview,extra,False)
                self.assertEqual(store.load_policy(),p)
                self.assertIn('lze schválit',preview.followup.send.call_args.args[0])
                apply=interaction(owner);await cmd.callback(apply,extra,True)
                policy=store.load_policy()
                self.assertEqual(policy.optional_channels,frozenset({4}))
                self.assertTrue(store.state()['enforce_commands'])
                self.assertIn('Kanál schválen',apply.followup.send.call_args.args[0])
                extra.edit.assert_not_called()
                check_channel_acl([entry,general],policy)
                channels[:]=[entry,general,private]
                denied=interaction(owner);await cmd.callback(denied,private,True)
                self.assertIn('nelze schválit',denied.followup.send.call_args.args[0])
                self.assertEqual(store.load_policy(),policy)
            finally:store.close()
