import json,os,sqlite3,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from core import ROLE_KEYS,CHANNEL_KEYS
from experience import Cases
from recovery import backup,verify,restore,digest,DATABASES
from prepare_upgrade import prepare,candidate_fingerprint,verify_candidate
G=100000000000000000
ROOT=Path(__file__).resolve().parent
class UpgradeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.data=self.root/'data';self.data.mkdir()
        self.inst=self.root/'installer';(self.inst/'state').mkdir(parents=True)
        roles={k:str(G+i+1) for i,k in enumerate(sorted(ROLE_KEYS))}
        channels={k:str(G+100+i) for i,k in enumerate(sorted(CHANNEL_KEYS))}
        (self.inst/'state'/f'{G}.json').write_text(json.dumps(roles))
        (self.inst/'state'/f'{G}-server.json').write_text(json.dumps({'channels':channels}))
        (self.data/'state.json').write_text(json.dumps({'guild':G,'objects':{'panel_message':G+300}}))
        c=Cases(self.data/'cases.sqlite3');c.save(G+400,'active',G+500,G+600);c.db.close()
        self.snapshot=self.root/'snapshot';self.target=self.root/'rehearsal'
        self.manifest=backup(self.data,self.inst,G,self.snapshot)
    def tearDown(self):self.tmp.cleanup()
    def test_actual_legacy_migration_and_rollback(self):
        before=digest(self.data/'cases.sqlite3')
        with patch.dict(os.environ,{'DISCORD_TOKEN':'never-forward-this','POLYGON_GUARD_LINKS':'1','POLYGON_AUDIT_MEMBERS':'1'}):
            result=prepare(self.snapshot,self.target,G)
        self.assertEqual(result['databases'],8)
        report=json.loads((self.target/'upgrade-report.json').read_text())
        self.assertFalse(report['ready_for_production'])
        self.assertEqual(report['candidate_fingerprint'],candidate_fingerprint())
        verify_candidate(report)
        self.assertFalse(report['discord_mutations'])
        self.assertNotIn('never-forward-this',str(report))
        self.assertEqual(set(p.name for p in (self.target/'runtime').glob('*.sqlite3')),set(DATABASES))
        self.assertEqual(digest(self.data/'cases.sqlite3'),before)
        self.assertEqual(verify(self.snapshot,G),self.manifest)
        c=Cases(self.target/'runtime'/'cases.sqlite3')
        self.assertEqual(c.get(G+400)['assignee'],str(G+500))
        self.assertEqual(c.get(G+400)['intro'],str(G+600));c.db.close()
        self.assertFalse((self.target/'manifest.json').exists())
        rollback=self.root/'rollback';restore(self.snapshot,G,rollback)
        self.assertEqual(verify(rollback,G),self.manifest)
        self.assertEqual(digest(rollback/'runtime'/'cases.sqlite3'),self.manifest['files']['runtime/cases.sqlite3'])
        # Direct production entrypoint must reject the rehearsal before token validation/import.
        env={**os.environ,'POLYGON_DATA':str(self.target/'runtime'),'DISCORD_TOKEN':''}
        proc=subprocess.run([sys.executable,str(ROOT/'run.py')],env=env,capture_output=True,text=True,timeout=20)
        self.assertNotEqual(proc.returncode,0);self.assertIn('Offline migrační kopie',proc.stderr)
    def test_failed_initialization_leaves_no_candidate(self):
        with patch('prepare_upgrade.subprocess.run',return_value=subprocess.CompletedProcess([],1)):
            with self.assertRaises(RuntimeError):prepare(self.snapshot,self.target,G)
        self.assertFalse(self.target.exists())
        self.assertEqual(verify(self.snapshot,G),self.manifest)
    def test_wrong_guild_and_existing_target(self):
        with self.assertRaises(ValueError):prepare(self.snapshot,self.target,G+1)
        self.target.mkdir()
        with self.assertRaises(ValueError):prepare(self.snapshot,self.target,G)
    def test_no_candidate_inside_snapshot(self):
        with self.assertRaises(ValueError):prepare(self.snapshot,self.snapshot/'candidate',G)
    def test_internal_cannot_mutate_original_snapshot(self):
        env={k:v for k,v in os.environ.items() if not k.startswith('POLYGON_') and k!='DISCORD_TOKEN'}
        proc=subprocess.run([sys.executable,str(ROOT/'prepare_upgrade.py'),'--internal-initialize',str(self.snapshot),'--guild',str(G)],env=env,capture_output=True,text=True,timeout=20)
        self.assertNotEqual(proc.returncode,0)
        self.assertEqual(verify(self.snapshot,G),self.manifest)
