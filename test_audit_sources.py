import tempfile,unittest,sqlite3
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from audit_sources import Sources,emit
from audit_stream import STREAMS,AuditStream
from audit_stream_ui import COLORS
from knowledge import Knowledge
from recognition import Recognition
from culture import Culture
from moderation import Moderation
from desk import Desk
A=100000000000000001
B=A+1
C=A+2
D=A+3
R=A+4
CH=A+5
M=A+6
G=123
class AuditSourceTests(unittest.TestCase):
    def setUp(self):
        self.audit=MagicMock()
        self.service=MagicMock()
        self.service.active.return_value=True;self.service.bot.installed=True
        self.service.public={CH};self.service.visible_public.return_value=True
        self.s=Sources(self.audit,self.service,SimpleNamespace(id=G))
    def test_all_streams_have_colors(self):
        self.assertEqual(len(STREAMS),17)
        self.assertEqual(set(STREAMS),set(COLORS))
    def test_invite_no_code_or_inviter(self):
        invite=SimpleNamespace(guild=SimpleNamespace(id=G),channel=SimpleNamespace(id=CH),code='SECRET',inviter=SimpleNamespace(id=A))
        self.s.invite(invite,'invite_created')
        self.audit.record.assert_called_once_with('invites','invite_created',object_id=CH)
    def test_wrong_guild_invite_denied(self):
        self.s.invite(SimpleNamespace(guild=SimpleNamespace(id=G+1),channel=SimpleNamespace(id=CH)),'invite_deleted')
        self.audit.record.assert_not_called()
    def test_private_invite_denied(self):
        self.service.visible_public.return_value=False
        self.s.invite(SimpleNamespace(guild=SimpleNamespace(id=G),channel=SimpleNamespace(id=CH)),'invite_deleted')
        self.audit.record.assert_not_called()
    def test_role_permissions_changes_only(self):
        before=SimpleNamespace(permissions=SimpleNamespace(value=1))
        after=SimpleNamespace(guild=SimpleNamespace(id=G),id=A,permissions=SimpleNamespace(value=1))
        self.s.role(before,after);self.audit.record.assert_not_called()
        after.permissions.value=2;self.s.role(before,after)
        self.audit.record.assert_called_once_with('permissions','role_permissions_changed',object_id=A)
    def test_channel_acl_change_only_mapped(self):
        import discord
        before=SimpleNamespace(overwrites={})
        after=SimpleNamespace(guild=SimpleNamespace(id=G),id=CH,overwrites={discord.Object(id=G):discord.PermissionOverwrite(view_channel=False)})
        self.s.channel(before,after)
        self.audit.record.assert_called_once_with('permissions','channel_permissions_changed',object_id=CH)
        self.audit.reset_mock();after.id=CH+1;self.s.channel(before,after)
        self.audit.record.assert_not_called()
    def test_transitions_deduplicated(self):
        self.s.transition('infrastructure','cyris','ok',True)
        self.s.transition('infrastructure','cyris','ok',True)
        self.s.transition('infrastructure','cyris','down',True)
        self.assertEqual(self.audit.record.call_count,2)
    def test_pause_no_record_and_resets(self):
        self.s.transition('infrastructure','cyris','ok',True)
        self.service.active.return_value=False
        self.s.transition('infrastructure','cyris','down',True)
        self.assertEqual(self.audit.record.call_count,1);self.assertEqual(self.s.last,{})
    def test_poll_only_states_no_private_details(self):
        gateway=SimpleNamespace(report=lambda:{'cyris':SimpleNamespace(state='down',detail='SECRET'),'intranet':SimpleNamespace(state='disabled')})
        health=SimpleNamespace(report=lambda _: {'audit':{'state':'failed'},'stats':{'state':'failed'},'voice':{'state':'completed'}})
        notices=SimpleNamespace(counts=lambda:{'uncertain':1})
        self.s.poll(gateway,health,{},notices);self.s.poll(gateway,health,{},notices)
        self.assertEqual(self.audit.record.call_count,3)
        self.assertNotIn('SECRET',str(self.audit.record.call_args_list))
    def test_supplemental_failure_not_raised(self):
        self.audit.record.side_effect=sqlite3.OperationalError('SECRET')
        emit(self.audit,'resources','resource_published',object_id=1)

class DomainAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)
        self.k=Knowledge(p/'knowledge.db');self.c=Culture(p/'culture.db');self.r=Recognition(self.c)
        self.m=Moderation(p/'mod.db');self.d=Desk(p/'desk.db');self.a=AuditStream(self.m,self.d);self.a.start()
        self.k.audit=self.a;self.r.audit=self.a
    def tearDown(self):
        for s in (self.k,self.c,self.m,self.d):s.db.close()
        self.tmp.cleanup()
    def resource(self):
        return self.k.submit(A,'SECRET TITLE','SECRET BODY','https://example.org/secret','dev','cs','reference','','Public link',True)['id']
    def highlight(self):
        for voter in (B,C,D):cid=self.r.nominate(CH,M,A,voter)
        self.r.consent(cid,A,True);return cid
    def test_resource_only_public_transitions(self):
        cid=self.resource();self.assertEqual(self.a.due(),[])
        self.k.review(cid,B,True,rights_checked=True);self.k.remove(cid,A)
        rows=self.a.due()
        self.assertEqual([x['event'] for x in rows],['resource_published','resource_removed'])
        self.assertNotIn('SECRET',str(rows));self.assertTrue(all(x['subject'] is None and x['actor'] is None for x in rows))
    def test_pending_resource_removed_not_logged(self):
        self.k.remove(self.resource(),A);self.assertEqual(self.a.due(),[])
    def test_starboard_only_public_transitions(self):
        cid=self.highlight();self.assertEqual(self.a.due(),[])
        self.r.approve(cid,R);self.r.approve(cid,R)
        self.r.consent(cid,A,False)
        rows=self.a.due()
        self.assertEqual([x['event'] for x in rows],['highlight_published','highlight_withdrawn'])
        self.assertTrue(all(x['subject'] is None and x['actor'] is None for x in rows))
    def test_starboard_vote_removal(self):
        cid=self.highlight();self.r.approve(cid,R);self.r.unvote(cid,B)
        self.assertEqual([x['event'] for x in self.a.due()],['highlight_published','highlight_withdrawn'])
    def test_paused_domain_not_logged(self):
        self.a.pause();cid=self.resource();self.k.review(cid,B,True,rights_checked=True)
        self.assertEqual(self.a.due(),[])
    def test_failed_audit_does_not_reverse_approval(self):
        audit=MagicMock();audit.record.side_effect=sqlite3.OperationalError('fail')
        self.k.audit=audit
        cid=self.resource();self.k.review(cid,B,True,rights_checked=True)
        self.assertEqual(self.k.get(cid)['status'],'published')

    def test_return_and_revision_stay_private(self):
        cid=self.resource();self.k.review(cid,B,False,'Oprav')
        self.k.revise(cid,A,1,'Nový','Popis','https://example.org/new','','Public link',True)
        self.assertEqual(self.a.due(),[])
