"""Bot-owned publication identities. Store only snowflakes, never webhook URLs/tokens."""
import asyncio
import discord
from core import PUBLISH,snowflake
from design import BRAND_DIR,BRAND_FILES

IDENTITIES={
 'news':'CYLAB | Directorate',
 'brief':'CYLAB | Observatory',
 'security':'CYLAB | Security Radar',
 'journal':'CYLAB | Lab Journal',
 'events':'CYLAB | Events',
 'labaccess':'CYLAB | Open Lab',
}

SERVICE_ICON_FILES={
 'news':'directorate.png','brief':'observatory.png','security':'security.png',
 'journal':'journal.png','events':'events.png','labaccess':'labaccess.png',
}

def service_icon(service):
    """Only fixed, reviewed package paths; missing artwork is not a custom identity."""
    path=BRAND_DIR/'services'/SERVICE_ICON_FILES[service]
    return path.read_bytes() if path.is_file() else None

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
        if not w or w.type!=discord.WebhookType.incoming or w.guild_id!=g.id or w.channel_id!=c.id or not w.user or w.user.id!=self.bot.user.id or not w.token or w.name not in (IDENTITIES[service],IDENTITIES[service].replace('CYLAB','Polygon',1)):
            raise ValueError('Identita vydavatele nesouhlasí.')
        return w
    async def resolve(self,g,service,channel):
        wid=self.state.get(self.key(service))
        if wid is None:
            if self.state.get(self.pending(service)):raise ValueError('Vydavatel čeká na ověření.')
            return None
        if channel.id!=self.target(g,service).id or channel.guild.id!=g.id:raise ValueError('Cíl vydavatele nesouhlasí.')
        w=await self.lookup(g,service,wid)
        if w.name!=IDENTITIES[service]:raise ValueError('Vydavatel čeká na přejmenování na CYLAB.')
        return w
    async def provision(self,g,service):
        async with self.lock:
            c=self.target(g,service)
            wid=self.state.get(self.key(service))
            if wid:
                w=await self.lookup(g,service,wid)
                if w.name!=IDENTITIES[service]:
                    await asyncio.wait_for(w.edit(name=IDENTITIES[service],reason='CYLAB: schválené přejmenování vydavatele'),timeout=20)
                    w=await self.lookup(g,service,wid)
                    if w.name!=IDENTITIES[service]:raise ValueError('Přejmenování vydavatele nebylo ověřeno.')
                return 'Ověřeno'
            if self.state.get(self.pending(service)):return 'Přerušená inicializace; ověř ID'
            existing=await asyncio.wait_for(c.webhooks(),timeout=10)
            if any(w.name in (IDENTITIES[service],IDENTITIES[service].replace('CYLAB','Polygon',1)) for w in existing):raise ValueError('Existuje stejnojmenný webhook; automatické převzetí zakázáno.')
            avatar=service_icon(service) or (BRAND_DIR/BRAND_FILES['avatar']).read_bytes()
            # Persist intent before Discord mutation. Never retry an uncertain create.
            self.state.put(self.pending(service),c.id)
            w=await asyncio.wait_for(c.create_webhook(name=IDENTITIES[service],avatar=avatar,reason='CYLAB: vlastník schválil identitu vydavatele'),timeout=20)
            verified=await self.lookup(g,service,w.id)
            if verified.name!=IDENTITIES[service]:raise ValueError('Nový vydavatel nemá očekávaný název.')
            self.state.put(self.key(service),verified.id)
            return 'Vytvořeno a ověřeno'
    async def refresh_avatar(self,g,service):
        """Explicit owner-confirmed refresh of a verified current publisher only."""
        async with self.lock:
            self.target(g,service)
            wid=self.state.get(self.key(service))
            if not wid:return 'Nepřipraveno'
            w=await self.lookup(g,service,wid)
            if w.name!=IDENTITIES[service]:raise ValueError('Vydavatel čeká na přejmenování na CYLAB.')
            icon=service_icon(service)
            if icon is None:return 'Ikona služby zatím není v balíčku'
            updated=await asyncio.wait_for(w.edit(avatar=icon,reason='CYLAB: vlastník schválil aktualizaci ikony'),timeout=20)
            verified=await self.lookup(g,service,wid)
            if verified.name!=IDENTITIES[service] or not getattr(updated,'avatar',None) or verified.avatar!=updated.avatar:
                raise ValueError('Aktualizaci ikony nelze ověřit.')
            return 'Ikona aktualizována a ověřena'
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
