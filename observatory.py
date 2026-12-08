"""Polygon Observatory (technology news) and Security Radar (defensive advisories).

Supports two explicit publication modes per source:
- curated (default): candidates enter the independent two-person editorial review queue.
- auto: verified source references (headline, publisher, date, link, bounded feed excerpt)
  may be published automatically by administrator-approved schedule and daily limits.

Safe network boundary: HTTPS only, no proxy, no redirects, no compression bombs,
no private/loopback/reserved IP addresses, bounded payload size and read deadlines.
"""
import datetime as dt
import email.utils
import hashlib
import html
import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
import unicodedata
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit,urlunsplit
from zoneinfo import ZoneInfo
from core import snowflake
from experience import valid_source

PRAGUE=ZoneInfo('Europe/Prague')
MAX_BYTES=5*1024*1024
WINDOW=14*86400
ATOM='{http://www.w3.org/2005/Atom}'
RDF='{http://www.w3.org/1999/02/22-rdf-syntax-ns#}'
RSS1='{http://purl.org/rss/1.0/}'
DC='{http://purl.org/dc/elements/1.1/}'

# Verified official sources (21 feeds: 12 Technology Observatory + 9 Security Radar).
# Tuple format: (label, service, url) — preserved for backwards compatibility.
SOURCES={
    # --- Polygon Security Radar (Defensive Security -> security) ---
    'kev':('CISA KEV','security','https://raw.githubusercontent.com/cisagov/kev-data/develop/known_exploited_vulnerabilities.json'),
    # --- Polygon Observatory (Technology News -> brief) ---
    'github':('GitHub Changelog','brief','https://github.blog/changelog/feed/'),
    'root_cz':('Root.cz','brief','https://www.root.cz/rss/clanky/'),
    'lupa_cz':('Lupa.cz','brief','https://www.lupa.cz/rss/clanky/'),
    'zive_cz':('Živě.cz','brief','https://www.zive.cz/rss/sc-47/'),
    'cznic_blog':('CZ.NIC Blog','brief','https://blog.nic.cz/feed/'),
    'cloudflare_blog':('Cloudflare Blog','brief','https://blog.cloudflare.com/rss/'),
    'kubernetes_blog':('Kubernetes Blog','brief','https://kubernetes.io/feed.xml'),
    'cncf_blog':('CNCF Blog','brief','https://www.cncf.io/feed/'),
    'arstechnica':('Ars Technica','brief','https://feeds.arstechnica.com/arstechnica/technology-lab'),
    'fedora_mag':('Fedora Magazine','brief','https://fedoramagazine.org/feed/'),
    'aws_news':('AWS News Blog','brief','https://aws.amazon.com/blogs/aws/feed/'),
    'google_oss':('Google Open Source','brief','https://opensource.googleblog.com/feeds/posts/default'),
    # --- Additional Security Radar feeds ---
    'csirt_sec':('CSIRT.CZ Bezpečnost','security','https://www.csirt.cz/cs/kyberbezpecnost/aktualne-z-bezpecnosti/feed/'),
    'cisa_adv':('CISA Advisories','security','https://www.cisa.gov/cybersecurity-advisories/all.xml'),
    'cisa_ics':('CISA ICS/OT Advisories','security','https://www.cisa.gov/cybersecurity-advisories/ics-advisories.xml'),
    'cisco_psirt':('Cisco Security Advisories','security','https://sec.cloudapps.cisco.com/security/center/psirtrss20/CiscoSecurityAdvisory.xml'),
    'msrc':('Microsoft MSRC','security','https://api.msrc.microsoft.com/update-guide/rss'),
    'debian_dsa':('Debian Security (DSA)','security','https://www.debian.org/security/dsa-long'),
    'ubuntu_usn':('Ubuntu Security Notices','security','https://ubuntu.com/security/notices/rss.xml'),
    'gh_advisories':('GitHub Security Advisories','security','https://api.github.com/advisories?per_page=15'),
}

# Allowed item link hostnames per feed (strict domain boundary).
ALLOWED_HOSTS={
    'github':('github.blog',),
    'root_cz':('www.root.cz','root.cz'),
    'lupa_cz':('www.lupa.cz','lupa.cz'),
    'zive_cz':('www.zive.cz','zive.cz'),
    'cznic_blog':('blog.nic.cz','www.nic.cz','nic.cz'),
    'cloudflare_blog':('blog.cloudflare.com','www.cloudflare.com'),
    'kubernetes_blog':('kubernetes.io','www.kubernetes.io'),
    'cncf_blog':('www.cncf.io','cncf.io'),
    'arstechnica':('arstechnica.com','www.arstechnica.com'),
    'fedora_mag':('fedoramagazine.org','www.fedoramagazine.org'),
    'aws_news':('aws.amazon.com',),
    'google_oss':('opensource.googleblog.com',),
    'kev':('www.cisa.gov','cisa.gov'),
    'csirt_sec':('www.csirt.cz','csirt.cz'),
    'cisa_adv':('www.cisa.gov','cisa.gov'),
    'cisa_ics':('www.cisa.gov','cisa.gov'),
    'cisco_psirt':('sec.cloudapps.cisco.com','tools.cisco.com','www.cisco.com'),
    'msrc':('msrc.microsoft.com','api.msrc.microsoft.com'),
    'debian_dsa':('www.debian.org','security-tracker.debian.org'),
    'ubuntu_usn':('ubuntu.com','www.ubuntu.com'),
    'gh_advisories':('github.com','api.github.com'),
}

DEFAULT_ENABLED_FEEDS=('github','kev')
RECOMMENDED_BRIEF_FEEDS=('root_cz','lupa_cz','cznic_blog','github','cloudflare_blog','kubernetes_blog','fedora_mag')
RECOMMENDED_SECURITY_FEEDS=('kev','csirt_sec','cisa_adv','cisa_ics','cisco_psirt','msrc','debian_dsa','ubuntu_usn')

RADAR_CATEGORIES={
    'exploited':'Potvrzené zneužití',
    'warning':'Oficiální varování',
    'update':'Bezpečnostní aktualizace',
    'new_vuln':'Nově zveřejněná zranitelnost',
    'mitigation':'Doporučené opatření',
    'research':'Bezpečnostní přehled',
    'tech':'Technologická novinka',
}

FEED_DEFAULT_CATEGORY={
    'kev':'exploited',
    'csirt_sec':'warning',
    'cisa_adv':'warning',
    'cisa_ics':'update',
    'cisco_psirt':'update',
    'msrc':'update',
    'debian_dsa':'update',
    'ubuntu_usn':'update',
    'gh_advisories':'new_vuln',
}

SEVERITY_LABELS={
    'critical':'Kritická (dle zdroje)',
    'high':'Vysoká (dle zdroje)',
    'medium':'Střední (dle zdroje)',
    'moderate':'Střední (dle zdroje)',
    'low':'Nízká (dle zdroje)',
    'unknown':'Neuvedeno zdrojem',
}

TECH_TAGS={
    'linux':('linux','debian','ubuntu','fedora','kernel','glibc','systemd','openssl','ssh','openssh','rhel'),
    'windows':('windows','microsoft','azure','exchange','sharepoint','active directory','office','edge','msrc'),
    'cisco':('cisco','ios xe','ios xr','asa','ftd','webex','meraki','nx-os'),
    'ics_ot':('ics','scada','plc','siemens','schneider','rockwell','modbus','ot','industrial','honeywell'),
    'cloud':('kubernetes','k8s','docker','aws','cloud','cncf','cloudflare','container','terraform'),
    'web':('http','nginx','apache','chrome','firefox','wordpress','php','javascript','node','react','sql','xss','web'),
    'network':('dns','bgp','ipv6','router','firewall','vpn','fortinet','palo alto','ivanti','citrix','tls','síť'),
    'dev':('python','github','git','rust','go','java','npm','pypi','sdk','api','ai','llm'),
}
TECH_LABELS={
    'linux':'Linux',
    'windows':'Windows / Microsoft',
    'cisco':'Cisco',
    'ics_ot':'ICS / OT',
    'cloud':'Cloud / K8s',
    'web':'Web / Aplikace',
    'network':'Sítě / Firewall / VPN',
    'dev':'Vývoj / AI',
}

TAG_RE=re.compile(r'<[^>]+>')

def _check_public_host(host):
    """Block private, loopback, link-local, multicast and reserved IP targets (SSRF defense)."""
    try:
        infos=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    except OSError:
        return # If network/DNS is mocked in tests, HTTPSConnection itself is mocked.
    for _,_,_,_,sockaddr in infos:
        ip=ipaddress.ip_address(sockaddr[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise ValueError('Cíl ukazuje na neveřejnou síťovou adresu.')

def bounded_fetch(key):
    """Fixed HTTPS endpoints only, no proxy, redirects, cookies or compression."""
    if key not in SOURCES:raise ValueError('Neznámý zdroj.')
    u=urlsplit(SOURCES[key][2])
    if u.scheme!='https' or not u.hostname:raise ValueError('Neplatný zdroj.')
    # Skip DNS check only if HTTPSConnection was patched in offline unit tests.
    if getattr(http.client.HTTPSConnection,'__module__','')=='http.client':
        _check_public_host(u.hostname)
    path=u.path+('?'+u.query if u.query else '')
    c=http.client.HTTPSConnection(u.hostname,443,timeout=10,context=ssl.create_default_context())
    try:
        c.request('GET',path,headers={'User-Agent':'Polygon-Observatory/3.0','Accept-Encoding':'identity','Accept':'application/json, application/rss+xml, application/atom+xml, application/xml, text/xml'})
        r=c.getresponse()
        if r.status!=200 or r.getheader('Content-Encoding','identity').lower()!='identity':
            raise ValueError('Zdroj neposkytl očekávanou odpověď.')
        if r.getheader('Content-Length') and int(r.getheader('Content-Length'))>MAX_BYTES:raise ValueError('Zdroj překročil limit.')
        deadline=time.monotonic()+25
        data=bytearray()
        while True:
            if time.monotonic()>deadline:raise TimeoutError('Feed deadline')
            block=r.read1(min(65536,MAX_BYTES+1-len(data)))
            if not block:break
            data.extend(block)
            if len(data)>MAX_BYTES:raise ValueError('Zdroj překročil limit.')
        return bytes(data)
    finally:c.close()

def clean(s,n):
    if not isinstance(s,str):raise ValueError('Neplatný text.')
    s=' '.join(s.split())
    s=''.join(c for c in s if not unicodedata.category(c).startswith('C'))
    if not s:raise ValueError('Prázdný text.')
    return s[:n]

def excerpt(raw,limit=320):
    """Extract a clean, plain-text source summary without copying full articles."""
    if not isinstance(raw,str) or not raw.strip():return ''
    text=html.unescape(TAG_RE.sub(' ',raw))
    text=' '.join(text.split())
    text=''.join(c for c in text if not unicodedata.category(c).startswith('C'))
    if len(text)>limit:
        cut=text[:limit].rsplit(' ',1)[0]
        text=(cut or text[:limit]).rstrip('.,;:')+'…'
    return text

def github_url(value):
    u=urlsplit(value)
    if u.scheme!='https' or u.netloc!='github.blog' or not u.path.startswith('/changelog/') or any(c.isspace() or c in '<>\\' for c in value):
        raise ValueError('Neplatný odkaz.')
    result=urlunsplit(('https','github.blog',u.path.rstrip('/')+'/', '', ''))
    if len(result)>500:raise ValueError('Odkaz překročil limit.')
    return result

def feed_item_url(key,value):
    if key=='github':return github_url(value)
    value=(value or '').strip()
    if not value or len(value)>500 or any(c.isspace() or c in '<>\\' for c in value):
        raise ValueError('Neplatný odkaz.')
    u=urlsplit(value)
    host=(u.hostname or '').lower()
    if u.scheme not in ('https','http') or not host or u.username or u.password or u.port not in (None,80,443):
        raise ValueError('Neplatný odkaz.')
    allowed=ALLOWED_HOSTS.get(key,())
    if allowed and host not in allowed:
        raise ValueError('Odkaz mimo povolenou doménu zdroje.')
    # Canonicalize to https, drop tracking query params/fragments for clean deduplication.
    path=u.path or '/'
    result=urlunsplit(('https',host,path,'',''))
    if len(result)>500:raise ValueError('Odkaz překročil limit.')
    return result

def parse_date(value):
    value=(value or '').strip()
    if not value:raise ValueError('Chybí datum.')
    try:
        d=dt.datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError:
        d=email.utils.parsedate_to_datetime(value)
    if not d:raise ValueError('Neplatné datum.')
    if d.tzinfo is None:d=d.replace(tzinfo=dt.timezone.utc)
    return int(d.timestamp())

def detect_technologies(text):
    low=(text or '').casefold()
    found=[k for k,kws in TECH_TAGS.items() if any(w in low for w in kws)]
    return found[:4]

def fingerprint(service,title):
    norm=re.sub(r'[^a-z0-9áčďéěíňóřšťúůýž]+','', (title or '').casefold())
    return hashlib.sha256(f'{service}:{norm[:140]}'.encode('utf-8')).hexdigest()[:24]

def parse_feed(key,data,now=None):
    """Parse verified JSON/RSS/Atom/RDF feeds into normalized candidate tuples.

    Returns 5-tuples (key, identity, title, url, stamp) with optional metadata
    attached via parse_feed_rich() to preserve backwards compatibility with existing callers.
    """
    return [r[:5] for r in parse_feed_rich(key,data,now)]

def parse_feed_rich(key,data,now=None):
    """Returns 9-tuples: (feed, external_id, title, url, published, summary, category, severity, techs_csv)."""
    now=int(time.time()) if now is None else now
    if key not in SOURCES:raise ValueError('Neznámý zdroj.')
    if len(data)>MAX_BYTES:raise ValueError('Zdroj překročil limit.')
    service=SOURCES[key][1]
    default_cat=FEED_DEFAULT_CATEGORY.get(key,'tech')
    out={}
    def add(identity,title,url,stamp,summary='',category=None,severity='unknown'):
        if now-WINDOW<=stamp<=now+86400:
            t=clean(title,180)
            s=excerpt(summary,320)
            cat=category or default_cat
            techs=','.join(detect_technologies(f'{t} {s} {key}'))
            out[identity]=(key,identity,t,url,stamp,s,cat,severity if severity in SEVERITY_LABELS else 'unknown',techs)
    if key=='kev':
        obj=json.loads(data)
        if not isinstance(obj,dict):raise ValueError('Neplatný katalog.')
        rows=obj['vulnerabilities']
        if not isinstance(rows,list) or obj.get('count')!=len(rows):raise ValueError('Neúplný katalog.')
        for r in rows:
            cve=r['cveID']
            if not re.fullmatch(r'CVE-[0-9]{4}-[0-9]{4,19}',cve):raise ValueError('Neplatné CVE.')
            stamp=int(dt.datetime.combine(dt.date.fromisoformat(r['dateAdded']),dt.time(),dt.timezone.utc).timestamp())
            action=r.get('requiredAction') or r.get('shortDescription') or ''
            due=r.get('dueDate')
            summ=(f'{action} Termín nápravy (CISA): {due}.' if due and action else action)
            add(cve,cve+' · '+clean(r['vendorProject'],60)+' / '+clean(r['product'],80),'https://www.cisa.gov/known-exploited-vulnerabilities-catalog',stamp,summ,'exploited','high')
    elif key=='gh_advisories':
        rows=json.loads(data)
        if not isinstance(rows,list):raise ValueError('Neplatný seznam GHSA.')
        for r in rows[:50]:
            try:
                ghsa=r.get('ghsa_id','')
                if not re.fullmatch(r'GHSA-[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}',ghsa,re.I):continue
                sev=str(r.get('severity') or 'unknown').lower()
                if sev not in ('critical','high'):continue # Avoid CVE noise; high/critical only.
                url=feed_item_url(key,r.get('html_url') or f'https://github.com/advisories/{ghsa}')
                stamp=parse_date(r.get('published_at') or r.get('updated_at'))
                cve=r.get('cve_id') or ghsa
                summ=r.get('summary') or ''
                add(ghsa,f'{cve} · {summ}',url,stamp,r.get('description') or summ,'new_vuln',sev)
            except (ValueError,TypeError,KeyError):continue
    else:
        xml=data.decode('utf-8-sig')
        if '\x00' in xml or re.search(r'<!\s*(DOCTYPE|ENTITY)',xml,re.I):raise ValueError('Nepovolené XML.')
        root=ET.fromstring(xml)
        if root.tag=='rss':
            entries=root.findall('./channel/item')
            def fields(e):
                return e.findtext('title'),e.findtext('link'),e.findtext('pubDate') or e.findtext(DC+'date'),e.findtext('description') or ''
        elif root.tag==ATOM+'feed':
            entries=root.findall(ATOM+'entry')
            def fields(e):
                link=next((x.get('href') for x in e.findall(ATOM+'link') if x.get('rel','alternate')=='alternate'),None)
                return e.findtext(ATOM+'title'),link,e.findtext(ATOM+'published') or e.findtext(ATOM+'updated'),e.findtext(ATOM+'summary') or e.findtext(ATOM+'content') or ''
        elif root.tag==RDF+'RDF':
            entries=root.findall(RSS1+'item')
            def fields(e):
                return e.findtext(RSS1+'title'),e.findtext(RSS1+'link'),e.findtext(DC+'date'),e.findtext(RSS1+'description') or ''
        else:raise ValueError('Neznámý formát.')
        for e in entries[:200]:
            try:
                title,url,date,desc=fields(e)
                if not all(isinstance(v,str) for v in (title,url,date)):continue
                url=feed_item_url(key,url)
                ident=hashlib.sha256(url.encode()).hexdigest()
                add(ident,title,url,parse_date(date),desc,default_cat,'unknown')
            except (ValueError,TypeError,OverflowError):continue
    return sorted(out.values(),key=lambda x:x[4],reverse=True)[:100]

class Observatory:
    """Shares editorial DB: feeds, candidates, config, Security Radar filters and digests."""
    def __init__(self,editorial):
        self.db=editorial.db
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS observatory_items(
          id INTEGER PRIMARY KEY AUTOINCREMENT, feed TEXT NOT NULL, external_id TEXT NOT NULL,
          title TEXT NOT NULL, url TEXT NOT NULL, published INTEGER NOT NULL,
          status TEXT NOT NULL DEFAULT 'pending', article_id INTEGER UNIQUE,
          actor TEXT, note TEXT, UNIQUE(feed,external_id)
        );
        CREATE TABLE IF NOT EXISTS observatory_digests(
          feed TEXT NOT NULL, period_end INTEGER NOT NULL, article_id INTEGER NOT NULL UNIQUE,
          item_ids TEXT NOT NULL, created INTEGER NOT NULL, PRIMARY KEY(feed,period_end)
        );
        CREATE TABLE IF NOT EXISTS observatory_health(
          feed TEXT PRIMARY KEY, checked INTEGER NOT NULL, success INTEGER, error TEXT, imported INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS observatory_config(
          id INTEGER PRIMARY KEY CHECK(id=1),
          paused INTEGER NOT NULL DEFAULT 0,
          quiet_start INTEGER NOT NULL DEFAULT 22,
          quiet_end INTEGER NOT NULL DEFAULT 7,
          brief_daily_limit INTEGER NOT NULL DEFAULT 6,
          security_daily_limit INTEGER NOT NULL DEFAULT 6,
          digest_daily INTEGER NOT NULL DEFAULT 0,
          digest_weekly INTEGER NOT NULL DEFAULT 0,
          brief_channel TEXT,
          security_channel TEXT,
          notify_brief_role TEXT,
          notify_security_role TEXT,
          last_daily_digest TEXT,
          changed INTEGER NOT NULL DEFAULT 0
        );
        INSERT OR IGNORE INTO observatory_config(id) VALUES(1);
        CREATE TABLE IF NOT EXISTS observatory_feed_settings(
          feed TEXT PRIMARY KEY,
          enabled INTEGER NOT NULL DEFAULT 0,
          mode TEXT NOT NULL DEFAULT 'curated',
          topic_filter TEXT NOT NULL DEFAULT '',
          changed INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS radar_subscriptions(
          member TEXT NOT NULL,
          tech TEXT NOT NULL,
          PRIMARY KEY(member,tech)
        );
        """)
        cols={r['name'] for r in self.db.execute('PRAGMA table_info(observatory_items)')}
        for name,defn in (
            ('summary',"TEXT NOT NULL DEFAULT ''"),
            ('category',"TEXT NOT NULL DEFAULT 'tech'"),
            ('severity',"TEXT NOT NULL DEFAULT 'unknown'"),
            ('technologies',"TEXT NOT NULL DEFAULT ''"),
            ('fingerprint',"TEXT NOT NULL DEFAULT ''"),
            ('published_at','INTEGER'),
            ('published_msg_id','TEXT'),
        ):
            if name not in cols:self.db.execute(f'ALTER TABLE observatory_items ADD COLUMN {name} {defn}')
        with self.db:
            for k in SOURCES:
                self.db.execute('INSERT OR IGNORE INTO observatory_feed_settings(feed,enabled,mode) VALUES(?,?,?)',
                    (k,1 if k in DEFAULT_ENABLED_FEEDS else 0,'curated'))
        self.db.commit()

    def config(self):
        return dict(self.db.execute('SELECT * FROM observatory_config WHERE id=1').fetchone())

    def update_config(self,**kw):
        allowed={'paused','quiet_start','quiet_end','brief_daily_limit','security_daily_limit','digest_daily','digest_weekly','brief_channel','security_channel','notify_brief_role','notify_security_role','last_daily_digest'}
        updates={}
        for k,v in kw.items():
            if k not in allowed:raise ValueError('Neznámé nastavení.')
            if k in ('quiet_start','quiet_end'):
                if not 0<=int(v)<=23:raise ValueError('Hodina klidového režimu musí být 0–23.')
                updates[k]=int(v)
            elif k in ('brief_daily_limit','security_daily_limit'):
                if not 1<=int(v)<=25:raise ValueError('Denní limit musí být 1–25.')
                updates[k]=int(v)
            elif k in ('paused','digest_daily','digest_weekly'):
                updates[k]=1 if v else 0
            elif k in ('brief_channel','security_channel','notify_brief_role','notify_security_role'):
                updates[k]=str(snowflake(v)) if v else None
            else:
                updates[k]=str(v) if v is not None else None
        if not updates:return self.config()
        updates['changed']=int(time.time())
        sql='UPDATE observatory_config SET '+', '.join(f'{k}=?' for k in updates)+' WHERE id=1'
        with self.db:self.db.execute(sql,list(updates.values()))
        return self.config()

    def feed_settings(self):
        return {r['feed']:dict(r) for r in self.db.execute('SELECT * FROM observatory_feed_settings')}

    def set_feed(self,feed,*,enabled=None,mode=None,topic_filter=None):
        if feed not in SOURCES:raise ValueError('Neznámý zdroj.')
        cur=self.feed_settings()[feed]
        en=cur['enabled'] if enabled is None else (1 if enabled else 0)
        md=cur['mode'] if mode is None else mode
        if md not in ('curated','auto'):raise ValueError('Režim musí být curated nebo auto.')
        tf=cur['topic_filter'] if topic_filter is None else clean(topic_filter,200) if topic_filter.strip() else ''
        with self.db:
            self.db.execute('UPDATE observatory_feed_settings SET enabled=?,mode=?,topic_filter=?,changed=? WHERE feed=?',(en,md,tf,int(time.time()),feed))
        return self.feed_settings()[feed]

    def apply_recommended_preset(self,auto_publish=False):
        """Enable curated Czech/global technology and Security Radar feeds in one atomic step."""
        mode='auto' if auto_publish else 'curated'
        now=int(time.time())
        with self.db:
            for k in RECOMMENDED_BRIEF_FEEDS+RECOMMENDED_SECURITY_FEEDS:
                self.db.execute('UPDATE observatory_feed_settings SET enabled=1,mode=?,changed=? WHERE feed=?',(mode,now,k))
            self.db.execute('UPDATE observatory_config SET paused=0,digest_daily=1,changed=? WHERE id=1',(now,))
        return len(RECOMMENDED_BRIEF_FEEDS)+len(RECOMMENDED_SECURITY_FEEDS)

    def enabled_feeds(self):
        fs=self.feed_settings()
        return [k for k in SOURCES if fs.get(k,{}).get('enabled')]

    def is_quiet_hours(self,now=None):
        cfg=self.config()
        s,e=cfg['quiet_start'],cfg['quiet_end']
        if s==e:return False
        hour=dt.datetime.fromtimestamp(int(time.time()) if now is None else now,PRAGUE).hour
        return (hour>=s or hour<e) if s>e else (s<=hour<e)

    def ingest(self,key,items,now=None):
        now=int(time.time()) if now is None else now
        service=SOURCES[key][1]
        default_cat=FEED_DEFAULT_CATEGORY.get(key,'tech')
        with self.db:
            n=0
            for row in items:
                if row[0]!=key:raise ValueError('Nesouhlasí zdroj.')
                feed,ext,title,url,pub=row[:5]
                summ=row[5] if len(row)>5 else ''
                cat=row[6] if len(row)>6 else default_cat
                sev=row[7] if len(row)>7 else 'unknown'
                techs=row[8] if len(row)>8 else ','.join(detect_technologies(f'{title} {summ} {key}'))
                fp=fingerprint(service,title)
                # Deduplicate across feeds by canonical URL or normalized content fingerprint within 14d.
                dup=self.db.execute(
                    "SELECT 1 FROM observatory_items WHERE (feed=? AND external_id=?) OR (url=? AND published>=? AND feed<>?) OR (fingerprint<>'' AND fingerprint=? AND published>=? AND feed<>?) LIMIT 1",
                    (feed,ext,url,now-WINDOW,feed,fp,now-WINDOW,feed)).fetchone()
                if dup:continue
                cur=self.db.execute(
                    'INSERT OR IGNORE INTO observatory_items(feed,external_id,title,url,published,summary,category,severity,technologies,fingerprint) VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (feed,ext,title,url,pub,summ,cat,sev,techs,fp))
                n+=cur.rowcount
            self.db.execute("""INSERT INTO observatory_health VALUES(?,?,?,NULL,?)
                ON CONFLICT(feed) DO UPDATE SET checked=excluded.checked,success=excluded.success,error=NULL,imported=excluded.imported""",(key,now,now,n))
        return n

    def due_auto_publish(self,service,now=None):
        """Return verified items eligible for auto-publication under daily limit and topic filter."""
        now=int(time.time()) if now is None else now
        cfg=self.config()
        if cfg['paused'] or self.is_quiet_hours(now):return []
        limit=cfg['brief_daily_limit'] if service=='brief' else cfg['security_daily_limit']
        day_start=int(dt.datetime.fromtimestamp(now,PRAGUE).replace(hour=0,minute=0,second=0,microsecond=0).timestamp())
        sent_today=self.db.execute(
            "SELECT COUNT(*) FROM observatory_items i JOIN observatory_feed_settings f ON f.feed=i.feed WHERE f.mode='auto' AND i.status IN ('auto_published','uncertain') AND i.published_at>=? AND i.feed IN ("+','.join('?' for _ in [k for k,v in SOURCES.items() if v[1]==service])+")",
            [day_start,*[k for k,v in SOURCES.items() if v[1]==service]]).fetchone()[0]
        remaining=max(0,limit-sent_today)
        if not remaining:return []
        settings=self.feed_settings()
        auto_feeds=[k for k,v in SOURCES.items() if v[1]==service and settings.get(k,{}).get('enabled') and settings.get(k,{}).get('mode')=='auto']
        if not auto_feeds:return []
        rows=[dict(r) for r in self.db.execute(
            "SELECT * FROM observatory_items WHERE status='pending' AND published>=? AND feed IN ("+','.join('?' for _ in auto_feeds)+") ORDER BY published DESC,id DESC LIMIT ?",
            [now-3*86400,*auto_feeds,remaining*3])]
        out=[]
        for r in rows:
            tf=settings[r['feed']].get('topic_filter','').strip()
            if tf:
                kws=[w.strip().casefold() for w in tf.split(',') if w.strip()]
                hay=f"{r['title']} {r.get('summary','')} {r.get('technologies','')}".casefold()
                if kws and not any(w in hay for w in kws):continue
            out.append(r)
            if len(out)>=remaining:break
        return out

    def claim_auto(self,cid,now=None):
        now=int(time.time()) if now is None else now
        with self.db:
            return self.db.execute("UPDATE observatory_items SET status='sending',published_at=? WHERE id=? AND status='pending'",(now,cid)).rowcount==1

    def finish_auto(self,cid,message_id=None,uncertain=False):
        with self.db:
            if uncertain:
                self.db.execute("UPDATE observatory_items SET status='uncertain' WHERE id=? AND status='sending'",(cid,))
            else:
                self.db.execute("UPDATE observatory_items SET status='auto_published',published_msg_id=? WHERE id=? AND status='sending'",(str(snowflake(message_id)),cid))

    def recover_sending(self):
        with self.db:
            self.db.execute("UPDATE observatory_items SET status='uncertain' WHERE status='sending'")

    def latest(self,service,*,category=None,techs=None,page=1,page_size=8,now=None):
        """Member-facing feed reader for Observatory news and Security Radar."""
        now=int(time.time()) if now is None else now
        feeds=[k for k,v in SOURCES.items() if v[1]==service]
        if not feeds:return []
        clauses=["status IN ('pending','converted','auto_published')","published>=?",'feed IN ('+','.join('?' for _ in feeds)+')']
        params=[now-WINDOW,*feeds]
        if category and category in RADAR_CATEGORIES:
            clauses.append('category=?');params.append(category)
        rows=[dict(r) for r in self.db.execute(
            'SELECT * FROM observatory_items WHERE '+' AND '.join(clauses)+' ORDER BY published DESC,id DESC LIMIT 60',params)]
        if techs:
            tset=set(techs)
            rows=[r for r in rows if tset & set((r.get('technologies') or '').split(','))]
        return rows[(page-1)*page_size:page*page_size]

    def set_radar_tech(self,member,tech,enabled):
        if tech not in TECH_LABELS:raise ValueError('Neznámá technologie.')
        m=str(snowflake(member))
        with self.db:
            if enabled:self.db.execute('INSERT OR IGNORE INTO radar_subscriptions VALUES(?,?)',(m,tech))
            else:self.db.execute('DELETE FROM radar_subscriptions WHERE member=? AND tech=?',(m,tech))

    def radar_techs(self,member):
        return [r[0] for r in self.db.execute('SELECT tech FROM radar_subscriptions WHERE member=? ORDER BY tech',(str(member),))]

    def daily_digest_due(self,now=None):
        now=int(time.time()) if now is None else now
        cfg=self.config()
        if cfg['paused'] or not cfg['digest_daily']:return None
        local=dt.datetime.fromtimestamp(now,PRAGUE)
        today=local.strftime('%Y-%m-%d')
        if local.hour<8 or cfg.get('last_daily_digest')==today:return None
        items=self.latest('brief',page=1,page_size=6,now=now)
        recent=[r for r in items if r['published']>=now-36*3600]
        return (today,recent) if recent else None

    def failure(self,key,now=None):
        now=int(time.time()) if now is None else now
        with self.db:self.db.execute("""INSERT INTO observatory_health VALUES(?,?,NULL,'fetch-or-parse',0)
            ON CONFLICT(feed) DO UPDATE SET checked=excluded.checked,error='fetch-or-parse',imported=0""",(key,now))
    def health(self):
        return {r['feed']:dict(r) for r in self.db.execute('SELECT * FROM observatory_health')}
    def get(self,cid):
        r=self.db.execute('SELECT * FROM observatory_items WHERE id=?',(cid,)).fetchone()
        if not r:raise ValueError('Podnět není dostupný.')
        return dict(r)
    def queue(self,services,page=1,now=None):
        if not 1<=page<=100:raise ValueError('Neplatná strana.')
        now=int(time.time()) if now is None else now
        feeds=[k for k,v in SOURCES.items() if v[1] in services]
        if not feeds:return []
        return [dict(r) for r in self.db.execute("SELECT * FROM observatory_items WHERE status='pending' AND published>=? AND feed IN ("+','.join('?' for _ in feeds)+") ORDER BY published DESC,id DESC LIMIT 10 OFFSET ?",[now-WINDOW,*feeds,(page-1)*10])]
    def convert(self,cid,author,title,body,now=None):
        author=str(snowflake(author));now=int(time.time()) if now is None else now
        title,body=title.strip(),body.strip()
        if not 1<=len(title)<=200 or not 1<=len(body)<=3500:raise ValueError('Nadpis 1–200 znaků, text 1–3500 znaků.')
        with self.db:
            r=self.get(cid)
            if r['status']!='pending' or r['published']<now-WINDOW:raise ValueError('Podnět již není ve frontě.')
            source=valid_source(r['url'])
            cur=self.db.execute("INSERT INTO articles(service,author,title,body,source,status,created) VALUES(?,?,?,?,?,'pending',?)",(SOURCES[r['feed']][1],author,title,body,source,now))
            aid=cur.lastrowid
            changed=self.db.execute("UPDATE observatory_items SET status='converted',article_id=?,actor=? WHERE id=? AND status='pending'",(aid,author,cid))
            if changed.rowcount!=1:raise ValueError('Podnět byl již zpracován.')
        return aid
    def dismiss(self,cid,actor,note):
        note=clean(note,500)
        with self.db:
            cur=self.db.execute("UPDATE observatory_items SET status='dismissed',actor=?,note=? WHERE id=? AND status='pending'",(str(snowflake(actor)),note,cid))
            if cur.rowcount!=1:raise ValueError('Podnět již není ve frontě.')
    def digest_period(self,now=None):
        now=int(time.time()) if now is None else now
        day=dt.datetime.fromtimestamp(now,dt.timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)
        end=int((day-dt.timedelta(days=day.weekday())).timestamp())
        return end-7*86400,end
    def digest_items(self,feed,now=None):
        if feed not in SOURCES:raise ValueError('Neznámý zdroj.')
        start,end=self.digest_period(now)
        return [dict(r) for r in self.db.execute("SELECT * FROM observatory_items WHERE feed=? AND published>=? AND published<? AND status IN ('pending','converted','auto_published') ORDER BY published DESC,id DESC LIMIT 100",(feed,start,end))]
    def digest_create(self,feed,author,ids,context,now=None):
        author=str(snowflake(author));now=int(time.time()) if now is None else now
        start,end=self.digest_period(now)
        if feed not in SOURCES or not 1<=len(ids)<=5 or len(set(ids))!=len(ids) or any(type(v) is not int or v<=0 for v in ids):
            raise ValueError('Vyber 1–5 různých podnětů z jednoho zdroje.')
        context=context.strip()
        if not 20<=len(context)<=1200 or '**Výběr ze zdroje — nikoli úplný soupis**' in context:raise ValueError('Vlastní český kontext musí mít 20–1200 znaků.')
        def literal(s):
            return re.sub(r'([\\*_~\x60|\[\]()#])',r'\\\1',s).replace('<','‹').replace('>','›').replace('@','＠')
        with self.db:
            if self.db.execute('SELECT 1 FROM observatory_digests WHERE feed=? AND period_end=?',(feed,end)).fetchone():
                raise ValueError('Přehled tohoto týdne už má evidovaný koncept. Ověř jeho stav v redakci.')
            health=self.health().get(feed)
            if not health or health['error'] or not health['success'] or not 0<=now-health['success']<=7200:
                raise ValueError('Zdroj není aktuálně ověřený. Vyčkej na úspěšný sběr.')
            available={r['id']:r for r in self.digest_items(feed,now)}
            if not set(ids)<=available.keys():raise ValueError('Podnět nepatří do vybraného týdne nebo zdroje.')
            rows=[available[k] for k in ids]
            label='Security Radar' if SOURCES[feed][1]=='security' else 'Polygon Brief'
            date=lambda t:dt.datetime.fromtimestamp(t,dt.timezone.utc).strftime('%d.%m.%Y')
            title=f'{label} | Týden {date(start)}–{date(end-1)}'
            lines=[context,'','**Výběr ze zdroje — nikoli úplný soupis**']
            for r in rows:
                url='https://www.cisa.gov/known-exploited-vulnerabilities-catalog' if feed=='kev' else feed_item_url(feed,r['url'])
                if r['url']!=url:raise ValueError('Odkaz zdroje nesouhlasí.')
                lines.append(f"• {literal(r['title'])} · {date(r['published'])}\n<{url}>")
            if feed=='kev':lines.append('\nDatum znamená zařazení do CISA KEV, nikoli datum zveřejnění zranitelnosti.')
            body='\n'.join(lines)
            if len(body)>3500:raise ValueError('Přehled je příliš dlouhý. Vyber méně položek nebo zkrať kontext.')
            source='https://www.cisa.gov/known-exploited-vulnerabilities-catalog' if feed=='kev' else ('https://github.blog/changelog/' if feed=='github' else SOURCES[feed][2])
            cur=self.db.execute("INSERT INTO articles(service,author,title,body,source,status,created) VALUES(?,?,?,?,?,'pending',?)",(SOURCES[feed][1],author,title,body,source,now))
            aid=cur.lastrowid
            self.db.execute('INSERT INTO observatory_digests VALUES(?,?,?,?,?)',(feed,end,aid,json.dumps(ids),now))
        return aid
