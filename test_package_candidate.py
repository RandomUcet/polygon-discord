import json,subprocess,tempfile,unittest,zipfile
from pathlib import Path
from scripts.package_candidate import build,verify,FILES,PREFIX,PREVIEW_FILES,PREVIEW_PREFIX,write_entry

class PackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.repo=self.root/'repo';self.repo.mkdir()
        def git(*args):
            return subprocess.check_output(['git','-C',str(self.repo),*args],stderr=subprocess.DEVNULL).decode().strip()
        self.git=git
        git('init');git('config','user.name','Package test');git('config','user.email','test@example.invalid')
        for p in (*PREVIEW_FILES,'docs/RELEASE.md','docs/UPGRADE.md'):
            dest=self.repo/p;dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_text('fixture '+p)
        for p in ('.env','data/state.json','backups/private.sqlite3','installer/state/private.json'):
            dest=self.repo/p;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text('SECRET_FIXTURE')
        git('add','.');git('commit','-m','fixture');self.sha=git('rev-parse','HEAD')
        self.out=self.root/'candidate.zip'
    def tearDown(self):self.tmp.cleanup()
    def test_exact_commit_and_no_private_files(self):
        (self.repo/'bot.py').write_text('working tree change')
        m=build(self.repo,self.sha,self.out)
        self.assertFalse(m['production_ready'])
        with zipfile.ZipFile(self.out) as z:
            self.assertEqual(z.read(PREFIX+'bot.py'),b'fixture bot.py')
            self.assertNotIn(b'SECRET_FIXTURE',b''.join(z.read(i) for i in z.infolist()))
        self.assertEqual(verify(self.out,self.sha),m)
    def test_reproducible_archive_bytes(self):
        build(self.repo,self.sha,self.out);other=self.root/'second.zip'
        build(self.repo,self.sha,other);self.assertEqual(self.out.read_bytes(),other.read_bytes())
    def test_no_overwrite(self):
        build(self.repo,self.sha,self.out)
        with self.assertRaises(FileExistsError):build(self.repo,self.sha,self.out)
    def test_wrong_commit_and_untrusted_ref(self):
        with self.assertRaises(ValueError):build(self.repo,'HEAD',self.out)
        build(self.repo,self.sha,self.out)
        with self.assertRaises(ValueError):verify(self.out,'0'*40)
    def test_unexpected_path_rejected(self):
        build(self.repo,self.sha,self.out)
        with zipfile.ZipFile(self.out,'a') as z:write_entry(z,'../secret',b'no')
        with self.assertRaises(ValueError):verify(self.out)
    def test_changed_content_rejected(self):
        build(self.repo,self.sha,self.out)
        new=self.root/'changed.zip'
        with zipfile.ZipFile(self.out) as a,zipfile.ZipFile(new,'w') as b:
            for i in a.infolist():b.writestr(i,b'changed' if i.filename==PREFIX+'bot.py' else a.read(i))
        with self.assertRaises(ValueError):verify(new)
    def test_required_file_missing(self):
        self.git('rm','bot.py');self.git('commit','-m','remove required')
        with self.assertRaises(ValueError):build(self.repo,self.git('rev-parse','HEAD'),self.out)

    def test_preview_includes_only_reviewed_installer_files(self):
        for p in ('installer/upgrade.py','installer/publish.py','installer/backups/secret.json'):
            dest=self.repo/p;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text('SECRET_FIXTURE')
        self.git('add','.');self.git('commit','-m','extra private fixture')
        sha=self.git('rev-parse','HEAD')
        m=build(self.repo,sha,self.out,preview=True)
        self.assertEqual(m['channel'],'staging-preview');self.assertFalse(m['production_ready'])
        with zipfile.ZipFile(self.out) as z:
            self.assertIn(PREVIEW_PREFIX+'preview.py',z.namelist())
            self.assertIn(PREVIEW_PREFIX+'installer/assets/server.png',z.namelist())
            self.assertNotIn(b'SECRET_FIXTURE',b''.join(z.read(i) for i in z.infolist()))
        self.assertEqual(verify(self.out,sha),m)
    def test_runtime_excludes_preview_and_installer(self):
        build(self.repo,self.sha,self.out)
        with zipfile.ZipFile(self.out) as z:
            self.assertFalse(any('/installer/' in p or p.endswith('/preview.py') for p in z.namelist()))
