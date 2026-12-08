"""Read-only, operator-configured infrastructure checks. No request URLs from Discord."""
import argparse,asyncio,json,logging,os,re,time
from dataclasses import dataclass
from datetime import datetime,timezone
from urllib.parse import urlsplit
import aiohttp

LOG=logging.getLogger('polygon.gateway')
MAX_BYTES=256*1024
FRESH=900
SOURCE_FRESH=300
REFRESH_COOLDOWN=60
GITHUB='https://api.github.com/repos/RandomUcet/CYRIS_v2/releases/latest'
LABELS={'cyris':'CYRIS API','readiness':'CYRIS readiness','intranet':'CYLAB intranet','release':'CYRIS · GitHub release'}
ADAPTER_BOUNDARIES={
    'cloudstack':{'name':'CYLAB / CloudStack','state':'disabled_missing_contract','detail':'bez ověřeného adaptéru a read-only API kontraktu.'},
    'czechcybertron_events':{'name':'CzechCybertron / akce','state':'disabled_missing_contract','detail':'bez ověřeného adaptéru (cybertron-defcon je IP-omezený DEFCON panel, nikoli veřejné API kalendáře akcí).'},
    'cylab_ctf':{'name':'CYLAB / CTF','state':'disabled_missing_contract','detail':'vyžaduje přihlášenou relaci (RBAC) bez servisního read-only endpointu.'},
}
DEPENDENCIES=('postgres','redis','typesense','storage')
VERSION=re.compile(r'v?[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.-]{1,60})?')

@dataclass(frozen=True)
class Endpoint:
    url:str|None
    invalid:bool=False

@dataclass(frozen=True)
class Result:
    state:str
    checked:int
    detail:tuple=()
    last_verified:int|None=None
    source_timestamp:int|None=None

def origin(value):
    if not value:return None
    if not isinstance(value,str) or len(value)>300 or any(c.isspace() or ord(c)<32 or c in '\\%' for c in value):raise ValueError('Invalid origin')
    u=urlsplit(value)
    if u.scheme!='https' or not u.hostname or u.username is not None or u.password is not None or u.path not in ('','/') or u.query or u.fragment:
        raise ValueError('HTTPS origin required')
    if not re.fullmatch(r'[A-Za-z0-9.-]+',u.hostname) or u.hostname.startswith('.') or u.hostname.endswith('.'):
        raise ValueError('Invalid hostname')
    if u.port is not None and not 1<=u.port<=65535:raise ValueError('Invalid port')
    return 'https://'+u.netloc

def config(env):
    result={}
    for variable,paths in [
        ('POLYGON_CYRIS_ORIGIN',{'cyris':'/health','readiness':'/health/ready'}),
        ('POLYGON_INTRANET_ORIGIN',{'intranet':'/api/health'})]:
        try:
            root=origin(env.get(variable))
            for name,path in paths.items():result[name]=Endpoint(root+path if root else None)
        except ValueError:
            for name in paths:result[name]=Endpoint(None,True)
    release_flag=env.get('POLYGON_GITHUB_RELEASE','0')
    result['release']=Endpoint(GITHUB if release_flag=='1' else None,release_flag not in ('0','1'))
    return result

async def fetch(url):
    # URL is from a trusted process environment or fixed public release endpoint.
    # No credentials, proxies, redirects, cookies or unbounded response.
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12,connect=5,sock_read=5),trust_env=False,
          auto_decompress=False,cookie_jar=aiohttp.DummyCookieJar(),headers={'Accept':'application/json','Accept-Encoding':'identity','Cache-Control':'no-cache','User-Agent':'Polygon-Gateway/3.0'}) as session:
        async with session.get(url,allow_redirects=False) as response:
            if response.status not in (200,503):raise ValueError('Unexpected HTTP status')
            if response.headers.get('Content-Encoding','identity').lower()!='identity' or response.content_type!='application/json':
                raise ValueError('Unexpected representation')
            if response.content_length is not None and response.content_length>MAX_BYTES:raise ValueError('Response too large')
            data=bytearray()
            async for chunk in response.content.iter_chunked(16384):
                data.extend(chunk)
                if len(data)>MAX_BYTES:raise ValueError('Response too large')
            return response.status,json.loads(data)

def stamp(value):
    if not isinstance(value,str) or len(value)>40:raise ValueError('Invalid timestamp')
    d=datetime.fromisoformat(value.replace('Z','+00:00'))
    if d.tzinfo is None:raise ValueError('Timezone required')
    return int(d.timestamp())

def version(value):
    if not isinstance(value,str) or not VERSION.fullmatch(value):raise ValueError('Invalid version')
    return value

def interpret(key,http,payload,now):
    if not isinstance(payload,dict):raise ValueError('Invalid response')
    if key=='release':
        if http!=200 or payload.get('draft') is not False or payload.get('prerelease') is not False:raise ValueError('Unexpected release')
        published=stamp(payload.get('published_at'))
        if published>now+60:raise ValueError('Future release')
        return 'verified',(('Verze vydání',version(payload.get('tag_name'))),('Publikováno',published))
    # The current CYLAB 503 contract deliberately lacks a timestamp.
    # Record the observed failure separately, not as fresh source telemetry.
    if key=='intranet' and http==503 and payload.get('service')=='cylab-portal' and payload.get('status')=='degraded' and payload.get('database')=='disconnected' and 'timestamp' not in payload:
        return 'degraded_untimestamped',(('Databáze','disconnected'),)
    source_time=stamp(payload.get('timestamp'))
    if source_time>now+60 or now-source_time>SOURCE_FRESH:raise ValueError('Stale or future response')
    status=payload.get('status')
    if key=='cyris':
        if http!=200 or status!='ok' or payload.get('service')!='cyris-api':raise ValueError('Unexpected liveness response')
        return 'ok',(('Běžící verze',version(payload.get('version'))),)
    if key=='readiness':
        dependencies=payload.get('dependencies')
        if not isinstance(dependencies,dict):raise ValueError('Missing dependencies')
        rows=[]
        for name in DEPENDENCIES+('mail',):
            if name=='mail' and name not in dependencies:continue
            value=dependencies.get(name)
            if not isinstance(value,dict) or value.get('status') not in ('up','down'):raise ValueError('Invalid dependency status')
            rows.append((name,value['status']))
        healthy=all(v=='up' for k,v in rows if k in DEPENDENCIES)
        if (http,status)!=( (200,'ok') if healthy else (503,'down')):raise ValueError('Inconsistent readiness')
        # The CYRIS API defines readiness from core dependencies only. An
        # optional mail failure is not a readiness outage, but must be visible.
        optional_down=any(k=='mail' and v=='down' for k,v in rows)
        return ('down' if not healthy else 'optional_degraded' if optional_down else 'ok'),tuple(rows)
    if key=='intranet':
        if payload.get('service')!='cylab-portal':raise ValueError('Unexpected service')
        if (http,status,payload.get('database'))==(200,'ok','connected'):return 'ok',(('Databáze','connected'),)
        if (http,status,payload.get('database'))==(503,'degraded','disconnected'):return 'degraded',(('Databáze','disconnected'),)
    raise ValueError('Unrecognized response')

class Gateway:
    def __init__(self,endpoints,transport=fetch,clock=time.time):
        self.endpoints,self.transport,self.clock=endpoints,transport,clock
        self.results={};self.lock=asyncio.Lock();self.last_manual_refresh=0
    def can_manual_refresh(self):
        return int(self.clock())-self.last_manual_refresh>=REFRESH_COOLDOWN
    async def refresh_now(self):
        if not self.can_manual_refresh():return False
        self.last_manual_refresh=int(self.clock())
        await self.collect()
        return True
    async def probe(self,key,endpoint):
        if not endpoint.url:return
        old=self.results.get(key)
        try:
            status,payload=await asyncio.wait_for(self.transport(endpoint.url),timeout=15)
            now=int(self.clock())
            state,detail=interpret(key,status,payload,now)
            source=stamp(payload['timestamp']) if key!='release' and 'timestamp' in payload else None
            self.results[key]=Result(state,now,detail,now,source)
        except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError,OverflowError,OSError,RecursionError) as exc:
            # Never log endpoint URLs, credentials, or response bodies.
            LOG.warning('Gateway probe unavailable for %s: %s',key,type(exc).__name__)
            self.results[key]=Result('unavailable',int(self.clock()),(),old.last_verified if old else None)
    async def collect(self):
        if self.lock.locked():return
        async with self.lock:
            await asyncio.gather(*(self.probe(k,v) for k,v in self.endpoints.items() if v.url))
    def report(self):
        now=int(self.clock())
        result={}
        for key,endpoint in self.endpoints.items():
            r=self.results.get(key)
            if endpoint.invalid:result[key]=Result('configuration',0)
            elif not endpoint.url:result[key]=Result('disabled',0)
            elif not r:result[key]=Result('pending',0)
            elif now-r.checked>FRESH or now<r.checked or (r.source_timestamp is not None and (now-r.source_timestamp>FRESH or r.source_timestamp>now+60)):result[key]=Result('stale',r.checked,(),r.last_verified,r.source_timestamp)
            else:result[key]=r
        return result


async def diagnostic(env,transport=fetch,clock=time.time):
    """One bounded read-only check, no Discord client, storage or secret output."""
    service=Gateway(config(env),transport,clock)
    await service.collect()
    report=service.report()
    rows={}
    for key,r in report.items():
        rows[key]={'state':r.state,'checked_at':r.checked or None,
                   'source_timestamp':r.source_timestamp,'detail':dict(r.detail)}
    enabled=[r for r in report.values() if r.state!='disabled']
    # Unconfigured is not success; distinguish invalid/failed/degraded probes.
    success=bool(enabled) and all(r.state in ('ok','verified') for r in enabled)
    return {'format':1,'read_only':True,'discord_connected':False,
            'all_configured_checks_ok':success,'checks':rows,
            'unavailable_adapters':['cloudstack','czechcybertron_events','cylab_ctf']},0 if success else 1

def main():
    parser=argparse.ArgumentParser(description='Read-only Polygon Gateway diagnostics; trusted environment configuration only.')
    parser.parse_args()
    report,code=asyncio.run(diagnostic(os.environ))
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return code

if __name__=='__main__':raise SystemExit(main())
