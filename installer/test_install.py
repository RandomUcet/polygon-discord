import contextlib,copy,io,json,tempfile,unittest
from pathlib import Path
from test_builder import Fake,GID,BOT,BRO
from install import build,flat,check_config,overwrites,mask,DEFAULTS,CATEGORIES,WEBHOOKS,SEEDS,FORUM_SEEDS,load_manifest
class Server(Fake):
 def __init__(self):
    super().__init__();self.guild={'id':GID,'name':'New','features':[],'approximate_member_count':2};self.channels={};self.auto={};self.on={'enabled':False,'prompts':[]};self.hooks={};self.msgs={};self.threads={}; self.pins=set()
    self.channels['100000000000000005']={'id':'100000000000000005','name':'general','type':0,'permission_overwrites':[],'parent_id':None}
 def new(self):self.next+=1;return str(self.next)
 def __call__(self,m,p,b=None):
    base='/guilds/'+GID
    if p=='/users/@me' or '/members/' in p or p==base+'/roles' or p.startswith(base+'/roles/'):return super().__call__(m,p,b)
    if m!='GET':self.writes+=1
    if p in [base,base+'?with_counts=true']:
        if m=='PATCH':self.guild.update(copy.deepcopy(b))
        return copy.deepcopy(self.guild)
    if p==base+'/channels':
        if m=='GET':return copy.deepcopy(list(self.channels.values()))
        if m=='POST':
            c=copy.deepcopy(b);c['id']=self.new();c.setdefault('parent_id',None)
            if 'available_tags' in c:
                for t in c['available_tags']:t['id']=self.new()
            self.channels[c['id']]=c;return copy.deepcopy(c)
        for x in b:self.channels[x['id']]['position']=x['position']
        return copy.deepcopy(list(self.channels.values()))
    if p==base+'/onboarding':
        if m=='PUT':self.on=copy.deepcopy(b)
        return copy.deepcopy(self.on)
    if p.startswith(base+'/auto-moderation/rules'):
        if m=='GET':return copy.deepcopy(list(self.auto.values()))
        if m=='POST':i=self.new();self.auto[i]=dict(b,id=i);return copy.deepcopy(self.auto[i])
        i=p.split('/')[-1];self.auto[i].update(copy.deepcopy(b));return copy.deepcopy(self.auto[i])
    if p==base+'/threads/active':return {'threads':copy.deepcopy(list(self.threads.values()))}
    if p.startswith('/channels/'):
        seg=p.split('/');cid=seg[2]
        if len(seg)==3:
            if m=='PATCH':self.channels[cid].update(copy.deepcopy(b))
            return copy.deepcopy(self.channels[cid])
        sub=seg[3]
        if sub=='webhooks':
            if m=='GET':return copy.deepcopy(self.hooks.get(cid,[]))
            h=dict(id=self.new(),name=b['name'],type=1,token='fake-secret');self.hooks.setdefault(cid,[]).append(h);return copy.deepcopy(h)
        if sub.startswith('messages'):
            if m=='GET':return copy.deepcopy(list(self.msgs.get(cid,{}).values()))
            if m=='POST':i=self.new();msg=dict(b,id=i,author={'id':BOT});self.msgs.setdefault(cid,{})[i]=msg;return copy.deepcopy(msg)
            if m=='PATCH':self.msgs[cid][seg[4]].update(copy.deepcopy(b));return copy.deepcopy(self.msgs[cid][seg[4]])
            if m=='PUT':self.pins.add((cid,seg[-1]));return None
        if sub=='threads':
            if m=='GET':return {'threads':[]}
            i=self.new();obj=dict(id=i,parent_id=cid,name=b['name'],owner_id=BOT);self.threads[i]=obj;return copy.deepcopy(obj)
    raise AssertionError((m,p))
class Tests(unittest.TestCase):
 def test_full_install_and_repeat(self):
    f=Server()
    with tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()):
        root=Path(d);build(f,GID,False,True,root);self.assertEqual(f.writes,0)
        build(f,GID,True,True,root);counts=(len(f.roles),len(f.channels),sum(map(len,f.hooks.values())),sum(map(len,f.msgs.values())),len(f.threads),len(f.auto));self.assertEqual(counts,(96,48,6,12,6,0));self.assertTrue(f.on['enabled'])
        build(f,GID,True,True,root);self.assertEqual(counts,(len(f.roles),len(f.channels),sum(map(len,f.hooks.values())),sum(map(len,f.msgs.values())),len(f.threads),len(f.auto)))
        self.assertTrue((root/'state'/f'{GID}-verified.json').exists());self.assertNotIn('fake-secret',''.join(p.read_text() for p in root.rglob('*.json')))
 def test_permission_separation(self):
    rows,e=load_manifest(2);rs,cs=check_config(rows);roles={r['name']:str(i+100) for i,r in enumerate(rows)};view=mask(['VIEW_CHANNEL']);send=mask(['SEND_MESSAGES'])
    for c in flat():
        o=overwrites(c['access'],GID,roles)
        if c['access'] not in ('public','read'):
            self.assertTrue(int(o[0]['deny'])&view);self.assertFalse(any(x['id']==roles['Community'] for x in o))
        if c['access']=='read': self.assertTrue(int(o[0]['deny'])&send)
 def test_abort_existing(self):
    f=Server();f.channels['99']={'id':'99','name':'customer-data','type':0}
    with tempfile.TemporaryDirectory() as d,self.assertRaisesRegex(RuntimeError,'Untracked channels'):build(f,GID,True,True,Path(d))
    self.assertEqual(f.writes,0)
 def test_member_count_override(self):
    f=Server();f.guild['approximate_member_count']=4
    with tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()):
        root=Path(d)
        with self.assertRaisesRegex(RuntimeError,'allow-existing-members'):build(f,GID,True,True,root)
        self.assertEqual(f.writes,0)
        build(f,GID,False,True,root,allow_existing_members=True);self.assertEqual(f.writes,0)
        build(f,GID,True,True,root,allow_existing_members=True)
        self.assertTrue((root/'state'/f'{GID}-verified.json').exists())
 def test_override_does_not_bypass_channel_guard(self):
    f=Server();f.guild['approximate_member_count']=4;f.channels['99']={'id':'99','name':'customer-data','type':0}
    with tempfile.TemporaryDirectory() as d,self.assertRaisesRegex(RuntimeError,'Untracked channels'):build(f,GID,True,True,Path(d),allow_existing_members=True)
    self.assertEqual(f.writes,0)
 def test_no_admin(self):
    f=Server();f.roles[1]['permissions']='0'
    with tempfile.TemporaryDirectory() as d,self.assertRaisesRegex(RuntimeError,'Administrator'):build(f,GID,True,True,Path(d))
    self.assertEqual(f.writes,0)
 def test_native_automod_explicit_and_preserved(self):
    f=Server()
    with tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()):
        root=Path(d);build(f,GID,True,True,root,native_automod=True)
        self.assertEqual(len(f.auto),3)
        before=copy.deepcopy(f.auto)
        build(f,GID,True,True,root)
        self.assertEqual(f.auto,before)
if __name__=='__main__':unittest.main()
