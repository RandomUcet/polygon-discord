import json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from core import GUILD,ROLE_KEYS,CHANNEL_KEYS,staging_target,bind_staging_state
from runtime_lock import exclusive_runtime
from start import main as start_main
TEST=100000000000000000
ROOT=Path(__file__).resolve().parent

class StagingLaunchTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        self.inst=self.root/'installer';(self.inst/'state').mkdir(parents=True)
        self.data=self.root/'runtime'
        roles={k:TEST+i+1 for i,k in enumerate(sorted(ROLE_KEYS))}
        channels={k:TEST+100+i for i,k in enumerate(sorted(CHANNEL_KEYS))}
        (self.inst/'state'/f'{TEST}.json').write_text(json.dumps(roles))
        (self.inst/'state'/f'{TEST}-server.json').write_text(json.dumps({'channels':channels}))
    def tearDown(self):self.tmp.cleanup()
    def target(self):return staging_target(TEST,TEST,self.inst,self.data)
    def test_explicit_nonproduction_and_matching_confirmation(self):
        for guild,confirm in ((None,None),(TEST,None),(TEST,TEST+1),(GUILD,GUILD)):
            with self.subTest(guild=guild,confirm=confirm),self.assertRaises(ValueError):
                staging_target(guild,confirm,self.inst,self.data)
        self.assertFalse(self.data.exists())
    def test_bind_empty_state_before_database_and_reuse(self):
        self.assertEqual(self.target(),(TEST,self.inst,self.data))
        with exclusive_runtime(self.data):
            bind_staging_state(self.data,TEST)
        self.assertEqual(json.loads((self.data/'state.json').read_text()),{'guild':TEST,'objects':{}})
        self.target()
    def test_unbound_nonempty_or_foreign_state_rejected(self):
        self.data.mkdir();(self.data/'cases.sqlite3').write_text('legacy')
        with self.assertRaises(ValueError):self.target()
        (self.data/'state.json').write_text(json.dumps({'guild':GUILD,'objects':{}}))
        with self.assertRaises(ValueError):self.target()
        self.assertEqual((self.data/'cases.sqlite3').read_text(),'legacy')
    def test_nested_or_snapshot_paths_rejected(self):
        with self.assertRaises(ValueError):staging_target(TEST,TEST,self.inst,self.inst/'runtime')
        (self.root/'manifest.json').write_text('{}')
        with self.assertRaises(ValueError):self.target()
        self.assertFalse(self.data.exists())
    def test_run_rejects_production_before_token_or_state_write(self):
        env={**os.environ,'POLYGON_GUILD':str(GUILD),'POLYGON_STAGING_GUILD':str(GUILD),'POLYGON_INSTALLER':str(self.inst),'POLYGON_DATA':str(self.data),'DISCORD_TOKEN':'never-used'}
        result=subprocess.run([sys.executable,str(ROOT/'run.py')],env=env,capture_output=True,text=True,timeout=10)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('produkčním serveru',result.stderr)
        self.assertFalse(self.data.exists())
    def test_start_requires_explicit_target_before_side_effects(self):
        with patch('sys.argv',['start.py']),patch('start.venv.EnvBuilder') as v, self.assertRaises(SystemExit):
            start_main()
        v.assert_not_called();self.assertFalse(self.data.exists())
    def test_start_cancelled_before_environment_or_token(self):
        args=['start.py','--guild',str(TEST),'--installer',str(self.inst),'--data',str(self.data)]
        with patch('sys.argv',args),patch('builtins.input',return_value='no'),patch('start.venv.EnvBuilder') as v,patch('start.getpass.getpass') as token,self.assertRaises(SystemExit):
            start_main()
        v.assert_not_called();token.assert_not_called()
        self.assertFalse(self.data.exists())
