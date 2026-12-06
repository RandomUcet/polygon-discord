import os, subprocess, sys, tempfile, unittest
from pathlib import Path
from runtime_lock import exclusive_runtime

class RuntimeLockTests(unittest.TestCase):
    def test_second_process_rejected_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            cmd=[sys.executable,'-c','from runtime_lock import exclusive_runtime; import sys;\nwith exclusive_runtime(sys.argv[1]): pass',tmp]
            with exclusive_runtime(tmp):
                p=subprocess.run(cmd,capture_output=True,text=True,cwd=Path(__file__).parent)
                self.assertNotEqual(p.returncode,0)
                self.assertIn('Polygon již používá',p.stderr)
            p=subprocess.run(cmd,capture_output=True,text=True,cwd=Path(__file__).parent)
            self.assertEqual(p.returncode,0,p.stderr)
    def test_exception_releases_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,'test'):
                with exclusive_runtime(tmp): raise ValueError('test')
            with exclusive_runtime(tmp):pass
