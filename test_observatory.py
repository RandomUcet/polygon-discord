import json,tempfile,unittest
from pathlib import Path
from editorial import Editorial
from observatory import Observatory,parse_feed,github_url
NOW=1800000000
AUTHOR=100000000000000001
REVIEWER=100000000000000002
RSS=b'<rss><channel><item><title>New feature</title><link>https://github.blog/changelog/feature/?ref=x</link><pubDate>Fri, 15 Jan 2027 08:00:00 +0000</pubDate></item></channel></rss>'
class ObservatoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.ed=Editorial(Path(self.tmp.name)/'editorial.db');self.o=Observatory(self.ed)
    def tearDown(self):
        self.ed.db.close();self.tmp.cleanup()
    def seed(self):
        self.o.ingest('github',[('github','id','Title','https://github.blog/changelog/feature/',NOW)],NOW)
        return self.o.queue(['brief'],now=NOW)[0]['id']
    def test_dedup(self):
        cid=self.seed();self.seed()
        self.assertEqual(len(self.o.queue(['brief'],now=NOW)),1)
        self.assertEqual(self.o.health()['github']['imported'],0)
    def test_service_boundary(self):
        self.seed();self.assertEqual(self.o.queue(['security'],now=NOW),[])
    def test_conversion_and_independent_review(self):
        cid=self.seed();aid=self.o.convert(cid,AUTHOR,'Český nadpis','Vlastní shrnutí',NOW)
        self.assertEqual(self.ed.get(aid)['status'],'pending')
        self.assertEqual(self.o.get(cid)['article_id'],aid)
        with self.assertRaises(ValueError):self.o.convert(cid,AUTHOR,'Další','Text',NOW)
        with self.assertRaises(ValueError):self.ed.review(aid,AUTHOR,True,now=NOW)
        self.ed.review(aid,REVIEWER,True,now=NOW)
    def test_dismiss_stays_dismissed(self):
        cid=self.seed();self.o.dismiss(cid,AUTHOR,'Nerelevantní')
        self.o.ingest('github',[('github','id','Title','https://github.blog/changelog/feature/',NOW)],NOW)
        self.assertEqual(self.o.queue(['brief'],now=NOW),[])
    def test_old_items_hidden(self):
        cid=self.seed()
        self.assertEqual(self.o.queue(['brief'],now=NOW+15*86400),[])
        with self.assertRaises(ValueError):self.o.convert(cid,AUTHOR,'Nadpis','Text',NOW+15*86400)
    def test_health_preserves_success(self):
        self.seed();self.o.failure('github',NOW+1)
        self.assertEqual(self.o.health()['github']['success'],NOW)
        self.assertEqual(self.o.health()['github']['error'],'fetch-or-parse')
    def test_rss(self):
        from observatory import parse_date
        now=parse_date('2027-01-15T12:00:00+00:00')
        rows=parse_feed('github',RSS,now)
        self.assertEqual(len(rows),1);self.assertEqual(rows[0][3],'https://github.blog/changelog/feature/')
    def test_bad_links(self):
        for u in ['http://github.blog/changelog/x','https://github.blog.evil.org/changelog/x','https://x@github.blog/changelog/x','https://github.blog/private','https://github.blog/changelog/x\\y']:
            with self.assertRaises(ValueError):github_url(u)
    def test_xml_entities_rejected(self):
        with self.assertRaises(ValueError):parse_feed('github',b'<!DOCTYPE a [<!ENTITY x "x">]><rss/>',NOW)
        with self.assertRaises((ValueError,UnicodeError)):parse_feed('github','<!DOCTYPE a><rss/>'.encode('utf-16'),NOW)
    def test_kev_metadata(self):
        import datetime as dt
        date=dt.datetime.fromtimestamp(NOW,dt.timezone.utc).date().isoformat()
        obj={'count':1,'vulnerabilities':[{'cveID':'CVE-2027-1234','vendorProject':'Vendor','product':'Product','dateAdded':date}]}
        rows=parse_feed('kev',json.dumps(obj).encode(),NOW)
        self.assertEqual(rows[0][1],'CVE-2027-1234')
        self.assertEqual(rows[0][3],'https://www.cisa.gov/known-exploited-vulnerabilities-catalog')
    def test_incomplete_kev_rejected(self):
        with self.assertRaises(ValueError):parse_feed('kev',b'{"count":2,"vulnerabilities":[]}',NOW)

    def test_atom(self):
        from observatory import parse_date
        now=parse_date('2027-01-15T12:00:00+00:00')
        xml=b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Feature</title><link href="https://github.blog/changelog/feature/"/><published>2027-01-15T08:00:00Z</published></entry></feed>'
        self.assertEqual(len(parse_feed('github',xml,now)),1)
    def test_transaction_rolls_back_on_invalid_article(self):
        cid=self.seed()
        with self.assertRaises(ValueError):self.o.convert(cid,AUTHOR,'','Body',NOW)
        self.assertEqual(self.o.get(cid)['status'],'pending')
        self.assertEqual(self.ed.list(['brief']),[])
    def test_network_refuses_redirect_and_compression(self):
        from observatory import bounded_fetch
        from unittest.mock import patch,MagicMock
        for status,encoding in ((302,'identity'),(200,'gzip')):
            with patch('observatory.http.client.HTTPSConnection') as conn:
                response=conn.return_value.getresponse.return_value
                response.status=status
                response.getheader.side_effect=lambda k,d=None:encoding if k=='Content-Encoding' else d
                with self.assertRaises(ValueError):bounded_fetch('github')
                response.read1.assert_not_called()
                conn.return_value.close.assert_called_once()
    def test_network_bounded_payload(self):
        from observatory import bounded_fetch
        from unittest.mock import patch
        with patch('observatory.MAX_BYTES',4),patch('observatory.http.client.HTTPSConnection') as conn:
            response=conn.return_value.getresponse.return_value
            response.status=200
            response.getheader.side_effect=lambda k,d=None:d
            response.read1.return_value=b'12345'
            with self.assertRaises(ValueError):bounded_fetch('github')
            conn.return_value.close.assert_called_once()
    def test_long_link_rejected(self):
        with self.assertRaises(ValueError):github_url('https://github.blog/changelog/'+'x'*500)

    def digest_seed(self):
        start,end=self.o.digest_period(NOW)
        url='https://github.blog/changelog/feature/'
        self.o.ingest('github',[('github','digest-item','Feature @everyone **test**',url,start+100)],NOW)
        return self.o.digest_items('github',NOW)[0]['id']
    def test_digest_pending_and_independent_review(self):
        cid=self.digest_seed()
        aid=self.o.digest_create('github',AUTHOR,[cid],'České vysvětlení významu pro komunitu.',NOW)
        article=self.ed.get(aid)
        self.assertEqual(article['status'],'pending')
        self.assertEqual(article['service'],'brief')
        self.assertIn('https://github.blog/changelog/feature/',article['body'])
        self.assertNotIn('@everyone',article['body'])
        self.assertEqual(self.o.get(cid)['status'],'pending')
        self.assertEqual(self.ed.due(NOW),[])
        with self.assertRaises(ValueError):self.ed.review(aid,AUTHOR,True,now=NOW)
        self.ed.review(aid,REVIEWER,True,now=NOW)
        self.assertEqual(self.ed.due(NOW)[0]['id'],aid)
    def test_digest_one_per_period(self):
        cid=self.digest_seed()
        aid=self.o.digest_create('github',AUTHOR,[cid],'České vysvětlení významu pro komunitu.',NOW)
        self.ed.withdraw(aid,AUTHOR,'Úprava')
        with self.assertRaises(ValueError):self.o.digest_create('github',AUTHOR,[cid],'České vysvětlení významu pro komunitu.',NOW)
        self.assertEqual(len(self.ed.list(['brief'])),1)
    def test_digest_rejects_stale_and_failed_source(self):
        cid=self.digest_seed()
        with self.assertRaises(ValueError):self.o.digest_create('github',AUTHOR,[cid],'České vysvětlení významu pro komunitu.',NOW+7201)
        self.o.failure('github',NOW)
        with self.assertRaises(ValueError):self.o.digest_create('github',AUTHOR,[cid],'České vysvětlení významu pro komunitu.',NOW)
        self.assertEqual(self.ed.list(['brief']),[])
    def test_digest_period_boundaries(self):
        start,end=self.o.digest_period(NOW)
        url='https://github.blog/changelog/feature/'
        self.o.ingest('github',[('github',str(n),'Title',url,n) for n in (start-1,start,end-1,end)],NOW)
        self.assertEqual({r['published'] for r in self.o.digest_items('github',NOW)},{start,end-1})
    def test_digest_invalid_selection(self):
        cid=self.digest_seed()
        for ids in ([],[cid,cid],[999],[True],[cid]*6):
            with self.assertRaises(ValueError):self.o.digest_create('github',AUTHOR,ids,'České vysvětlení významu pro komunitu.',NOW)
        self.assertEqual(self.ed.list(['brief']),[])
    def test_digest_cross_source_and_dismissed_denied(self):
        cid=self.digest_seed();self.o.ingest('kev',[],NOW)
        with self.assertRaises(ValueError):self.o.digest_create('kev',AUTHOR,[cid],'České vysvětlení významu pro komunitu.',NOW)
        self.o.dismiss(cid,AUTHOR,'Nerelevantní')
        with self.assertRaises(ValueError):self.o.digest_create('github',AUTHOR,[cid],'České vysvětlení významu pro komunitu.',NOW)
    def test_kev_digest_correct_date_label(self):
        start,end=self.o.digest_period(NOW)
        self.o.ingest('kev',[('kev','CVE-2027-1234','CVE-2027-1234 · Vendor / Product','https://www.cisa.gov/known-exploited-vulnerabilities-catalog',start)],NOW)
        cid=self.o.digest_items('kev',NOW)[0]['id']
        a=self.ed.get(self.o.digest_create('kev',AUTHOR,[cid],'Vysvětlení významu pro správce systémů.',NOW))
        self.assertEqual(a['service'],'security')
        self.assertIn('nikoli datum zveřejnění',a['body'])
    def test_digest_invalid_source_atomic(self):
        start,end=self.o.digest_period(NOW)
        self.o.ingest('github',[('github','bad','Title','https://example.invalid/',start)],NOW)
        cid=self.o.digest_items('github',NOW)[0]['id']
        with self.assertRaises(ValueError):self.o.digest_create('github',AUTHOR,[cid],'České vysvětlení významu pro komunitu.',NOW)
        self.assertEqual(self.ed.list(['brief']),[])
        self.assertEqual(self.o.db.execute('SELECT COUNT(*) FROM observatory_digests').fetchone()[0],0)

    def test_digest_revision_keeps_source_selection(self):
        cid=self.digest_seed()
        aid=self.o.digest_create('github',AUTHOR,[cid],'České vysvětlení významu pro komunitu.',NOW)
        self.ed.review(aid,REVIEWER,False,'Doplň kontext',now=NOW)
        with self.assertRaises(ValueError):self.ed.revise(aid,AUTHOR,'Nové české vysvětlení pro komunitu.',source='https://example.org/',expected_revision=1)
        old=self.ed.get(aid)
        new=self.ed.revise(aid,AUTHOR,'Nové české vysvětlení pro komunitu.',expected_revision=1)
        self.assertEqual(new['title'],old['title'])
        self.assertEqual(new['body'].split('**Výběr',1)[1],old['body'].split('**Výběr',1)[1])
        self.assertEqual(new['status'],'pending')
        self.assertEqual(self.o.db.execute('SELECT article_id FROM observatory_digests').fetchone()[0],aid)
