import unittest
from scripts.prune_empty_channels import targets,FIRST_WAVE,referenced_ids
class EmptyChannelRetirementTests(unittest.TestCase):
    def fixture(self):
        channels=[{'key':k,'id':i,'history':{'complete':True,'sampled':0},'threads':{'complete':True,'active':0,'archived':0},'webhooks':0} for i,k in enumerate(FIRST_WAVE,1)]
        inv={'guild':1,'read_only':True,'channel_candidates':channels}
        baseline={'guild':1,'presentation_only':True,'stage':'stage1','channels':[{'key':x['key'],'id':x['id'],'kind':'archive_hidden','after_overwrites':[]} for x in channels]}
        return inv,baseline
    def test_only_exact_original_empty_scope(self):
        i,b=self.fixture()
        self.assertEqual(len(targets(i,b,1)),11)
        i['channel_candidates'].append({'key':'labaccess','id':99})
        self.assertEqual(len(targets(i,b,1)),11)
        i['channel_candidates'][0]['history']['sampled']=1
        with self.assertRaises(ValueError):targets(i,b,1)
    def test_id_substitution_blocks(self):
        i,b=self.fixture();i['channel_candidates'][0]['id']=99
        with self.assertRaises(ValueError):targets(i,b,1)
    def test_non_cache_guild_references(self):
        self.assertEqual(referenced_ids({'default_channel_ids':[1],'prompts':[]},{'rules_channel_id':'2'},[],[],[],{'welcome_channels':[{'channel_id':'3'}]},{'channel_id':'4'}),{1,2,3,4})
