"""Opt-in direct event notices; no unattended public posts."""
import asyncio,time,logging
import discord

LOG=logging.getLogger('polygon.event_notifications')
LABELS={'pending':'Čeká','sending':'Odesílá se','sent':'Odesláno','skipped':'Přeskočeno','unavailable':'DM nedostupná','uncertain':'Neověřené doručení'}
class NotificationService:
    def __init__(self,bot,guild,channel,store,enabled,clock=time.time):
        self.bot,self.guild,self.channel,self.store,self.enabled,self.clock=bot,guild,channel,store,enabled,clock
        self.lock=asyncio.Lock()
    async def recipient(self,g,r):
        if not self.channel:return None
        member=await g.fetch_member(int(r['member']))
        if member.bot or member.pending or member.is_timed_out():return None
        c=await self.bot.fetch_channel(self.channel)
        if not isinstance(c,discord.TextChannel) or c.guild.id!=g.id:return None
        # Current REST member and channel; refuse missing role IDs rather than relying on incomplete cache.
        role_ids=getattr(member,'_roles',None)
        if role_ids is None or not set(role_ids)<={x.id for x in member.roles}:return None
        p=c.permissions_for(member)
        return member if p.view_channel and p.read_message_history else None
    async def collect(self,g):
        if not self.enabled or not self.bot.installed or not self.bot.is_ready() or g.id!=self.guild.id or g.unavailable or self.lock.locked():return
        async with self.lock:
            self.store.plan(int(self.clock()))
            for r in self.store.due(int(self.clock())):
                if not self.bot.is_ready() or g.unavailable:break
                if not self.store.valid(r,int(self.clock())):
                    self.store.skip(r,int(self.clock()));continue
                try:member=await self.recipient(g,r)
                except discord.NotFound:
                    self.store.skip(r,int(self.clock()));continue
                except (discord.HTTPException,asyncio.TimeoutError,OSError):
                    # No send attempted. Back off so a broken recipient cannot starve the queue.
                    self.store.defer(r,int(self.clock()));continue
                if member is None:
                    self.store.skip(r,int(self.clock()));continue
                if not self.bot.is_ready() or g.unavailable:break
                now=int(self.clock())
                if not self.store.claim(r,now):continue
                text={
                    'reminder':'Blíží se začátek akce, na kterou máš rezervované místo.',
                    'promotion':'Uvolnilo se místo a tvoje registrace byla potvrzena.',
                    'cancelled':'Akce, na kterou ses registroval/a, byla zrušena.',
                }[r['kind']]
                # No event title, private location, reason or member list in DM.
                try:
                    m=await member.send(f"CYLAB | Akce #{r['event']}\n{text}\nAktuální stav: /akce moje na serveru CYLAB. Změna upozornění: /akce upozorneni.",allowed_mentions=discord.AllowedMentions.none())
                except discord.Forbidden:self.store.finish(r,'unavailable',int(self.clock()))
                except asyncio.CancelledError:
                    self.store.finish(r,'uncertain',int(self.clock()));raise
                except (discord.HTTPException,asyncio.TimeoutError,OSError):
                    self.store.finish(r,'uncertain',int(self.clock()))
                else:self.store.finish(r,'sent',int(self.clock()),m.id)
    def register(self,embed,respond,check_guild,*,member_verified=None):
        group=self.bot.tree.get_command('akce',guild=self.guild)
        system=self.bot.tree.get_command('system',guild=self.guild)
        if group is None or system is None:raise RuntimeError('Missing command groups')
        svc=self
        def eligible(i):
            return check_guild(i) and not i.user.bot
        @group.command(name='upozorneni',description='Nastavit dobrovolné soukromé zprávy k vlastním registracím')
        async def preference(i:discord.Interaction,povolit:bool|None=None):
            if not eligible(i):return await respond(i,'Nastavení není dostupné.')
            if povolit is True:
                c=i.guild.get_channel(svc.channel or 0)
                if (member_verified is not None and not member_verified(i)) or i.user.pending or i.user.is_timed_out() or not isinstance(c,discord.TextChannel) or not c.permissions_for(i.user).view_channel:
                    return await respond(i,'Povolení upozornění vyžaduje dokončené ověření a přístup do kalendáře.')
            if povolit is not None:svc.store.preference(i.user.id,povolit)
            enabled=svc.store.enabled(i.user.id)
            await respond(i,('Soukromá upozornění: povolena.' if enabled else 'Soukromá upozornění: vypnuta.')+
                ' Připomínka do hodiny před akcí, potvrzení místa z čekací listiny a zrušení akce. Můžeš kdykoliv vypnout. '+
                ('Doručování je aktivní; DM mohou být blokované.' if svc.enabled else 'Automatické doručování je nyní vypnuté konfigurací.'))
        @system.command(name='automatizace',description='Vlastník: stav doručovací fronty akcí')
        async def diagnostics(i:discord.Interaction):
            if not eligible(i) or i.user.id!=i.guild.owner_id or i.user.pending or i.user.is_timed_out():return await respond(i,'Přehled není dostupný.')
            await i.response.defer(ephemeral=True,thinking=True)
            try:m=await i.guild.fetch_member(i.user.id)
            except discord.HTTPException:return await respond(i,'Oprávnění nelze ověřit.')
            if m.id!=i.guild.owner_id or m.bot or m.pending or m.is_timed_out():return await respond(i,'Oprávnění již není dostupné.')
            e=embed('CYLAB | Doručování upozornění','Doručování '+('aktivní' if svc.enabled else 'vypnuté konfigurací')+'. Neověřené odeslání se automaticky neopakuje; stav akce je vždy v kalendáři.',0xE15C19,'OPERATIONS / AUTOMATION')
            counts=svc.store.counts()
            for k,label in LABELS.items():e.add_field(name=label,value=str(counts.get(k,0)))
            await i.followup.send(embed=e,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
        return group
