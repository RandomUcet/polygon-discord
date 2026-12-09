import contextlib, io, json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from builder import run, load_manifest, desired, ordered_ids, resolve
from permissions import mask
GID='100000000000000000'; BOT='100000000000000001'; BRO='100000000000000002'
class Fake:
    def __init__(self):
        def role(i,n,pos,perm,managed=False):return dict(id=i,name=n,position=pos,permissions=str(perm),managed=managed,hoist=False,mentionable=False,color=0)
        self.roles=[role(GID,'@everyone',0,0),role(BRO,'Builder',1,8,True)];self.writes=0;self.next=100000000000000010
    def __call__(self,m,p,b=None):
        if m=='GET':
            if p=='/users/@me':return dict(id=BOT,username='Builder')
            if '/members/' in p:return dict(roles=[BRO])
            if p.endswith('/roles'):return json.loads(json.dumps(self.roles))
            return dict(name='Polygon')
        self.writes+=1
        if m=='POST':
            for r in self.roles:
                if r['position']>=1:r['position']+=1
            r=dict(b,id=str(self.next),position=1,managed=False);self.next+=1;self.roles.append(r);return r.copy()
        if p.endswith('/roles'):
            for move in b:
                r=next(r for r in self.roles if r['id']==move['id']);old=r['position'];new=move['position']
                for x in self.roles:
                    if x is r:continue
                    if new<old and new<=x['position']<old:x['position']+=1
                    if old<new and old<x['position']<=new:x['position']-=1
                r['position']=new
            return self.roles
        r=next(r for r in self.roles if r['id']==p.split('/')[-1]);r.update(b);return r.copy()
class Test(unittest.TestCase):
    def test_manifest(self):
        for phase,count in [(1,33),(2,39)]:
            rows,_=load_manifest(phase);self.assertEqual(len(rows),count)
            self.assertTrue(all(not r['name'].startswith('──') for r in rows))
            self.assertTrue(all(not r['permissions'] for r in rows if r['assignment'] in ('self','never')))
            self.assertTrue(all(not mask(r['permissions'])&8 for r in rows))
    def test_apply_and_idempotence(self):
        f=Fake();rows,everyone=load_manifest(2);args=SimpleNamespace(guild=GID,configure_everyone=True,apply=True,adopt_existing=False,yes=True)
        with tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()):
            root=Path(d);run(args,'fake',rows,everyone,f,root);writes=f.writes;run(args,'fake',rows,everyone,f,root);self.assertEqual(writes,f.writes)
            known=json.loads((root/'state'/f'{GID}.json').read_text());ids=[known[r['name']] for r in rows];self.assertEqual(ordered_ids(f.roles,set(ids)),ids)
            self.assertEqual(next(r for r in f.roles if r['id']==GID)['permissions'],str(mask(everyone)))
            self.assertEqual(len(list((root/'backups').glob('*.json'))),2)
    def test_read_only_and_adoption_guard(self):
        f=Fake();rows,everyone=load_manifest(1);f('POST','/guilds/'+GID+'/roles',desired(rows[1]));writes=f.writes
        with tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()):
            args=SimpleNamespace(guild=GID,configure_everyone=False,apply=False,adopt_existing=False,yes=True);run(args,'fake',rows,everyone,f,Path(d));self.assertEqual(writes,f.writes)
            args.apply=True
            with self.assertRaisesRegex(RuntimeError,'untracked'):run(args,'fake',rows,everyone,f,Path(d))
            self.assertEqual(writes,f.writes)
    def test_missing_permissions(self):
        f=Fake();f.roles[1]['permissions']=str(mask(['MANAGE_ROLES']));rows,everyone=load_manifest(1)
        args=SimpleNamespace(guild=GID,configure_everyone=False,apply=True,adopt_existing=False,yes=True)
        with tempfile.TemporaryDirectory() as d, self.assertRaisesRegex(RuntimeError,'lacks permissions'):run(args,'fake',rows,everyone,f,Path(d))
        self.assertEqual(f.writes,0)
if __name__=='__main__':unittest.main()
