"""Fail-closed, ID-bound Community role grant. No activation by default.

The owner-approved migration supplies an immutable policy snapshot, including
the exact permitted Community overwrites. This adapter does not edit ACLs,
native onboarding, other roles, or any other member.
"""
import asyncio,logging
from dataclasses import dataclass
import discord
from community_roles import ALLOWED

LOG=logging.getLogger('cylab.verification')
MEMBER_BITS=discord.Permissions(view_channel=True,read_message_history=True,
    send_messages=True,send_messages_in_threads=True,create_public_threads=True,
    add_reactions=True,embed_links=True,attach_files=True,use_application_commands=True,
    connect=True,speak=True,stream=True,use_voice_activation=True,
    use_external_emojis=True,use_external_stickers=True).value
VIEW=discord.Permissions(view_channel=True).value
SEND=discord.Permissions(send_messages=True).value
INVITE=discord.Permissions(create_instant_invite=True).value
COMMUNITY_GLOBAL_BITS=discord.Permissions(create_instant_invite=True,change_nickname=True).value

def community_global_safe(bits):
    return type(bits) is int and bits>=0 and not bits&~COMMUNITY_GLOBAL_BITS

def channel_member_safe(allow,deny):
    return not deny and allow>=0 and bool(allow&VIEW) and not allow&~(MEMBER_BITS|INVITE) and (not allow&INVITE or bool(allow&SEND))

def same_member_acl(actual,expected):
    if actual==expected:return True
    a,d=actual;e,f=expected
    return channel_member_safe(a,d) and channel_member_safe(e,f) and bool(a&SEND and e&SEND) and (a&~INVITE)==(e&~INVITE)

def raw_acl_signature(ch):
    rows=getattr(ch,'_overwrites',None)
    if rows is None:raise ValueError('ACL kanálu nelze načíst.')
    out={}
    for ow in rows:
        key=(bool(ow.is_role()),ow.id)
        if key in out:raise ValueError('Duplicitní ACL kanálu.')
        out[key]=(ow.allow,ow.deny)
    return out

def safe_community_clone(ch,channels,policy):
    """Only an exact ACL clone of an approved writable text channel in its
    existing category. No inference from channel names, no category grants."""
    if not isinstance(ch,(discord.TextChannel,discord.ForumChannel)):return False
    parent=getattr(ch,'category_id',None)
    if parent is None:return False
    actual=raw_acl_signature(ch)
    default=actual.get((True,policy.guild_id),(0,0))
    member=actual.get((True,policy.role_id),(0,0))
    if not default[1]&VIEW or default[0]&VIEW or not channel_member_safe(*member) or not member[0]&SEND:return False
    approved=policy.checked_acl()
    for template in channels:
        expected=approved.get(template.id)
        if template.id==ch.id or template.id in policy.entry_channels or expected is None or not expected[0]&SEND:continue
        if template.__class__ is not ch.__class__ or getattr(template,'category_id',None)!=parent:continue
        source=raw_acl_signature(template)
        if not same_member_acl(source.get((True,policy.role_id),(0,0)),expected):continue
        if source.keys()==actual.keys() and all(same_member_acl(actual[k],source[k]) if k==(True,policy.role_id) else actual[k]==source[k] for k in source):return True
    return False

@dataclass(frozen=True)
class GrantPolicy:
    guild_id:int
    owner_id:int
    role_id:int
    entry_channels:frozenset
    # (channel ID, allow bits, deny bits), including category and synced children.
    community_acl:tuple
    dynamic_voice_category:int|None=None

    def checked_acl(self):
        acl={}
        for cid,allow,deny in self.community_acl:
            if cid in acl or type(cid) is not int or cid<=0 or type(allow) is not int or type(deny) is not int:
                raise ValueError('Nejednoznačná politika přístupu.')
            # Verified members lose access only to explicitly designated entry-only channels.
            if cid in self.entry_channels:
                if allow!=0 or deny!=VIEW:raise ValueError('Vstupní ACL smí pouze skrýt ověřovací kanál.')
            elif not channel_member_safe(allow,deny):
                raise ValueError('Role Community nesmí obsahovat privilegované ACL.')
            acl[cid]=(allow,deny)
        if not self.entry_channels or not (acl.keys()-self.entry_channels):
            raise ValueError('Chybí schválené oddělení vstupu a komunity.')
        return acl

def raw_ids(member,roles,gid):
    raw=getattr(member,'_roles',None)
    if raw is None:raise ValueError('Členství nelze ověřit.')
    ids=set(raw)|{gid}
    if not ids<=roles.keys():raise ValueError('Člen má neznámou roli.')
    return ids

def check_channel_acl(channels,policy):
    expected=policy.checked_acl()
    channels=list(channels)
    observed={};seen=set()
    for ch in channels:
        if ch.guild.id!=policy.guild_id or ch.id in seen:
            raise ValueError('Identita kanálů nesouhlasí.')
        seen.add(ch.id)
        # Fresh REST payload: unresolved role overwrites must not be hidden by cache.
        raw=getattr(ch,'_overwrites',None)
        if raw is None:raise ValueError('ACL kanálu nelze načíst.')
        for ow in raw:
            if ow.id==policy.role_id and ow.is_role():
                if ch.id in observed:raise ValueError('Duplicitní ACL role Community.')
                if (ch.id not in expected and policy.dynamic_voice_category is not None
                        and getattr(ch,'category_id',None)==policy.dynamic_voice_category
                        and isinstance(ch,discord.VoiceChannel) and (ow.allow,ow.deny)==(VIEW,0)
                        and any(x.is_role() and x.id==policy.guild_id and x.deny&VIEW and not x.allow&VIEW for x in raw)):
                    continue
                observed[ch.id]=(ow.allow,ow.deny)
    by_id={ch.id:ch for ch in channels}
    if not policy.entry_channels<=seen or not expected.keys()<=observed.keys():
        raise ValueError('Chybí schválený kanál nebo ACL Community.')
    for cid,acl in observed.items():
        if cid in expected and same_member_acl(acl,expected[cid]):continue
        if cid not in expected and safe_community_clone(by_id[cid],channels,policy):continue
        raise ValueError('Neočekávaná ACL Community v kanálu '+str(cid)+'. Kontaktuj správce.')

async def read_onboarding(guild):
    """Retry only a transient read; never repeat a role write."""
    for attempt in range(2):
        try:return await asyncio.wait_for(guild.onboarding(),timeout=30)
        except asyncio.TimeoutError:
            if attempt:raise
        except discord.HTTPException as exc:
            if attempt or not (exc.status==429 or 500<=exc.status<600):raise
    raise ValueError('Nativní onboarding nelze ověřit.')

class CommunityGrant:
    def __init__(self,bot,role_map,policy):
        self.bot=bot;self.roles=dict(role_map);self.policy=policy;self.lock=asyncio.Lock()
    async def __call__(self,i,*,authorize=None):
        async with self.lock:
            p=self.policy()
            if not isinstance(p,GrantPolicy) or i.guild is None or i.guild.id!=p.guild_id or i.channel_id not in p.entry_channels:
                raise ValueError('Ověření není schváleno.')
            if p.role_id!=self.roles.get('Community') or p.role_id==p.guild_id or any(
                rid==p.role_id for key,rid in self.roles.items() if key!='Community') or 'Community' in ALLOWED:
                raise ValueError('Mapa ověřovací role nesouhlasí.')
            g=await asyncio.wait_for(self.bot.fetch_guild(p.guild_id),timeout=15)
            if g.id!=p.guild_id or g.owner_id!=p.owner_id or i.guild.owner_id!=p.owner_id:
                raise ValueError('Vlastnictví serveru nelze ověřit.')
            rows=await asyncio.wait_for(g.fetch_roles(),timeout=15)
            roles={r.id:r for r in rows}
            if len(roles)!=len(rows) or p.guild_id not in roles:raise ValueError('Neplatný snímek rolí.')
            role=roles.get(p.role_id)
            if roles[p.guild_id].permissions.administrator or role is None or role.managed or not community_global_safe(role.permissions.value) or role.position<=0:
                raise ValueError('Ověřovací role není bezpečná.')
            me=await asyncio.wait_for(g.fetch_member(self.bot.user.id),timeout=15)
            member=await asyncio.wait_for(g.fetch_member(i.user.id),timeout=15)
            if me.id!=self.bot.user.id or not me.bot or member.id!=i.user.id or member.bot or member.pending or member.is_timed_out():
                raise ValueError('Členství nelze ověřit.')
            bot_ids=raw_ids(me,roles,p.guild_id);member_ids=raw_ids(member,roles,p.guild_id)
            bits=0
            for rid in bot_ids:bits|=roles[rid].permissions.value
            perm=discord.Permissions(bits)
            top=max((roles[rid] for rid in bot_ids),key=lambda r:(r.position,-r.id))
            if not (perm.manage_roles or perm.administrator) or (role.position,-role.id)>=(top.position,-top.id):
                raise ValueError('Bot nemůže bezpečně přidělit ověřovací roli.')
            onboarding=await read_onboarding(g)
            if onboarding.guild.id!=p.guild_id or any(
                p.role_id in option.role_ids for prompt in onboarding.prompts for option in prompt.options):
                raise ValueError('Nativní onboarding umožňuje obejít ověření.')
            check_channel_acl(await asyncio.wait_for(g.fetch_channels(),timeout=30),p)
            if authorize is not None:await asyncio.wait_for(authorize(g,roles),timeout=15)
            if self.policy()!=p:raise ValueError('Politika byla mezitím změněna.')
            if p.role_id in member_ids:return 'already_verified'
            try:
                await asyncio.wait_for(member.add_roles(role,reason='CYLAB: ověření komunitního přístupu',atomic=True),timeout=15)
            except (discord.HTTPException,asyncio.TimeoutError):
                LOG.warning('Community role grant requires readback')
            # No repeat write after a lost response. Verify only the exact role on the exact member.
            try:verified=await asyncio.wait_for(g.fetch_member(member.id),timeout=15)
            except (discord.HTTPException,asyncio.TimeoutError):return 'uncertain'
            if verified.id!=member.id or verified.bot or verified.pending or verified.is_timed_out():
                return 'uncertain'
            if p.role_id not in raw_ids(verified,roles,p.guild_id) or self.policy()!=p:
                return 'uncertain'
            return 'granted'
