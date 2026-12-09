import unittest
from types import SimpleNamespace as S
from unittest.mock import patch
import discord
from scripts.review_live_topology import summarize

class LiveTopologyTests(unittest.TestCase):
    def test_includes_unmapped_roles_and_categories_without_member_ids(self):
        def role(id,name,pos):
            return S(id=id,name=name,position=pos,managed=False,hoist=False,colour=discord.Colour.default(),permissions=discord.Permissions.none())
        roles=[role(1,'@everyone',0),role(2,'Community',2),role(3,'Legacy',3)]
        channels=[S(id=4,name='Archive',position=1,type='category',category_id=None)]
        with patch('scripts.review_live_topology._norm_overwrites',return_value=[{'id':3,'type':'role','allow':1024,'deny':0}]):
            result=summarize(roles,channels,{'Community':2},{},{3:2},True)
        self.assertEqual(result['roles'][0]['name'],'Legacy')
        self.assertEqual(result['roles'][0]['holders'],2)
        self.assertEqual(result['roles'][0]['acl'][0]['channel'],4)
        self.assertEqual(result['unmapped_roles'],2)
        self.assertEqual(result['unmapped_channels'],1)
        with patch('scripts.review_live_topology._norm_overwrites',return_value=[]):
            result=summarize(roles,channels,{}, {},{},False)
        self.assertTrue(all(r['holders'] is None for r in result['roles']))
