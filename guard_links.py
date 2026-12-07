"""Local domain denylist; never visits, resolves, or persists submitted message URLs."""
import re,ipaddress
from urllib.parse import urlsplit
HOST=re.compile(r'(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$',re.ASCII)
URL=re.compile(r'https?://[^\s<>"\x00-\x1f]+',re.I|re.ASCII)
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

def matches(content,blocked):
    """Exact domain or label-boundary subdomain; never substring comparison."""
    deny=set(blocked);matched=set()
    if not deny:return matched
    for host in hosts(content):
        labels=host.split('.')
        if any('.'.join(labels[i:]) in deny for i in range(len(labels)-1)):
            matched.add(host)
    return matched
