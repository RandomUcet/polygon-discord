import json,struct,subprocess,tempfile,unittest,zipfile,zlib
from pathlib import Path
from scripts.package_candidate import build,verify,BRAND_ASSETS,FILES,PREFIX,PREVIEW_FILES,PREVIEW_PREFIX,write_entry

def minimal_png():
    def chunk(ctype,data):
        return struct.pack('>I',len(data))+ctype+data+struct.pack('>I',zlib.crc32(ctype+data)&0xFFFFFFFF)
    ihdr=struct.pack('>IIBBBBB',1,1,8,2,0,0,0)
    idat=zlib.compress(b'\x00\x31\x31\x31')
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',ihdr)+chunk(b'IDAT',idat)+chunk(b'IEND',b'')

class PackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.repo=self.root/'repo';self.repo.mkdir()
        def git(*args):
            return subprocess.check_output(['git','-C',str(self.repo),*args],stderr=subprocess.DEVNULL).decode().strip()
        self.git=git
        git('init');git('config','user.name','Package test');git('config','user.email','test@example.invalid')
        png_bytes=minimal_png()
        for p in (*PREVIEW_FILES,'docs/RELEASE.md','docs/UPGRADE.md'):
            dest=self.repo/p;dest.parent.mkdir(parents=True,exist_ok=True)
            if p.endswith('.png'):dest.write_bytes(png_bytes)
            elif p=='assets/brand/CYLAB_barvy_a_pismo.json':dest.write_text('{"brand":"CYLAB"}')
            else:dest.write_text('fixture '+p)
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
    def test_brand_assets_complete_in_dev_and_preview(self):
        build(self.repo,self.sha,self.out)
        prv=self.root/'preview.zip'
        build(self.repo,self.sha,prv,preview=True)
        for archive,pref in ((self.out,PREFIX),(prv,PREVIEW_PREFIX)):
            with zipfile.ZipFile(archive) as z:
                names=set(z.namelist())
                for asset in BRAND_ASSETS:
                    self.assertIn(pref+asset,names)
    def test_corrupted_png_and_invalid_brand_json_rejected(self):
        # Corrupted PNG rejected at build time
        (self.repo/'assets/brand/banners/welcome.png').write_bytes(b'not a valid png')
        self.git('add','assets/brand/banners/welcome.png');self.git('commit','-m','corrupt png')
        with self.assertRaises(ValueError):build(self.repo,self.git('rev-parse','HEAD'),self.out)
        # Restore PNG, test truncated CRC corruption
        bad=bytearray(minimal_png());bad[-5]^=0xFF
        (self.repo/'assets/brand/banners/welcome.png').write_bytes(bytes(bad))
        self.git('add','assets/brand/banners/welcome.png');self.git('commit','-m','bad crc')
        with self.assertRaises(ValueError):build(self.repo,self.git('rev-parse','HEAD'),self.out)
        # Restore valid PNG, corrupt JSON
        (self.repo/'assets/brand/banners/welcome.png').write_bytes(minimal_png())
        (self.repo/'assets/brand/CYLAB_barvy_a_pismo.json').write_text('{bad json')
        self.git('add','.');self.git('commit','-m','bad json')
        with self.assertRaises(ValueError):build(self.repo,self.git('rev-parse','HEAD'),self.out)
        # Verify also catches corrupted PNG tampered inside an archive
        (self.repo/'assets/brand/CYLAB_barvy_a_pismo.json').write_text('{"brand":"CYLAB"}')
        self.git('add','.');self.git('commit','-m','fixed')
        ok_sha=self.git('rev-parse','HEAD')
        build(self.repo,ok_sha,self.out)
        tampered=self.root/'tampered.zip'
        with zipfile.ZipFile(self.out) as a,zipfile.ZipFile(tampered,'w') as b:
            for i in a.infolist():
                b.writestr(i,b'corrupt' if i.filename==PREFIX+'assets/brand/services/security.png' else a.read(i))
        with self.assertRaises(ValueError):verify(tampered)

    def test_role_governance_distribution(self):
        build(self.repo,self.sha,self.out)
        with zipfile.ZipFile(self.out) as z:
            for path in ('role_names.py','scripts/compact_legacy_roles.py','scripts/review_live_topology.py'):
                self.assertIn(PREFIX+path,z.namelist())
