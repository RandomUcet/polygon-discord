import json,unittest
from pathlib import Path
from types import SimpleNamespace as S
from unittest.mock import MagicMock
import discord
from role_permissions import GLOBAL_POLICY,role_plan,private_plan,ADMIN_BITS,VIEW

class RolePermissionTests(unittest.TestCase):
    def test_catalog_matches_runtime(self):
        from installer.permissions import mask
        catalog=json.loads((Path(__file__).parent/'installer'/'roles.json').read_text())
        self.assertEqual(GLOBAL_POLICY,{r['name']:mask(r['permissions']) for r in catalog['roles']})
        self.assertFalse(discord.Permissions(ADMIN_BITS).administrator)
    def test_roles_restore_only_mapped_known_roles(self):
        def role(id,name,**p):return S(id=id,name=name,position=id,managed=False,permissions=discord.Permissions(**p))
        roles={1:role(1,'@everyone'),2:role(2,'◆ Moderator'),3:role(3,'⌁ Linux',manage_roles=True),4:role(4,'unmapped',manage_roles=True),99:role(99,'bot',administrator=True)}
        changes,blocked=role_plan(1,{'Moderator':2,'Linux':3},roles,{99})
        self.assertEqual({k:v for k,r,old,v in changes},{'Moderator':GLOBAL_POLICY['Moderator'],'Linux':0})
        self.assertTrue(roles[4].permissions.manage_roles)
    def test_private_access_never_touches_audit_or_other_channels(self):
        def role(id):return S(id=id)
        roles={i:role(i) for i in range(1,10)}
        rm={'Administrator':2,'ACL · CYRIS':3,'Community':4,'Linux':5}
        for k,rid in rm.items():roles[rid].name=k;roles[rid].managed=False
        def channel(id):
            c=MagicMock(spec=discord.TextChannel);c.id=id;c.guild=S(id=1);c._overwrites=[]
            return c
        live={20:channel(20),21:channel(21),22:channel(22)}
        changes,_=private_plan(1,rm,{'cyris':20,'audit':21},live,roles,{'audit_category':21},9)
        self.assertEqual(len(changes),1)
        key,c,old,rows=changes[0]
        self.assertEqual(c.id,20)
        self.assertEqual({x['id'] for x in rows if x['allow']&VIEW},{2,3,9})
        self.assertTrue(next(x for x in rows if x['id']==1)['deny']&VIEW)
        with self.assertRaises(ValueError):private_plan(1,rm,{'cyris':21},live,roles,{'audit_category':21},9)

    def test_private_legacy_allow_removed_but_member_deny_preserved(self):
        roles={i:S(id=i) for i in range(1,10)}
        rm={'Administrator':2,'ACL · CYRIS':3}
        for k,rid in rm.items():roles[rid].name=k;roles[rid].managed=False
        c=MagicMock(spec=discord.TextChannel);c.id=20;c.guild=S(id=1)
        def ow(id,role,allow,deny):return S(id=id,allow=allow,deny=deny,is_role=lambda:role,is_member=lambda:not role)
        c._overwrites=[ow(6,True,VIEW,0),ow(7,False,VIEW,0),ow(8,False,0,VIEW)]
        changes,notes=private_plan(1,rm,{'cyris':20},{20:c},roles,{},9)
        rows=changes[0][3]
        self.assertEqual({x['id'] for x in rows},{1,2,3,8,9})
        self.assertEqual(next(x for x in rows if x['id']==8)['deny'],VIEW)
        self.assertEqual(len(notes),2)

    def test_default_baseline_matches_installer_and_protects_unmapped_channels(self):
        from role_permissions import EVERYONE_BITS,default_role_plan
        from installer.permissions import mask
        catalog=json.loads((Path(__file__).parent/'installer'/'roles.json').read_text())
        self.assertEqual(EVERYONE_BITS,mask(catalog['everyone_permissions']))
        roles={1:S(id=1,name='@everyone',position=0,managed=False,permissions=discord.Permissions.none()),99:S(id=99,name='bot',position=99,managed=True,permissions=discord.Permissions(administrator=True))}
        hidden=S(id=20,name='protected',_overwrites=[])
        plan,note=default_role_plan(1,roles,{99},{20:hidden},set())
        self.assertIsNone(plan);self.assertIn('zpřístupnila',note)
        hidden._overwrites=[S(id=1,allow=0,deny=VIEW,is_role=lambda:True,is_member=lambda:False)]
        plan,note=default_role_plan(1,roles,{99},{20:hidden},set())
        self.assertIsNone(note);self.assertEqual(plan[3],EVERYONE_BITS)
    def test_matrix_has_every_role_channel_pair_and_protected_scope(self):
        import csv
        from role_permissions import matrix_report
        roles={1:S(id=1,name='@everyone',position=0,managed=False,permissions=discord.Permissions.none()),2:S(id=2,name='Community',position=1,managed=False,permissions=discord.Permissions.none()),3:S(id=3,name='=unsafe spreadsheet title',position=2,managed=False,permissions=discord.Permissions.none())}
        live={20:S(id=20,name='general',_overwrites=[]),21:S(id=21,name='audit',_overwrites=[])}
        report=matrix_report(1,{'Community':2},{'general':20},live,roles,{},55,gate_enabled=True,lab_enabled=False)
        try:rows=list(csv.DictReader(report.fp.read().decode('utf-8-sig').splitlines()))
        finally:report.close()
        self.assertEqual(len(rows),6)
        self.assertTrue(all(r['scope']=='protected-or-unmanaged/read-only' for r in rows if r['channel']=='audit'))
        self.assertTrue(all(r['role'].startswith("'=") for r in rows if r['role_id']=='3'))
        verified=next(r for r in rows if r['role_id']=='2' and r['channel']=='general')
        self.assertIn('send',verified['target_role_only'])
    def test_known_legacy_roles_have_no_global_grants(self):
        from role_permissions import global_target
        target=global_target({'Core Team':5,'Lab Builder':6,'Unrelated Integration':7})
        self.assertEqual(target['Core Team'],0);self.assertEqual(target['Lab Builder'],0)
        self.assertNotIn('Unrelated Integration',target)

    def test_all_39_roles_and_community_combinations_across_private_channels(self):
        from role_permissions import PRIVATE_ACCESS,EVERYONE_BITS
        from topology_migration import effective_bits
        rm={k:n+10 for n,k in enumerate(sorted(GLOBAL_POLICY))}
        roles={1:S(id=1,name='@everyone',managed=False,permissions=discord.Permissions(EVERYONE_BITS))}
        roles.update({rid:S(id=rid,name=k,managed=False,permissions=discord.Permissions(GLOBAL_POLICY[k])) for k,rid in rm.items()})
        cm={k:n+100 for n,k in enumerate(PRIVATE_ACCESS)}
        live={}
        for key,cid in cm.items():
            c=MagicMock(spec=discord.VoiceChannel if key=='staffvoice' else discord.TextChannel)
            c.id=cid;c.guild=S(id=1);c._overwrites=[];live[cid]=c
        changes,notes=private_plan(1,rm,cm,live,roles,{},999)
        self.assertEqual(len(changes),len(PRIVATE_ACCESS))
        self.assertEqual(len(rm),39)
        for key,ch,before,after in changes:
            self.assertFalse(discord.Permissions(effective_bits(1,set(),roles,after)).view_channel)
            for role,rid in rm.items():
                for verified in (False,True):
                    ids={rid}|({rm['Community']} if verified else set())
                    p=discord.Permissions(effective_bits(1,ids,roles,after))
                    self.assertEqual(p.view_channel,role in PRIVATE_ACCESS[key],(key,role,verified))
                    if p.view_channel:
                        self.assertTrue(p.send_messages,(key,role,verified))
                        if key=='staffvoice':self.assertTrue(p.connect and p.speak)

    def test_owner_safe_community_flags_survive_reconciliation(self):
        roles={1:S(id=1,name='@everyone',position=0,managed=False,permissions=discord.Permissions.none()),2:S(id=2,name='Community',position=2,managed=False,permissions=discord.Permissions(create_instant_invite=True,change_nickname=True)),99:S(id=99,name='bot',position=99,managed=True,permissions=discord.Permissions(administrator=True))}
        changes,_=role_plan(1,{'Community':2},roles,{99})
        self.assertFalse(any(k=='Community' for k,*_ in changes))
