import contextlib,copy,io,tempfile,unittest
from pathlib import Path
from test_install import Server,GID
from install import build
import upgrade as u
class LiveLike(Server):
 def __call__(self,m,p,b=None):
    s=p.split('/')
    if m=='GET' and len(s)==5 and s[1]=='channels' and s[3]=='messages':return copy.deepcopy(self.msgs[s[2]][s[4]])
    return super().__call__(m,p,b)
class Upgrade(unittest.TestCase):
 def test_acl_matrix(self):
    rows=u.role_targets(); roles={r['name']:str(i+100) for i,r in enumerate(rows)}; base=u.mask(u.BASELINE)
    def p(k,*names):return u.effective(GID,[roles[n] for n in names],base|u.mask([x for r in rows if r['name'] in names for x in r['permissions']]),u.overwrites(k,GID,roles))
    for k in u.CHANNELS:
        self.assertEqual(bool(p(k)&u.mask(['VIEW_CHANNEL'])),k not in u.PRIVATE,k)
        if k in u.PUBLISH:
            self.assertFalse(p(k)&u.mask(['SEND_MESSAGES','CREATE_PUBLIC_THREADS','SEND_MESSAGES_IN_THREADS','SEND_POLLS']),k)
            for n in u.PUBLISH[k]:self.assertTrue(p(k,n)&u.mask(['SEND_MESSAGES']),(k,n))
        if k in u.PRIVATE:
            for r in rows:
                if r['assignment']=='self':self.assertFalse(p(k,r['name'])&u.mask(['VIEW_CHANNEL']),(k,r['name']))
            for n in u.PRIVATE[k]:self.assertTrue(p(k,n)&u.mask(['VIEW_CHANNEL']),(k,n))
    self.assertFalse(p('cyris','Infrastructure')&u.mask(['VIEW_CHANNEL']))
    self.assertFalse(p('cylab','ACL · CYRIS')&u.mask(['VIEW_CHANNEL']))
    self.assertFalse(p('cyris','ACL · EXCON')&u.mask(['VIEW_CHANNEL']))
    self.assertFalse(p('modlog','Moderator')&u.mask(['SEND_MESSAGES','MANAGE_MESSAGES','MANAGE_THREADS','PIN_MESSAGES']))
    self.assertTrue(p('archive','Education Team')&u.mask(['MANAGE_THREADS']))
    self.assertFalse(p('archive','Mentor')&u.mask(['MANAGE_THREADS']))
 def test_migrate_and_repeat(self):
    f=LiveLike()
    with tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()):
        root=Path(d);build(f,GID,True,True,root); old=(set(f.channels),set(r['id'] for r in f.roles),copy.deepcopy(f.hooks),len(f.threads),sum(map(len,f.msgs.values())),copy.deepcopy(f.on));before=f.writes
        u.run(f,GID,False,root,False);self.assertEqual(f.writes,before)
        u.run(f,GID,True,root,False)
        self.assertEqual(old,(set(f.channels),set(r['id'] for r in f.roles),f.hooks,len(f.threads),sum(map(len,f.msgs.values())),f.on))
        plan=u.plan(f,GID,root);self.assertFalse(any(x[3] for x in plan[-1]))
        snapshot=copy.deepcopy((f.roles,f.channels,f.msgs));u.run(f,GID,True,root,False);self.assertEqual(snapshot,(f.roles,f.channels,f.msgs))
        self.assertTrue((root/'state'/f'{GID}-redesign-verified.json').exists())
 def test_unknown_acl_aborts_before_writes(self):
    f=LiveLike()
    with tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()):
        root=Path(d);build(f,GID,True,True,root); next(c for c in f.channels.values() if c['name']=='atrium')['permission_overwrites']=[{'id':'123','type':1,'allow':'0','deny':'1024'}]; before=f.writes
        with self.assertRaisesRegex(RuntimeError,'Vlastní ACL'):u.run(f,GID,True,root,False)
        self.assertEqual(f.writes,before)
if __name__=='__main__':unittest.main()
