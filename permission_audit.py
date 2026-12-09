"""Read-only, conservative permission projection. No Discord mutations."""
from dataclasses import dataclass
import discord
from community_roles import ALLOWED
from core import PUBLISH, REQUIRED_PUBLISH

ADMIN=discord.Permissions(administrator=True).value
VIEW=discord.Permissions(view_channel=True).value
SEND=discord.Permissions(send_messages=True).value
CONNECT=discord.Permissions(connect=True).value
TEXT=('view_channel','send_messages','read_message_history','embed_links','attach_files')
MANAGE=('view_channel','manage_channels')
VOICE=('view_channel','connect','manage_channels','move_members','manage_roles')
CASE=TEXT+('manage_channels','manage_roles')
AUDIT_TEXT=('view_channel','send_messages','read_message_history','embed_links','manage_webhooks')
AUDIT_READ=dict(view_channel=True,read_message_history=True,send_messages=False,manage_webhooks=False,create_public_threads=False,create_private_threads=False,send_messages_in_threads=False)
AUDIT_WRITE=dict(view_channel=True,read_message_history=True,send_messages=True,embed_links=True,manage_webhooks=True)
@dataclass(frozen=True)
class Role:
    id:int
    position:int
    bits:int
    managed:bool=False
@dataclass(frozen=True)
class Overwrite:
    kind:str
    id:int
    allow:int
    deny:int

def base_bits(roles,default,member_roles,strip_admin=True):
    ids=set(member_roles)|{default}
    if not ids<=roles.keys():raise ValueError('Role člena není ve snímku.')
    bits=0
    for rid in ids:bits|=roles[rid].bits
    return bits & ~ADMIN if strip_admin else bits

def effective(roles,default,member_roles,uid,overwrites,strip_admin=True):
    member_roles=set(member_roles)
    bits=base_bits(roles,default,member_roles,strip_admin)
    if bits&ADMIN:return discord.Permissions.all().value
    seen=set()
    for o in overwrites:
        if o.kind not in ('role','member') or (o.kind,o.id) in seen or o.allow&o.deny:raise ValueError('Nejednoznačné ACL.')
        if o.kind=='role' and o.id not in roles:raise ValueError('ACL odkazuje na neznámou roli.')
        seen.add((o.kind,o.id))
    def apply(allow,deny):
        nonlocal bits
        bits=(bits&~deny)|allow
    for o in overwrites:
        if o.kind=='role' and o.id==default:apply(o.allow,o.deny)
    allow=deny=0
    for o in overwrites:
        if o.kind=='role' and o.id!=default and o.id in member_roles:
            allow|=o.allow;deny|=o.deny
    apply(allow,deny)
    for o in overwrites:
        if o.kind=='member' and o.id==uid:apply(o.allow,o.deny)
    # Administrator is a guild-level permission, not a channel grant.
    return bits&~ADMIN

def missing(bits,required):
    p=discord.Permissions(bits)
    result=[]
    for name in required:
        # Treat access and implicit send/connect dependencies conservatively.
        ok=getattr(p,name,False)
        if name in ('send_messages','read_message_history','embed_links','attach_files','manage_channels','manage_roles','manage_webhooks','connect','move_members'):ok=ok and p.view_channel
        if name in ('embed_links','attach_files'):ok=ok and p.send_messages
        if name=='move_members':ok=ok and p.connect
        if not ok:result.append(name)
    return tuple(result)

def rank(role):return role.position,-role.id

def self_role_issues(roles,default,bot_roles,mapped,channel_ows):
    top=max((roles[r] for r in set(bot_roles)|{default}),key=rank)
    can_manage=discord.Permissions(base_bits(roles,default,bot_roles)).manage_roles
    touched={o.id for ow in channel_ows for o in ow if o.kind=='role' and (o.allow or o.deny)}
    result={}
    for key in sorted(ALLOWED):
        rid=mapped.get(key);r=roles.get(rid);errors=[]
        if r is None:errors.append('chybí role')
        else:
            if r.bits or r.managed or rid==default:errors.append('není čistě profilová')
            if not can_manage or rank(r)>=rank(top) or r.position<=0:errors.append('hierarchie / Manage Roles')
            if rid in touched:errors.append('kanálové ACL')
        if errors:result[key]=tuple(errors)
    return result

def private_issues(overwrites,default,bot_id,staff_ids,requester=None,closed=False):
    expected={('role',default),('member',bot_id),*(('role',r) for r in staff_ids)}
    if requester is not None:expected.add(('member',requester))
    index={(o.kind,o.id):o for o in overwrites}
    if len(index)!=len(overwrites) or set(index)!=expected:return ('neočekávané nebo chybějící cíle ACL',)
    if not index['role',default].deny&VIEW:return ('chybí zákaz veřejného zobrazení',)
    needed=VIEW|discord.Permissions(read_message_history=True).value
    for k in expected-{('role',default)}:
        o=index[k]
        read_only=closed and k!=('member',bot_id)
        if o.allow&needed!=needed or (read_only and (o.deny&SEND!=SEND or o.allow&SEND)) or (not read_only and not o.allow&SEND):
            return ('neočekávaný přístup účastníka',)
        if read_only:
            block=discord.Permissions(send_messages_in_threads=True,create_public_threads=True,create_private_threads=True).value
            if o.deny&block!=block:return ('uzavřený případ nemá zákaz zápisu do vláken',)
    return ()

def audit_private_issues(overwrites,default,bot_id,staff_ids):
    """Match the exact runtime audit policy, including read-only staff."""
    def pair(values):
        a,d=discord.PermissionOverwrite(**values).pair()
        return a.value,d.value
    expected={('role',default):pair({'view_channel':False}),('member',bot_id):pair(AUDIT_WRITE)}
    expected.update({('role',rid):pair(AUDIT_READ) for rid in staff_ids})
    actual={(o.kind,o.id):(o.allow,o.deny) for o in overwrites}
    if len(actual)!=len(overwrites) or set(actual)!=set(expected):
        return ('neočekávané nebo chybějící cíle auditního ACL',)
    if actual!=expected:return ('auditní ACL neodpovídá soukromé politice pouze pro čtení',)
    return ()

def channel_plan(mapped,state):
    out=[]
    for k in PUBLISH:
        if k in REQUIRED_PUBLISH or k in mapped:
            out.append((k,mapped.get(k),'text',TEXT))
    for k,typ,perms in [('panel','text',TEXT),('ticketlog','text',TEXT),('cases','category',MANAGE+('manage_roles',))]:
        out.append((k,state.get(k),typ,perms))
    # CYLAB LIVE stats voice channels are retired in favor of Identity & Presence; audit only if legacy objects exist.
    if any(state.get(k) for k in ('live','members','online')):
        for k,typ,perms in [('live','category',MANAGE),('members','voice',MANAGE),('online','voice',MANAGE)]:
            out.append((k,state.get(k),typ,perms))
    if state.get('cases_archive'):out.append(('cases_archive',state.get('cases_archive'),'category',MANAGE+('manage_roles',)))
    if state.get('voice_category') or state.get('voice_entry'):
        out.extend([('voice_category',state.get('voice_category'),'category',MANAGE+('manage_roles',)),('voice_entry',state.get('voice_entry'),'voice',VOICE)])
    if state.get('audit_category'):
        from audit_stream import STREAMS
        out.append(('audit_category',state.get('audit_category'),'category',MANAGE+('manage_roles','manage_webhooks')))
        for stream in STREAMS:out.append(('audit_'+stream,state.get('audit_'+stream),'text',AUDIT_TEXT))
    return out
