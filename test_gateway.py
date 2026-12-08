import unittest,asyncio
from datetime import datetime,timezone
from unittest.mock import AsyncMock,MagicMock,patch
from gateway import config,origin,interpret,Gateway,Endpoint,Result,fetch,GITHUB,FRESH,diagnostic
NOW=1800000000
STAMP=datetime.fromtimestamp(NOW,timezone.utc).isoformat()
def health():
    return {'status':'ok','service':'cyris-api','version':'2.6.0','timestamp':STAMP,'uptime':10}
def ready():
    return {'status':'ok','timestamp':STAMP,'dependencies':{k:{'status':'up','error':'secret'} for k in ('postgres','redis','typesense','storage','mail')},'runtime':{'private':'secret'}}
def intranet():
    return {'status':'ok','service':'cylab-portal','database':'connected','timestamp':STAMP}
class GatewayTests(unittest.TestCase):
    def test_disabled_default(self):
        self.assertTrue(all(not v.url and not v.invalid for v in config({}).values()))
    def test_fixed_paths(self):
        c=config({'POLYGON_CYRIS_ORIGIN':'https://cyris.example:8443/','POLYGON_INTRANET_ORIGIN':'https://intranet.example','POLYGON_GITHUB_RELEASE':'1'})
        self.assertEqual(c['cyris'].url,'https://cyris.example:8443/health')
        self.assertEqual(c['readiness'].url,'https://cyris.example:8443/health/ready')
        self.assertEqual(c['intranet'].url,'https://intranet.example/api/health')
        self.assertEqual(c['release'].url,GITHUB)
    def test_invalid_release_flag_is_not_silently_disabled(self):
        for value in ('true','yes','2',''):
            with self.subTest(value=value):
                endpoint=config({'POLYGON_GITHUB_RELEASE':value})['release']
                self.assertTrue(endpoint.invalid);self.assertIsNone(endpoint.url)
        self.assertFalse(config({'POLYGON_GITHUB_RELEASE':'0'})['release'].invalid)
    def test_no_arbitrary_url(self):
        for v in ('http://host','https://user:pw@host','https://host/path','https://host?secret=x','https://host#fragment','https://host:99999','https://host\\bad','https://ho%73t','https://host\n'):
            with self.subTest(v=v):
                self.assertTrue(config({'POLYGON_CYRIS_ORIGIN':v})['cyris'].invalid)
    def test_real_contract_liveness(self):
        self.assertEqual(interpret('cyris',200,health(),NOW),('ok',(('Běžící verze','2.6.0'),)))
        p=health();p['service']='other'
        with self.assertRaises(ValueError):interpret('cyris',200,p,NOW)
    def test_readiness_redacts_runtime_and_errors(self):
        state,detail=interpret('readiness',200,ready(),NOW)
        self.assertEqual(state,'ok');self.assertEqual(len(detail),5)
        self.assertNotIn('secret',str(detail))
    def test_readiness_required_dependency_down(self):
        p=ready();p['dependencies']['redis']['status']='down';p['status']='down'
        self.assertEqual(interpret('readiness',503,p,NOW)[0],'down')
        with self.assertRaises(ValueError):interpret('readiness',200,p,NOW)
    def test_optional_mail_not_core_failure(self):
        p=ready();p['dependencies']['mail']['status']='down'
        self.assertEqual(interpret('readiness',200,p,NOW)[0],'optional_degraded')
        p['dependencies']['redis']['status']='down';p['status']='down'
        self.assertEqual(interpret('readiness',503,p,NOW)[0],'down')
    def test_missing_dependency_rejected(self):
        p=ready();del p['dependencies']['storage']
        with self.assertRaises(ValueError):interpret('readiness',200,p,NOW)
    def test_intranet_down_and_no_error_leak(self):
        p=intranet();p.update(status='degraded',database='disconnected',error='password=secret')
        self.assertEqual(interpret('intranet',503,p,NOW),('degraded',(('Databáze','disconnected'),)))
    def test_source_time_freshness(self):
        for delta in (-301,61):
            p=health();p['timestamp']=datetime.fromtimestamp(NOW+delta,timezone.utc).isoformat()
            with self.assertRaises(ValueError):interpret('cyris',200,p,NOW)
    def test_release_separate_from_running_version(self):
        p={'draft':False,'prerelease':False,'tag_name':'v2.7.0','published_at':'2025-01-01T00:00:00Z','body':'secret'}
        state,detail=interpret('release',200,p,NOW)
        self.assertEqual(state,'verified');self.assertEqual(detail[0],('Verze vydání','v2.7.0'))
        self.assertNotIn('secret',str(detail))
        p['prerelease']=True
        with self.assertRaises(ValueError):interpret('release',200,p,NOW)
    def test_version_injection_rejected(self):
        p=health();p['version']='@everyone https://example.org'
        with self.assertRaises(ValueError):interpret('cyris',200,p,NOW)

class GatewayAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_and_invalid_no_network(self):
        transport=AsyncMock()
        g=Gateway(config({'POLYGON_CYRIS_ORIGIN':'http://wrong'}),transport,lambda:NOW)
        await g.collect();transport.assert_not_awaited()
        self.assertEqual(g.report()['cyris'].state,'configuration')
        self.assertEqual(g.report()['intranet'].state,'disabled')
    async def test_invalid_release_flag_never_requests_network(self):
        transport=AsyncMock()
        g=Gateway(config({'POLYGON_GITHUB_RELEASE':'yes'}),transport,lambda:NOW)
        await g.collect();transport.assert_not_awaited()
        self.assertEqual(g.report()['release'].state,'configuration')
    async def test_cache_staleness_and_failure_not_false_ok(self):
        now=[NOW];transport=AsyncMock(return_value=(200,health()))
        g=Gateway({'cyris':Endpoint('https://cyris.example/health')},transport,lambda:now[0])
        self.assertEqual(g.report()['cyris'].state,'pending')
        await g.collect();self.assertEqual(g.report()['cyris'].state,'ok')
        now[0]+=FRESH+1
        self.assertEqual(g.report()['cyris'].state,'stale')
        self.assertEqual(g.report()['cyris'].detail,())
        transport.side_effect=asyncio.TimeoutError()
        await g.collect();r=g.report()['cyris']
        self.assertEqual(r.state,'unavailable');self.assertEqual(r.last_verified,NOW)
    async def test_failure_isolation(self):
        async def transport(url):
            if url.endswith('/health/ready'):raise ValueError('bad')
            return 200,health()
        g=Gateway({'cyris':Endpoint('https://host/health'),'readiness':Endpoint('https://host/health/ready')},transport,lambda:NOW)
        await g.collect()
        self.assertEqual(g.report()['cyris'].state,'ok')
        self.assertEqual(g.report()['readiness'].state,'unavailable')
    async def test_overlapping_collect_skipped(self):
        started=asyncio.Event();finish=asyncio.Event()
        async def transport(url):
            started.set();await finish.wait();return 200,health()
        call=AsyncMock(side_effect=transport)
        g=Gateway({'cyris':Endpoint('https://host/health')},call,lambda:NOW)
        task=asyncio.create_task(g.collect());await started.wait()
        await g.collect();finish.set();await task
        call.assert_awaited_once()
    def mock_session(self,status=200,headers=None,chunks=(),length=None):
        response=MagicMock(status=status,headers=headers or {},content_type='application/json',content_length=length)
        async def stream(size):
            for chunk in chunks:yield chunk
        response.content.iter_chunked=stream
        request=MagicMock();request.__aenter__.return_value=response
        session=MagicMock();session.get.return_value=request
        context=MagicMock();context.__aenter__.return_value=session
        return context,session
    async def test_transport_refuses_redirect(self):
        context,session=self.mock_session(status=302)
        with patch('gateway.aiohttp.ClientSession',return_value=context) as constructor:
            with self.assertRaises(ValueError):await fetch('https://host/health')
            self.assertFalse(constructor.call_args.kwargs['trust_env'])
            session.get.assert_called_once_with('https://host/health',allow_redirects=False)
    async def test_transport_rejects_compression_and_oversize(self):
        for kwargs in ({'headers':{'Content-Encoding':'gzip'}},{'length':300000},{'chunks':[b'x'*300000]}):
            context,_=self.mock_session(**kwargs)
            with patch('gateway.aiohttp.ClientSession',return_value=context):
                with self.assertRaises(ValueError):await fetch('https://host/health')
    async def test_transport_valid_json(self):
        context,_=self.mock_session(chunks=[b'{"status":',b'"ok"}'])
        with patch('gateway.aiohttp.ClientSession',return_value=context):
            self.assertEqual(await fetch('https://host/health'),(200,{'status':'ok'}))

    async def test_real_cylab_503_without_timestamp(self):
        p={'status':'degraded','service':'cylab-portal','database':'disconnected','error':'PRIVATE_PASSWORD'}
        self.assertEqual(interpret('intranet',503,p,NOW),('degraded_untimestamped',(('Databáze','disconnected'),)))
        g=Gateway({'intranet':Endpoint('https://host/api/health')},AsyncMock(return_value=(503,p)),lambda:NOW)
        await g.collect();r=g.report()['intranet']
        self.assertEqual(r.state,'degraded_untimestamped');self.assertIsNone(r.source_timestamp)
        self.assertNotIn('PRIVATE_PASSWORD',str(r))
        for bad in (dict(p,timestamp=None),dict(p,service='other'),dict(p,status='ok')):
            with self.assertRaises(ValueError):interpret('intranet',503,bad,NOW)
        ok=intranet();del ok['timestamp']
        with self.assertRaises(ValueError):interpret('intranet',200,ok,NOW)
    async def test_source_age_does_not_get_extended_by_collection_time(self):
        now=[NOW];p=health();p['timestamp']=datetime.fromtimestamp(NOW-299,timezone.utc).isoformat()
        g=Gateway({'cyris':Endpoint('https://host/health')},AsyncMock(return_value=(200,p)),lambda:now[0])
        await g.collect()
        self.assertEqual(g.report()['cyris'].source_timestamp,NOW-299)
        now[0]+=FRESH-298
        self.assertEqual(g.report()['cyris'].state,'stale')
    async def test_offline_diagnostic_disabled_not_success_and_no_network(self):
        transport=AsyncMock()
        report,code=await diagnostic({},transport,lambda:NOW)
        transport.assert_not_awaited();self.assertEqual(code,1)
        self.assertFalse(report['all_configured_checks_ok']);self.assertFalse(report['discord_connected'])
        self.assertTrue(all(x['state']=='disabled' for x in report['checks'].values()))
    async def test_diagnostic_real_contracts_and_redaction(self):
        async def transport(url):
            if url.endswith('/health/ready'):return 200,ready()
            if url.endswith('/api/health'):return 200,intranet()
            return 200,health()
        env={'POLYGON_CYRIS_ORIGIN':'https://private-host.example','POLYGON_INTRANET_ORIGIN':'https://private-cylab.example','DISCORD_TOKEN':'PRIVATE_TOKEN'}
        report,code=await diagnostic(env,transport,lambda:NOW)
        self.assertEqual(code,0);self.assertTrue(report['all_configured_checks_ok'])
        self.assertNotIn('private-host',str(report));self.assertNotIn('PRIVATE_TOKEN',str(report));self.assertNotIn('secret',str(report))
        self.assertEqual(report['checks']['cyris']['source_timestamp'],NOW)
        report,code=await diagnostic(dict(env,POLYGON_GITHUB_RELEASE='invalid'),transport,lambda:NOW)
        self.assertEqual(code,1);self.assertEqual(report['checks']['release']['state'],'configuration')
