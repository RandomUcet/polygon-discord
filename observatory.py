"""Bounded opt-in feed ingestion, never publishes or follows item links."""
import datetime as dt
import email.utils
import hashlib
import http.client
import json
import re
import ssl
import time
import unicodedata
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit,urlunsplit
from core import snowflake
from experience import valid_source

SOURCES={
 'kev':('CISA KEV','security','https://raw.githubusercontent.com/cisagov/kev-data/develop/known_exploited_vulnerabilities.json'),
 'github':('GitHub Changelog','brief','https://github.blog/changelog/feed/'),
}
MAX_BYTES=5*1024*1024
WINDOW=14*86400
ATOM='{http://www.w3.org/2005/Atom}'

def bounded_fetch(key):
    """Fixed HTTPS endpoints only, no proxy, redirects, cookies or decompression."""
    u=urlsplit(SOURCES[key][2])
    c=http.client.HTTPSConnection(u.hostname,443,timeout=10,context=ssl.create_default_context())
    try:
        c.request('GET',u.path,headers={'User-Agent':'Polygon-Observatory/3.0','Accept-Encoding':'identity','Accept':'application/json, application/rss+xml, application/atom+xml, application/xml, text/xml'})
        r=c.getresponse()
        if r.status!=200 or r.getheader('Content-Encoding','identity').lower()!='identity':
            raise ValueError('Zdroj neposkytl očekávanou odpověď.')
        if r.getheader('Content-Length') and int(r.getheader('Content-Length'))>MAX_BYTES:raise ValueError('Zdroj překročil limit.')
        # Bound total read time in addition to the socket timeout.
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

def github_url(value):
    u=urlsplit(value)
    if u.scheme!='https' or u.netloc!='github.blog' or not u.path.startswith('/changelog/') or any(c.isspace() or c in '<>\\' for c in value):
        raise ValueError('Neplatný odkaz.')
    result=urlunsplit(('https','github.blog',u.path.rstrip('/')+'/', '', ''))
    if len(result)>500:raise ValueError('Odkaz překročil limit.')
    return result

def parse_date(value):
    try:d=dt.datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError:d=email.utils.parsedate_to_datetime(value)
    if not d or d.tzinfo is None:raise ValueError('Chybí časový posun.')
    return int(d.timestamp())

def parse_feed(key,data,now=None):
    now=int(time.time()) if now is None else now
    if len(data)>MAX_BYTES:raise ValueError('Zdroj překročil limit.')
    out={}
    def add(identity,title,url,stamp):
        if now-WINDOW<=stamp<=now+86400:
            out[identity]=(key,identity,clean(title,180),url,stamp)
    if key=='kev':
        obj=json.loads(data)
        if not isinstance(obj,dict):raise ValueError('Neplatný katalog.')
        rows=obj['vulnerabilities']
        if not isinstance(rows,list) or obj.get('count')!=len(rows):raise ValueError('Neúplný katalog.')
        for r in rows:
            cve=r['cveID']
            if not re.fullmatch(r'CVE-[0-9]{4}-[0-9]{4,19}',cve):raise ValueError('Neplatné CVE.')
            stamp=int(dt.datetime.combine(dt.date.fromisoformat(r['dateAdded']),dt.time(),dt.timezone.utc).timestamp())
            add(cve,cve+' · '+clean(r['vendorProject'],60)+' / '+clean(r['product'],80),'https://www.cisa.gov/known-exploited-vulnerabilities-catalog',stamp)
    elif key=='github':
        # Only UTF-8 XML; no DTD or entity declarations, including UTF-16 bypasses.
        xml=data.decode('utf-8-sig')
        if '\x00' in xml or re.search(r'<!\s*(DOCTYPE|ENTITY)',xml,re.I):raise ValueError('Nepovolené XML.')
        root=ET.fromstring(xml)
        if root.tag=='rss':
            entries=root.findall('./channel/item')
            def fields(e):return e.findtext('title'),e.findtext('link'),e.findtext('pubDate')
        elif root.tag==ATOM+'feed':
            entries=root.findall(ATOM+'entry')
            def fields(e):
                link=next((x.get('href') for x in e.findall(ATOM+'link') if x.get('rel','alternate')=='alternate'),None)
                return e.findtext(ATOM+'title'),link,e.findtext(ATOM+'published') or e.findtext(ATOM+'updated')
        else:raise ValueError('Neznámý formát.')
        for e in entries[:200]:
            try:
                title,url,date=fields(e)
                if not all(isinstance(v,str) for v in (title,url,date)):continue
                url=github_url(url)
                add(hashlib.sha256(url.encode()).hexdigest(),title,url,parse_date(date))
            except (ValueError,TypeError,OverflowError):continue
    else:raise ValueError('Neznámý zdroj.')
    return sorted(out.values(),key=lambda x:x[4],reverse=True)[:100]

class Observatory:
    """Shares editorial DB: conversion and candidate linkage are one transaction."""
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
        """)
        self.db.commit()
    def ingest(self,key,items,now=None):
        now=int(time.time()) if now is None else now
        with self.db:
            n=0
            for row in items:
                if row[0]!=key:raise ValueError('Nesouhlasí zdroj.')
                cur=self.db.execute('INSERT OR IGNORE INTO observatory_items(feed,external_id,title,url,published) VALUES(?,?,?,?,?)',row)
                n+=cur.rowcount
            self.db.execute("""INSERT INTO observatory_health VALUES(?,?,?,NULL,?)
                ON CONFLICT(feed) DO UPDATE SET checked=excluded.checked,success=excluded.success,error=NULL,imported=excluded.imported""",(key,now,now,n))
        return n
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
        return [dict(r) for r in self.db.execute("SELECT * FROM observatory_items WHERE feed=? AND published>=? AND published<? AND status IN ('pending','converted') ORDER BY published DESC,id DESC LIMIT 100",(feed,start,end))]
    def digest_create(self,feed,author,ids,context,now=None):
        author=str(snowflake(author));now=int(time.time()) if now is None else now
        start,end=self.digest_period(now)
        if feed not in SOURCES or not 1<=len(ids)<=5 or len(set(ids))!=len(ids) or any(type(v) is not int or v<=0 for v in ids):
            raise ValueError('Vyber 1–5 různých podnětů z jednoho zdroje.')
        context=context.strip()
        if not 20<=len(context)<=1200 or '**Výběr ze zdroje — nikoli úplný soupis**' in context:raise ValueError('Vlastní český kontext musí mít 20–1200 znaků.')
        # Escape external Markdown and prevent source text from injecting mentions.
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
            label='Security Radar' if feed=='kev' else 'Polygon Brief'
            date=lambda t:dt.datetime.fromtimestamp(t,dt.timezone.utc).strftime('%d.%m.%Y')
            title=f'{label} | Týden {date(start)}–{date(end-1)}'
            lines=[context,'','**Výběr ze zdroje — nikoli úplný soupis**']
            for r in rows:
                url='https://www.cisa.gov/known-exploited-vulnerabilities-catalog' if feed=='kev' else github_url(r['url'])
                if r['url']!=url:raise ValueError('Odkaz zdroje nesouhlasí.')
                lines.append(f"• {literal(r['title'])} · {date(r['published'])}\n<{url}>")
            if feed=='kev':lines.append('\nDatum znamená zařazení do CISA KEV, nikoli datum zveřejnění zranitelnosti.')
            body='\n'.join(lines)
            if len(body)>3500:raise ValueError('Přehled je příliš dlouhý. Vyber méně položek nebo zkrať kontext.')
            source='https://www.cisa.gov/known-exploited-vulnerabilities-catalog' if feed=='kev' else 'https://github.blog/changelog/'
            cur=self.db.execute("INSERT INTO articles(service,author,title,body,source,status,created) VALUES(?,?,?,?,?,'pending',?)",(SOURCES[feed][1],author,title,body,source,now))
            aid=cur.lastrowid
            self.db.execute('INSERT INTO observatory_digests VALUES(?,?,?,?,?)',(feed,end,aid,json.dumps(ids),now))
        return aid
