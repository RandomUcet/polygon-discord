import json,unittest
from pathlib import Path
from community_roles import GROUPS,ALLOWED,RoleFacts,mapped_roles,validate_change

class RolePolicyTests(unittest.TestCase):
    def setUp(self):
        self.map={'Linux':101,'Moderator':102,'ACL · Internal':103,'Community':104}
        self.role=RoleFacts(101,2,0)
        self.top=RoleFacts(200,9,0)
    def validate(self,key='Linux',target=None,top=None,manage=True,ows=()):
        validate_change(key,self.map,target or self.role,top or self.top,manage,ows)
    def test_exact_installer_self_assignable_subset(self):
        rows=json.loads((Path(__file__).parent/'installer'/'roles.json').read_text())['roles']
        expected={r['name'] for r in rows if r['assignment']=='self' and r['group']!='SYSTEM'}
        self.assertEqual(ALLOWED,expected)
        self.assertEqual(len(ALLOWED),sum(len(x[1]) for x in GROUPS.values()))
        self.assertTrue(all(0<len(x[1])<=25 for x in GROUPS.values()))
    def test_permitted(self):self.validate()
    def test_non_cosmetic(self):
        for k,r in [('Moderator',102),('ACL · Internal',103),('Community',104)]:
            with self.subTest(k=k),self.assertRaises(ValueError):self.validate(k,RoleFacts(r,2,0))
    def test_spoofed_id(self):
        with self.assertRaises(ValueError):self.validate(target=RoleFacts(102,2,0))
    def test_any_global_permission(self):
        for bits in (8,1024,1<<40):
            with self.subTest(bits=bits),self.assertRaises(ValueError):self.validate(target=RoleFacts(101,2,bits))
    def test_managed_default(self):
        for role in (RoleFacts(101,2,0,True),RoleFacts(101,2,0,False,True)):
            with self.assertRaises(ValueError):self.validate(target=role)
    def test_channel_allow_and_deny(self):
        for ow in ((1024,0),(0,1024),(8,8)):
            with self.subTest(ow=ow),self.assertRaises(ValueError):self.validate(ows=[ow])
        self.validate(ows=[(0,0)])
    def test_hierarchy_and_permission(self):
        with self.assertRaises(ValueError):self.validate(manage=False)
        with self.assertRaises(ValueError):self.validate(top=RoleFacts(200,2,0))
        with self.assertRaises(ValueError):self.validate(target=RoleFacts(101,0,0))
        self.validate(top=RoleFacts(100,2,0))
    def test_collisions_fail(self):
        with self.assertRaises(ValueError):mapped_roles({'Linux':1,'Moderator':1})
        with self.assertRaises(ValueError):mapped_roles({'Linux':'1'})
    def test_missing_keys_are_unavailable(self):
        self.assertEqual(mapped_roles(self.map),{'Linux':101})
