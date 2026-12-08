"""Local domain denylist and bounded link classification; never visits, resolves, or persists URLs."""
import re,ipaddress
from urllib.parse import urlsplit
HOST=re.compile(r'(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$',re.ASCII)
URL=re.compile(r'https?://[^\s<>"\x00-\x1f]+',re.I|re.ASCII)
DISCORD_INVITE=re.compile(r'(?:https?://)?(?:(?:www|canary|ptb)\.)?(?:discord\.gg|discord(?:app)?\.com/invite)/([a-z0-9-]{2,32})\b',re.I|re.ASCII)
BARE_HOST=re.compile(r'(?<![@\w.-])(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}(?![\w.-])',re.I|re.ASCII)
SHORTENERS=frozenset(('bit.ly','tinyurl.com','t.co','cutt.ly','rebrand.ly','is.gd','shorturl.at','rb.gy','tiny.cc','ow.ly','v.gd','clck.ru'))
MAX_DOMAINS=500

def domain(value):
    if not isinstance(value,str) or not value or len(value)>253 or value!=value.strip() or any(c in value for c in '/\\:@?#%'):
        raise ValueError('Zadej pouze doménu, bez protokolu, cesty a parametrů.')
    try:
        h=value.rstrip('.').encode('idna').decode('ascii').lower()
        if not HOST.fullmatch(h):raise ValueError()
        try:ipaddress.ip_address(h)
        except ValueError:pass
        else:raise ValueError()
        if h.rsplit('.',1)[-1].isdigit():raise ValueError()
        return h
    except (UnicodeError,ValueError):
        raise ValueError('Neplatná doména. IP adresy nejsou podporovány.') from None

def hosts(content):
    """Bounded parsing of explicit HTTP(S) links. No redirect, DNS or HTML inspection."""
    if not isinstance(content,str):return set()
    found=set()
    for match in URL.finditer(content[:16000]):
        if len(found)>=50:break
        candidate=match.group().rstrip('.,;!)]}')
        if '\\' in candidate:continue
        try:
            u=urlsplit(candidate)
            if u.scheme.lower() not in ('http','https') or not u.hostname:continue
            if u.port is not None and not 1<=u.port<=65535:continue
            found.add(domain(u.hostname))
        except (ValueError,UnicodeError):continue
    return found

def _domain_match(host,deny):
    labels=host.split('.')
    return any('.'.join(labels[i:]) in deny for i in range(len(labels)-1))

def matches(content,blocked):
    """Exact domain or label-boundary subdomain; never substring comparison."""
    deny=set(blocked);matched=set()
    if not deny:return matched
    for host in hosts(content):
        if _domain_match(host,deny):
            matched.add(host)
    return matched

def classify_links(content,blocked=(),*,include_bare_blocked=False,check_invites=False,check_suspicious=False):
    """Bounded offline classification of message links. Never fetches remote URLs."""
    result={'blocked':set(),'invites':0,'suspicious':set()}
    if not isinstance(content,str) or not content:return result
    sample=content[:16000]
    deny=set(blocked)
    if deny:
        result['blocked']=matches(sample,deny)
        if include_bare_blocked:
            seen=0
            for m in BARE_HOST.finditer(sample):
                if seen>=50:break
                seen+=1
                try:h=domain(m.group())
                except ValueError:continue
                if _domain_match(h,deny):result['blocked'].add(h)
    if check_invites:
        result['invites']=min(50,sum(1 for _ in DISCORD_INVITE.finditer(sample)))
    if check_suspicious:
        seen=0
        for m in URL.finditer(sample):
            if seen>=50:break
            seen+=1
            candidate=m.group().rstrip('.,;!)]}')
            if '\\' in candidate:continue
            try:u=urlsplit(candidate)
            except ValueError:continue
            if u.scheme.lower() not in ('http','https') or not u.hostname:continue
            raw_host=u.hostname.rstrip('.').lower()
            try:
                ipaddress.ip_address(raw_host)
                result['suspicious'].add('ip_literal')
                continue
            except ValueError:pass
            try:h=domain(raw_host)
            except ValueError:continue
            if any(lbl.startswith('xn--') for lbl in h.split('.')):
                result['suspicious'].add('punycode_idn')
            if _domain_match(h,SHORTENERS):
                result['suspicious'].add('shortener')
    return result
