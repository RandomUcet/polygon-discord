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
