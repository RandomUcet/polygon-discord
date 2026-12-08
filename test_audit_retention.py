import tempfile,unittest,time,asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock
import discord
from discord import app_commands
from audit_stream import AuditStream
from audit_retention import Retention,RetentionService,DAY
from moderation import Moderation
from desk import Desk

class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)
        self.m=Moderation(p/'mod.db');self.d=Desk(p/'desk.db');self.now=int(time.time())
        self.a=AuditStream(self.m,self.d,lambda:self.now);self.a.start()
        self.r=Retention(self.a)
    def tearDown(self):
        self.m.db.close();self.d.db.close();self.tmp.cleanup()
    def row(self,stream='messages',state='sent',receipt=(200,201,202)):
        self.a.record(stream,'test',subject=123)
        row=self.a.due()[0]
        if state=='expired':
            self.a.pause();self.a.start()
        else:
            self.a.claim(row);self.a.finish(row,state,receipt if state=='sent' else None)
        return row['id']
    def test_default_disabled_and_read_only_preview(self):
        cid=self.row()
        self.now+=31*DAY
        self.assertEqual(self.r.preview(30,90)['remote'],1)
        self.assertFalse(self.r.policy()['enabled'])
        self.assertEqual(self.r.eligible(),[])
    def test_retention_uses_finish_and_stream_class(self):
        a=self.row();b=self.row('warnings',receipt=(210,211,212))
        self.now+=30*DAY-1;self.r.configure(True,30,90)
        self.assertEqual(self.r.eligible(),[])
        self.now+=1
        self.assertEqual([r['id'] for r in self.r.eligible()],[a])
        self.now+=60*DAY
        self.assertEqual({r['id'] for r in self.r.eligible()},{a,b})
    def test_untracked_uncertain_and_held_not_eligible(self):
        self.row(receipt=None);self.row(state='uncertain')
        cid=self.row();self.r.hold(cid,True)
        self.now+=100*DAY;self.r.configure(True,30,90)
        p=self.r.preview(30,90)
        self.assertEqual((p['untracked'],p['uncertain'],p['held']),(1,1,1))
        self.assertEqual(self.r.eligible(),[])
    def test_expired_local_only_and_source_records_preserved(self):
        self.m.create(100000000000000001,100000000000000002,'warning',0,'Keep')
        self.row(state='expired');self.now+=31*DAY;self.r.configure(True,30,90)
        row=self.r.eligible()[0];self.r.remove(row)
        self.assertEqual(self.r.eligible(),[])
        self.assertEqual(self.m.db.execute('SELECT COUNT(*) FROM sanctions').fetchone()[0],1)
    def test_deferred_retry_and_hold(self):
        cid=self.row();self.now+=31*DAY;self.r.configure(True,30,90)
        row=self.r.eligible()[0];self.r.defer(row)
        self.assertEqual(self.r.eligible(),[]);self.assertEqual(self.r.preview(30,90)['deferred'],1)
        self.now+=3600;self.assertEqual(len(self.r.eligible()),1)
        self.r.hold(cid,True);self.r.remove(row)
        self.assertEqual(self.r.preview(30,90)['held'],1)
    def test_policy_limits(self):
        for a,b in [(6,90),(30,29),(30,366)]:
            with self.assertRaises(ValueError):self.r.configure(True,a,b)
        self.assertFalse(self.r.policy()['enabled'])
    def test_additive_schema_preserves_old_rows(self):
        cid=self.row(receipt=None)
        r=Retention(AuditStream(self.m,self.d,lambda:self.now))
        self.assertEqual(r.db.execute('SELECT id FROM audit_outbox').fetchone()[0],cid)
        self.assertIsNone(r.db.execute('SELECT delivery_message FROM audit_outbox').fetchone()[0])
    def test_migrate_actual_legacy_outbox(self):
        # A separate pre-receipt DB with original table and existing sent row.
        import sqlite3
        path=Path(self.tmp.name)/'legacy.db'
        db=sqlite3.connect(path);db.row_factory=sqlite3.Row
        db.execute("""CREATE TABLE audit_outbox(id INTEGER PRIMARY KEY AUTOINCREMENT, stream TEXT NOT NULL,
           event TEXT NOT NULL,subject TEXT,object_id TEXT,actor TEXT,created INTEGER NOT NULL,
           state TEXT NOT NULL DEFAULT 'pending',finished INTEGER)""")
        db.execute("INSERT INTO audit_outbox(stream,event,created,state,finished) VALUES('messages','test',1,'sent',2)")
        db.commit()
        try:
            a=AuditStream(SimpleNamespace(db=db),self.d,lambda:self.now)
            ret=Retention(a)
            self.assertEqual(ret.preview(30,90)['untracked'],1)
            ret.configure(True,30,90);self.assertEqual(ret.eligible(),[])
        finally:db.close()
    def test_remove_rechecks_policy_and_protects_pending(self):
        cid=self.row()
        row=dict(self.a.db.execute('SELECT * FROM audit_outbox WHERE id=?',(cid,)).fetchone())
        self.assertFalse(self.r.remove(row))
        self.r.configure(True,30,90);self.assertFalse(self.r.remove(row))
        self.a.record('messages','pending');pending=self.a.due()[0]
        self.now+=100*DAY
        self.assertFalse(self.r.remove(pending))
        self.assertTrue(self.r.remove(row))
    def test_receipt_identity_persisted(self):
        cid=self.row()
        row=self.a.db.execute('SELECT * FROM audit_outbox WHERE id=?',(cid,)).fetchone()
        self.assertEqual((row['delivery_channel'],row['delivery_hook'],row['delivery_message']),('200','201','202'))
    def test_invalid_receipt_not_committed(self):
        self.a.record('messages','test');r=self.a.due()[0];self.a.claim(r)
        with self.assertRaises(ValueError):self.a.finish(r,'sent',(200,201,0))
        self.a.recover()
        self.assertEqual(self.a.counts()['uncertain'],1)
class RetentionServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.g=SimpleNamespace(id=123,owner_id=99,unavailable=False,fetch_member=AsyncMock())
        self.guild=discord.Object(id=123)
        self.client=discord.Client(intents=discord.Intents.none())
        self.tree=app_commands.CommandTree(self.client)
        group=app_commands.Group(name='system',description='test');self.tree.add_command(group,guild=self.guild)
        self.bot=SimpleNamespace(installed=True,is_ready=lambda:True,tree=self.tree)
        self.ch=SimpleNamespace(id=200)
        self.msg=SimpleNamespace(id=202,webhook_id=201,channel=self.ch,pinned=False)
        self.hook=SimpleNamespace(id=201,fetch_message=AsyncMock(return_value=self.msg),delete_message=AsyncMock())
        self.audit=SimpleNamespace(active=lambda:True,objects=AsyncMock(return_value=(self.ch,self.hook)),lock=asyncio.Lock())
        self.store=MagicMock()
        self.store.policy.return_value={'enabled':True,'routine':30,'security':90}
        self.store.preview.return_value=dict.fromkeys(('remote','local','untracked','uncertain','held','deferred'),0)
        self.row={'id':1,'stream':'messages','state':'sent','delivery_channel':'200','delivery_hook':'201','delivery_message':'202'}
        self.store.eligible.return_value=[self.row]
        self.s=RetentionService(self.bot,self.guild,self.audit,self.store)
        async def respond(i,text):
            if i.response.is_done():await i.followup.send(text,ephemeral=True)
            else:await i.response.send_message(text,ephemeral=True)
        self.group=self.s.register(lambda t,d,c,s:discord.Embed(title=t,description=d,color=c),respond,lambda i:i.guild.id==123)
    async def asyncTearDown(self):await self.client.close()
    async def test_exact_verified_delete_then_local_remove(self):
        await self.s.sweep(self.g)
        self.hook.delete_message.assert_awaited_once_with(202)
        self.store.remove.assert_called_once_with(self.row)
    async def test_pinned_or_wrong_identity_preserved(self):
        for field,value in [('pinned',True),('webhook_id',999),('id',999)]:
            old=getattr(self.msg,field);setattr(self.msg,field,value)
            await self.s.sweep(self.g);setattr(self.msg,field,old)
        self.hook.delete_message.assert_not_awaited();self.store.remove.assert_not_called()
        self.assertEqual(self.store.defer.call_count,3)
    async def test_replaced_webhook_no_delete(self):
        self.hook.id=999;await self.s.sweep(self.g)
        self.hook.fetch_message.assert_not_awaited();self.store.remove.assert_not_called()
    async def test_acl_drift_no_delete(self):
        self.audit.objects.side_effect=ValueError('drift');await self.s.sweep(self.g)
        self.hook.delete_message.assert_not_awaited();self.store.defer.assert_called_once()
    def missing(self,code):
        return discord.NotFound(SimpleNamespace(status=404,reason='missing'),{'code':code,'message':'missing'})
    async def test_exact_unknown_message_safe_to_remove(self):
        self.hook.fetch_message.side_effect=self.missing(10008)
        await self.s.sweep(self.g)
        self.store.remove.assert_called_once_with(self.row)
        self.hook.delete_message.assert_not_awaited()
    async def test_unknown_webhook_not_confirmed_absent(self):
        self.hook.fetch_message.side_effect=self.missing(10015)
        await self.s.sweep(self.g)
        self.store.remove.assert_not_called();self.store.defer.assert_called_once()
    async def test_ambiguous_delete_retry_keeps_receipt(self):
        self.hook.delete_message.side_effect=asyncio.TimeoutError()
        await self.s.sweep(self.g);self.store.remove.assert_not_called()
        self.store.defer.assert_called_once()
    async def test_paused_or_disabled_no_network(self):
        self.audit.active=lambda:False;await self.s.sweep(self.g)
        self.audit.active=lambda:True;self.store.policy.return_value['enabled']=False
        await self.s.sweep(self.g);self.audit.objects.assert_not_awaited()
    async def test_expired_local_no_network(self):
        self.row['state']='expired';await self.s.sweep(self.g)
        self.audit.objects.assert_not_awaited();self.store.remove.assert_called_once()
    def interaction(self,uid=99):
        user=SimpleNamespace(id=uid,bot=False,pending=False,is_timed_out=lambda:False)
        response=SimpleNamespace(send_message=AsyncMock(),defer=AsyncMock())
        response.is_done=lambda:bool(response.defer.await_count or response.send_message.await_count)
        return SimpleNamespace(guild=self.g,user=user,response=response,followup=SimpleNamespace(send=AsyncMock()))
    async def test_preview_no_mutation(self):
        i=self.interaction();self.g.fetch_member.return_value=i.user
        await self.group.get_command('retence').callback(i,14,60,True,False)
        self.store.preview.assert_called_once_with(14,60);self.store.configure.assert_not_called()
    async def test_owner_confirm_and_nonowner_denial(self):
        i=self.interaction(10)
        await self.group.get_command('retence').callback(i,14,60,True,True)
        self.g.fetch_member.assert_not_awaited();self.store.configure.assert_not_called()
        j=self.interaction();self.g.fetch_member.return_value=j.user
        await self.group.get_command('retence').callback(j,14,60,True,True)
        self.store.configure.assert_called_once_with(True,14,60)
