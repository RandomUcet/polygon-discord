"""Fresh, fail-closed authorization for editorial operations."""
import discord
from core import PUBLISH
from permission_audit import Role,effective,missing
from permission_audit_ui import acl

class PublicationAccess:
    def __init__(self,bot,guild,roles,channels):
        self.bot,self.guild,self.roles,self.channels=bot,guild,roles,channels
    async def snapshot(self,g,uids):
        if g.id!=self.guild or g.unavailable or not self.bot.is_ready():raise ValueError('Server nedostupný.')
        current=await self.bot.fetch_guild(g.id)
        if current.id!=g.id or current.owner_id!=g.owner_id:raise ValueError('Vlastnictví serveru se změnilo.')
        roles={r.id:Role(r.id,r.position,r.permissions.value,r.managed) for r in await g.fetch_roles()}
        if g.id not in roles:raise ValueError('Chybí výchozí role.')
        members={}
        for uid in dict.fromkeys([*uids,self.bot.user.id]):
            m=await g.fetch_member(uid)
            raw=getattr(m,'_roles',None)
            if m.id!=uid or raw is None or not set(raw)<=roles.keys():raise ValueError('Neúplné role člena.')
            if m.pending or m.is_timed_out() or m.bot!=(uid==self.bot.user.id):raise ValueError('Člen není dostupný.')
            members[uid]=set(raw)
        return current.owner_id,roles,members
    async def target(self,g,key,uids,snapshot=None):
        if key not in PUBLISH or not uids:raise ValueError('Neplatná služba.')
        if key not in self.channels:raise ValueError('Cílový kanál služby není aktivní.')
        owner,roles,members=snapshot if snapshot is not None else await self.snapshot(g,uids)
        if owner!=g.owner_id or g.id!=self.guild or g.unavailable:raise ValueError('Server se změnil.')
        allowed={self.roles[n] for n in PUBLISH[key][2] if n in self.roles}
        if not allowed or not allowed<=roles.keys():raise ValueError('Redakční role chybí.')
        c=await self.bot.fetch_channel(self.channels[key])
        if not isinstance(c,discord.TextChannel) or c.id!=self.channels[key] or c.guild.id!=g.id:raise ValueError('Cílový kanál nedostupný.')
        ow=acl(c)
        for uid in uids:
            if uid!=owner and not members[uid]&allowed:raise ValueError('Člen již nemá redakční roli.')
            if uid!=owner and missing(effective(roles,g.id,members[uid],uid,ow,False),('view_channel','send_messages')):raise ValueError('Člen nemá přístup do služby.')
        if missing(effective(roles,g.id,members[self.bot.user.id],self.bot.user.id,ow,False),('view_channel','send_messages','embed_links','read_message_history')):
            raise ValueError('Bot nemá potřebný přístup.')
        if not self.bot.is_ready() or g.unavailable or owner!=g.owner_id:raise ValueError('Server nedostupný.')
        return c
