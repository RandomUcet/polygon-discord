"""Opt-in automatic local warnings. No timeout, kick, ban, deletion or DM."""
import asyncio,logging
import discord
LOG=logging.getLogger('polygon.guard.reactions')
PROTECTED=('Founder','Directorate','Administrator','Moderator','Community Manager','Core Team','Community Staff')
class Reactions:
    def __init__(self,bot,guild,audit,store,roles):
        self.bot,self.guild,self.audit,self.store=bot,guild,audit,store
        self.protected={roles[k] for k in PROTECTED if k in roles}
        self.lock=asyncio.Lock()
    async def apply(self,g,cid):
        if self.lock.locked() or not self.bot.is_ready() or g.id!=self.guild.id or g.unavailable or not self.audit.active():return None
        async with self.lock:
            r=self.store.get(cid)
            if r['rule'] not in ('flood','mentions','spam') or r['state']!='open' or not r['subject'] or not r['channel']:return None
            rule=self.store.rules()[r['rule']]
            if not rule['enabled'] or rule['reaction']!='warning':return None
            uid=int(r['subject'])
            if uid in (g.owner_id,self.bot.user.id):return None
            try:
                owner=await asyncio.wait_for(self.bot.fetch_guild(g.id),timeout=10)
                if owner.id!=g.id or owner.owner_id!=g.owner_id or uid==owner.owner_id:return None
                fresh={x.id:x for x in await asyncio.wait_for(g.fetch_roles(),timeout=10)}
                member=await asyncio.wait_for(g.fetch_member(uid),timeout=10)
                raw=getattr(member,'_roles',None)
                if member.id!=uid or member.bot or member.pending or member.is_timed_out() or raw is None or not ({g.id}|self.protected|set(raw))<=fresh.keys():return None
                if self.protected&set(raw):return None
                bits=fresh[g.id].permissions.value
                for rid in raw:bits|=fresh[rid].permissions.value
                if discord.Permissions(bits).administrator:return None
                c=await asyncio.wait_for(self.bot.fetch_channel(int(r['channel'])),timeout=10)
                if not isinstance(c,discord.TextChannel) or c.id!=int(r['channel']) or c.guild.id!=g.id or not self.audit.visible_public(c) or not c.permissions_for(member).view_channel:return None
                if not self.bot.is_ready() or g.unavailable or not self.audit.active():return None
                # Check source identity using the triggering message. No content retained.
                m=await asyncio.wait_for(c.fetch_message(int(r['message'])),timeout=10)
                if m.id!=int(r['message']) or m.channel.id!=c.id or m.guild.id!=g.id or m.author.id!=uid or m.author.bot or m.webhook_id or m.edited_at is not None:return None
                # Recheck ownership after the source read, before local commit.
                owner=await asyncio.wait_for(self.bot.fetch_guild(g.id),timeout=10)
                if owner.id!=g.id or owner.owner_id!=g.owner_id or uid==owner.owner_id:return None
                if not self.bot.is_ready() or g.unavailable or not self.audit.active():return None
                return self.store.automatic_warning(cid,self.bot.user.id,raw,c.id)
            except (discord.HTTPException,ValueError,TypeError,AttributeError,asyncio.TimeoutError,OSError) as exc:
                LOG.info('Automatic warning skipped for incident %s: %s',cid,type(exc).__name__)
                return None
