"""Bot-owned publication identities. Store only snowflakes, never webhook URLs/tokens."""
import asyncio
import discord
from core import PUBLISH,snowflake
from design import service_icon_bytes

IDENTITIES={
 'news':'Polygon | Directorate',
 'brief':'Polygon | Observatory',
 'security':'Polygon | Security Radar',
 'journal':'Polygon | Lab Journal',
 'events':'Polygon | Events',
 'labaccess':'Polygon | Open Lab',
}

class PublicationHooks:
    def __init__(self,bot,state,channels):
        self.bot,self.state,self.channels=bot,state,channels
        self.lock=asyncio.Lock()
    def key(self,service):return 'publisher_'+service
    def pending(self,service):return 'publisher_pending_'+service
    def status(self,service):
        if self.state.get(self.key(service)):return 'Evidováno'
        if self.state.get(self.pending(service)):return 'Vyžaduje ověření'
        return 'Zprávy bota'
    def target(self,g,service):
        if g.id!=self.state.guild or service not in IDENTITIES:raise ValueError('Nesprávný server nebo služba.')
        c=g.get_channel(self.channels.get(service))
        if not isinstance(c,discord.TextChannel) or c.guild.id!=g.id:raise ValueError('Cílový kanál není dostupný.')
        return c
    async def lookup(self,g,service,wid):
        c=self.target(g,service)
        hooks=await asyncio.wait_for(c.webhooks(),timeout=10)
        w=next((x for x in hooks if x.id==wid),None)
        if not w or w.type!=discord.WebhookType.incoming or w.guild_id!=g.id or w.channel_id!=c.id or not w.user or w.user.id!=self.bot.user.id or not w.token or w.name!=IDENTITIES[service]:
            raise ValueError('Identita vydavatele nesouhlasí.')
        return w
    async def resolve(self,g,service,channel):
        wid=self.state.get(self.key(service))
        if wid is None:
            if self.state.get(self.pending(service)):raise ValueError('Vydavatel čeká na ověření.')
            return None
        if channel.id!=self.target(g,service).id or channel.guild.id!=g.id:raise ValueError('Cíl vydavatele nesouhlasí.')
        return await self.lookup(g,service,wid)
    async def provision(self,g,service):
        async with self.lock:
            c=self.target(g,service)
            wid=self.state.get(self.key(service))
            if wid:
                await self.lookup(g,service,wid)
                return 'Ověřeno'
            if self.state.get(self.pending(service)):return 'Přerušená inicializace; ověř ID'
            existing=await asyncio.wait_for(c.webhooks(),timeout=10)
            if any(w.name==IDENTITIES[service] for w in existing):raise ValueError('Existuje stejnojmenný webhook; automatické převzetí zakázáno.')
            avatar=service_icon_bytes(service)
            # Persist intent before Discord mutation. Never retry an uncertain create.
            self.state.put(self.pending(service),c.id)
            w=await asyncio.wait_for(c.create_webhook(name=IDENTITIES[service],avatar=avatar,reason='POLYGON: vlastník schválil identitu vydavatele'),timeout=20)
            verified=await self.lookup(g,service,w.id)
            self.state.put(self.key(service),verified.id)
            return 'Vytvořeno a ověřeno'
    async def refresh_avatar(self,g,service):
        """Explicitly refresh the avatar of an already verified bot-owned webhook."""
        async with self.lock:
            wid=self.state.get(self.key(service))
            if not wid:return 'Nepřipraveno'
            w=await self.lookup(g,service,wid)
            await asyncio.wait_for(w.edit(avatar=service_icon_bytes(service),reason='POLYGON: aktualizace ikony služby'),timeout=20)
            return 'Ikona aktualizována'
    async def attach(self,g,service,wid):
        async with self.lock:
            c=self.target(g,service)
            if self.state.get(self.key(service)) or self.state.get(self.pending(service))!=c.id:raise ValueError('Vydavatel nemá rozpracovanou inicializaci.')
            w=await self.lookup(g,service,snowflake(wid))
            self.state.put(self.key(service),w.id)
    @staticmethod
    async def send(channel,hook,**kwargs):
        # No fallback after an attempted send. Caller retains uncertainty.
        if hook is None:return await channel.send(**kwargs)
        return await hook.send(wait=True,**kwargs)
