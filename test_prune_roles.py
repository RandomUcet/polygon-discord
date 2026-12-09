import unittest
from core import GUILD
from scripts.prune_roles import targets,OBSOLETE,SEPARATORS
class RoleRetirementTests(unittest.TestCase):
    def row(self,key,i,holders=0):
        return {'key':key,'id':i,'name':key,'holders':holders,'acl_channels':[],
                'findings':['source_reference']+(['assigned_to_members'] if holders else [])}
    def report(self,rows):
        return {'guild':GUILD,'read_only':True,'member_inventory_complete':True,'role_candidates':rows}
    def test_exact_allowlist_and_retention(self):
        self.assertEqual(len(OBSOLETE),39)
        self.assertEqual(len(SEPARATORS),8)
        rows=[self.row('Lab Builder',1,1),self.row('Alumni',2),self.row('── TEAMS ──',3,2),self.row('Partner',4)]
        self.assertEqual([x['key'] for x in targets(self.report(rows),{'Partner':4},False)],['Alumni'])
        self.assertEqual([x['key'] for x in targets(self.report(rows),{'Partner':4},True)],['Alumni','── TEAMS ──'])
    def test_acl_and_alias_fail_closed(self):
        row=self.row('Alumni',2);row['acl_channels']=[9]
        with self.assertRaises(ValueError):targets(self.report([row]),{},False)
        with self.assertRaises(ValueError):targets(self.report([self.row('Alumni',2)]),{'other':2},False)
    def test_no_assigned_non_decorative_removal(self):
        self.assertEqual(targets(self.report([self.row('Alumni',2,1)]),{},True),[])

class OnboardingReadRetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_transient_unavailability_recovers_without_mutation(self):
        from unittest.mock import AsyncMock,patch
        from scripts.prune_roles import read_onboarding_with_retry
        response={'enabled':False,'mode':0,'default_channel_ids':[],'prompts':[]}
        with patch('scripts.prune_roles._fetch_onboarding_safe',new=AsyncMock(side_effect=[None,None,response])) as fetch:
            self.assertEqual(await read_onboarding_with_retry(object(),delays=(0,0)),response)
            self.assertEqual(fetch.await_count,3)
            self.assertTrue(all(c.kwargs=={'timeout':90} for c in fetch.await_args_list))
    async def test_permanent_unavailability_blocks(self):
        from unittest.mock import AsyncMock,patch
        from scripts.prune_roles import read_onboarding_with_retry
        with patch('scripts.prune_roles._fetch_onboarding_safe',new=AsyncMock(return_value=None)) as fetch:
            with self.assertRaisesRegex(ValueError,'Onboarding nelze ověřit'):
                await read_onboarding_with_retry(object(),delays=(0,0))
            self.assertEqual(fetch.await_count,3)
