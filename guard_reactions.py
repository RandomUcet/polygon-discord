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
            if r['rule'] not in ('flood','mentions') or r['state']!='open' or not r['subject'] or not r['channel']:return None
            rule=self.store.rules()[r['rule']]
            if not rule['enabled'] or rule['reaction']!='warning':return None
            uid=int(r['subject'])
            if uid in (g.owner_id,self.bot.user.id):return None
            try:
                fresh={x.id:x for x in await g.fetch_roles()}
                member=await g.fetch_member(uid)
                raw=getattr(member,'_roles',None)
                if member.bot or member.pending or member.is_timed_out() or raw is None or g.id not in fresh or not set(raw)<=fresh.keys():return None
                if self.protected&set(raw):return None
                bits=fresh[g.id].permissions.value
                for rid in raw:bits|=fresh[rid].permissions.value
                if discord.Permissions(bits).administrator:return None
                c=await self.bot.fetch_channel(int(r['channel']))
                if not self.audit.visible_public(c) or not c.permissions_for(member).view_channel:return None
                if not self.bot.is_ready() or g.unavailable or not self.audit.active():return None
                # Check source identity using the triggering message. No content retained.
                m=await c.fetch_message(int(r['message']))
                if m.author.id!=uid or m.author.bot or m.webhook_id or m.edited_at is not None:return None
                if not self.bot.is_ready() or g.unavailable or not self.audit.active():return None
                return self.store.automatic_warning(cid,self.bot.user.id,raw,c.id)
            except (discord.HTTPException,ValueError,TypeError,AttributeError,asyncio.TimeoutError,OSError) as exc:
                LOG.info('Automatic warning skipped for incident %s: %s',cid,type(exc).__name__)
                return None
