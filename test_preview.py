import os,tempfile,unittest,sys,json
from pathlib import Path
from unittest.mock import patch
import preview
from core import GUILD,ROLE_KEYS,CHANNEL_KEYS
T=100000000000000000
class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.inst=self.root/'installer';self.inst.mkdir()
        (self.inst/'install.py').write_text('# fixture')
        self.p=patch.object(preview,'ROOT',self.root);self.p.start()
        self.addCleanup(self.p.stop);self.addCleanup(self.tmp.cleanup)
        self.addCleanup(patch.stopall)
        self.target=patch.object(preview,'target',side_effect=lambda value: self.real_target(value,self.root))
        self.real_target=preview.target;self.target.start()
    def maps(self):
        s=self.inst/'state';s.mkdir(exist_ok=True)
        (s/f'{T}.json').write_text(json.dumps({k:T+i+1 for i,k in enumerate(sorted(ROLE_KEYS))}))
        (s/f'{T}-server.json').write_text(json.dumps({'channels':{k:T+i+100 for i,k in enumerate(sorted(CHANNEL_KEYS))}}))
        (s/f'{T}-verified.json').write_text('{}')
    def invoke(self,args,confirmed=None):
        with patch('sys.argv',['preview.py',*args]),patch('builtins.input',return_value=confirmed or str(T)),patch('preview.getpass.getpass',return_value='synthetic-token') as token,patch('preview.subprocess.run') as run:
            yield token,run
    def test_production_and_wrong_confirmation_before_token(self):
        for gid,confirm in [(GUILD,str(GUILD)),(T,'wrong')]:
            with patch('sys.argv',['preview.py','--guild',str(gid)]),patch('builtins.input',return_value=confirm),patch('preview.getpass.getpass') as token,patch('preview.subprocess.run') as run:
                with self.assertRaises(ValueError):preview.main()
                token.assert_not_called();run.assert_not_called()
    def test_existing_verified_install_starts_without_reinstall_and_cleans_env(self):
        self.maps()
        with patch.dict(os.environ,{'POLYGON_CYRIS_ORIGIN':'https://example.invalid','POLYGON_GUARD_LINKS':'1','DISCORD_BOT_TOKEN':'old-token'}),patch('sys.argv',['preview.py','--guild',str(T)]),patch('builtins.input',return_value=str(T)),patch('preview.getpass.getpass',return_value='synthetic-token'),patch('preview.subprocess.run') as run:
            preview.main()
            run.assert_called_once()
            args,kw=run.call_args
            self.assertIn(str(self.root/'start.py'),args[0])
            self.assertIn(str(self.root/'preview-data'/str(T)),args[0])
            self.assertEqual(kw['env']['DISCORD_TOKEN'],'synthetic-token')
            self.assertNotIn('DISCORD_BOT_TOKEN',kw['env'])
            self.assertNotIn('POLYGON_CYRIS_ORIGIN',kw['env'])
            self.assertNotIn('POLYGON_GUARD_LINKS',kw['env'])
    def test_fresh_install_preflight_then_install_then_start(self):
        with patch('sys.argv',['preview.py','--guild',str(T)]),patch('builtins.input',return_value=str(T)),patch('preview.getpass.getpass',return_value='synthetic-token'),patch('preview.subprocess.run') as run:
            def effect(args,**kw):
                if str(self.inst/'install.py') in args and '--check' not in args:self.maps()
            run.side_effect=effect
            preview.main()
            self.assertEqual(run.call_count,3)
            self.assertIn('--check',run.call_args_list[0].args[0])
            self.assertNotIn('--yes',run.call_args_list[1].args[0])
            self.assertIn(str(self.root/'start.py'),run.call_args_list[2].args[0])
    def test_failed_install_never_starts(self):
        with patch('sys.argv',['preview.py','--guild',str(T)]),patch('builtins.input',return_value=str(T)),patch('preview.getpass.getpass',return_value='synthetic-token'),patch('preview.subprocess.run') as run:
            with self.assertRaises(ValueError):preview.main()
            self.assertEqual(run.call_count,2)
    def test_check_does_not_start_or_install(self):
        with patch('sys.argv',['preview.py','--guild',str(T),'--check']),patch('builtins.input',return_value=str(T)),patch('preview.getpass.getpass',return_value='synthetic-token'),patch('preview.subprocess.run') as run:
            preview.main();run.assert_called_once()
            self.assertIn('--check',run.call_args.args[0])
