"""Fail-closed, ID-bound Community role grant. No activation by default.

The owner-approved migration supplies an immutable policy snapshot, including
the exact permitted Community overwrites. This adapter does not edit ACLs,
native onboarding, other roles, or any other member.
"""
import asyncio,logging
from dataclasses import dataclass
import discord
from community_roles import ALLOWED
from discord_channel_compat import ServerHubInventory

LOG=logging.getLogger('cylab.verification')
MEMBER_BITS=discord.Permissions(view_channel=True,read_message_history=True,
    send_messages=True,send_messages_in_threads=True,create_public_threads=True,
    add_reactions=True,embed_links=True,attach_files=True,use_application_commands=True,
    connect=True,speak=True,stream=True,use_voice_activation=True,
    use_external_emojis=True,use_external_stickers=True).value
VIEW=discord.Permissions(view_channel=True).value
# Owner-configurable, non-administrative global rights. Do not allow global VIEW
# or moderation/management bits: those could expose unrelated channels.
COMMUNITY_GLOBAL_BITS=discord.Permissions(create_instant_invite=True,change_nickname=True).value
COMMUNITY_CHANNEL_BITS=MEMBER_BITS|discord.Permissions(create_instant_invite=True).value

@dataclass(frozen=True)
class GrantPolicy:
    guild_id:int
    owner_id:int
    role_id:int
    entry_channels:frozenset
    # (channel ID, allow bits, deny bits), including category and synced children.
    community_acl:tuple
    dynamic_voice_category:int|None=None
    optional_channels:frozenset=frozenset()

    def checked_acl(self):
        acl={}
        for cid,allow,deny in self.community_acl:
            if cid in acl or type(cid) is not int or cid<=0 or type(allow) is not int or type(deny) is not int:
                raise ValueError('Nejednoznačná politika přístupu.')
            # Verified members lose access only to explicitly designated entry-only channels.
            if cid in self.entry_channels:
                if allow!=0 or deny!=VIEW:raise ValueError('Vstupní ACL smí pouze skrýt ověřovací kanál.')
            elif deny<0 or allow<0 or (allow|deny)&~COMMUNITY_CHANNEL_BITS or allow&deny or not allow&VIEW:
                raise ValueError('Role Community nesmí obsahovat privilegované ACL.')
            acl[cid]=(allow,deny)
        if not self.optional_channels<=acl.keys()-self.entry_channels:raise ValueError('Neplatné volitelné kanály.')
        if not self.entry_channels or not (acl.keys()-self.entry_channels):
            raise ValueError('Chybí schválené oddělení vstupu a komunity.')
        return acl

def raw_ids(member,roles,gid):
    raw=getattr(member,'_roles',None)
    if raw is None:raise ValueError('Členství nelze ověřit.')
    ids=set(raw)|{gid}
    if not ids<=roles.keys():raise ValueError('Člen má neznámou roli.')
    return ids

def acl_rows(ch):
    raw=getattr(ch,'_overwrites',None)
    if raw is None:raise ValueError('ACL kanálu nelze načíst.')
    rows=tuple(sorted(('role' if x.is_role() else 'member',x.id,x.allow,x.deny) for x in raw))
    if len({(k,r) for k,r,_,_ in rows})!=len(rows) or any(a&d for _,_,a,d in rows):
        raise ValueError('Nejednoznačná ACL kanálu.')
    return rows

def community_row(ch,policy):
    return next(((a,d) for kind,id,a,d in acl_rows(ch) if kind=='role' and id==policy.role_id),None)

def safe_public_channel(ch,policy):
    row=community_row(ch,policy)
    if row is None:return False
    allow,deny=row
    return (allow>=0 and deny>=0 and bool(allow&VIEW) and not allow&deny and not (allow|deny)&~COMMUNITY_CHANNEL_BITS
            and any(k=='role' and rid==policy.guild_id and d&VIEW and not a&VIEW for k,rid,a,d in acl_rows(ch)))

def public_clone(ch,channels,policy):
    # A same-type, same-category, exact ACL copy of an already approved public
    # channel is a routine Discord operation, not a new privilege boundary.
    category=getattr(ch,'category_id',None)
    if category is None or not isinstance(ch,(discord.TextChannel,discord.ForumChannel)) or not safe_public_channel(ch,policy):return False
    approved=policy.checked_acl()
    return any(src.id!=ch.id and src.id in approved and src.id not in policy.entry_channels
               and ((isinstance(ch,discord.TextChannel) and isinstance(src,discord.TextChannel)) or (isinstance(ch,discord.ForumChannel) and isinstance(src,discord.ForumChannel))) and getattr(src,'category_id',None)==category
               and safe_public_channel(src,policy) and acl_rows(src)==acl_rows(ch) for src in channels)

def check_channel_acl(channels,policy):
    expected=policy.checked_acl()
    channels=list(channels)
    seen=set();observed={}
    for ch in channels:
        if ch.guild.id!=policy.guild_id or ch.id in seen:
            raise ValueError('Identita kanálů nesouhlasí.')
        seen.add(ch.id)
        # An opaque inventory object proves existence, not channel compatibility.
        # In particular, its empty ACL must not trigger the optional-channel
        # shortcut for a previously approved text/forum channel.
        if isinstance(ch,ServerHubInventory) and (ch.id in expected or ch.id in policy.entry_channels or ch.id==policy.dynamic_voice_category):
            raise ValueError('Schválený kanál má nepodporovaný typ. Vlastník: /overeni kontrola.')
        row=community_row(ch,policy)
        if ch.id in policy.entry_channels:
            if row!=expected.get(ch.id):raise ValueError('Změnilo se skrytí vstupního kanálu.')
        elif ch.id in expected:
            if ch.id in policy.optional_channels:
                if row is None:continue
                # The public/private boundary is independent of the Community
                # overwrite. Validate it even if that overwrite is unchanged.
                if not safe_public_channel(ch,policy):
                    raise ValueError('Schválený vlastní kanál '+str(ch.id)+' nemá bezpečné komunitní ACL. Vlastník: /overeni kontrola.')
            # Previously approved channel IDs may change ordinary usage rights.
            # Keep visibility bounded and never accept elevated Community bits.
            if row!=expected[ch.id] and not safe_public_channel(ch,policy):
                raise ValueError('Nepovolená změna Community v kanálu '+str(ch.id)+'.')
        elif row is not None:
            if (policy.dynamic_voice_category is not None
                and getattr(ch,'category_id',None)==policy.dynamic_voice_category
                and isinstance(ch,discord.VoiceChannel) and row==(VIEW,0)
                and any(k=='role' and rid==policy.guild_id and d&VIEW and not a&VIEW for k,rid,a,d in acl_rows(ch))):
                continue
            if not public_clone(ch,channels,policy):
                raise ValueError('Nový kanál '+str(ch.id)+' není schválen. Vlastník: /overeni kanal.')
        if row is not None:observed[ch.id]=row
    if not policy.entry_channels<=seen or not (set(expected)-policy.optional_channels)<=seen:
        raise ValueError('Chybí schválený kanál. Vlastník: /overeni kontrola.')
    return observed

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
            if role is None or role.managed or role.permissions.value&~COMMUNITY_GLOBAL_BITS or role.position<=0:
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
