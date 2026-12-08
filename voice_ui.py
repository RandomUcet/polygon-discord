"""Dynamic voice rooms scoped to a dedicated managed category."""
import asyncio,logging,sqlite3
import discord
from discord import app_commands
from voice import room_name,CAPACITY

LOG=logging.getLogger('polygon.voice')
CATEGORY='━━・🎙 DYNAMIC VOICE・━━'
ENTRY='「➕」 Vytvořit místnost'

def shape(mapping):
    return {s.id:tuple(p.value for p in ow.pair()) for s,ow in mapping.items()}

class DynamicVoice:
    def __init__(self,bot,guild,state,store,embed,respond,check_guild):
        self.bot,self.guild,self.state,self.store=bot,guild,state,store
        self.embed,self.respond,self.check_guild=embed,respond,check_guild
        self.lock=asyncio.Lock()
        self.none=discord.AllowedMentions.none()
        self.store.reset_observations()
    def base_acl(self,g,locked=False):
        # No explicit grants to members or roles; public access uses guild-level permissions.
        # Only the bot's own member overwrite enables its technical access when locked.
        out={g.me:discord.PermissionOverwrite(view_channel=True,connect=True,move_members=True,manage_channels=True)}
        if locked:out[g.default_role]=discord.PermissionOverwrite(connect=False)
        return out
    def locked(self,g,c):
        actual=shape(c.overwrites)
        if actual==shape(self.base_acl(g)):return False
        if actual==shape(self.base_acl(g,True)):return True
        raise ValueError('Místnost má vlastní oprávnění. Bot je nepřepíše.')
    async def objects(self,g):
        cat_id,entry_id=self.state.get('voice_category'),self.state.get('voice_entry')
        if not cat_id or not entry_id:raise ValueError('Dynamic Voice zatím není aktivní.')
        cat=await asyncio.wait_for(self.bot.fetch_channel(cat_id),10);entry=await asyncio.wait_for(self.bot.fetch_channel(entry_id),10)
        if not isinstance(cat,discord.CategoryChannel) or not isinstance(entry,discord.VoiceChannel) or cat.id!=cat_id or entry.id!=entry_id or cat.guild.id!=g.id or entry.guild.id!=g.id or entry.category_id!=cat.id:
            raise ValueError('Konfigurace Dynamic Voice neodpovídá serveru.')
        if self.locked(g,cat) or self.locked(g,entry):raise ValueError('Vstupní místnost má změněná oprávnění.')
        return cat,entry
    async def install(self,g):
        async with self.lock:
            channels=await g.fetch_channels()
            cid=self.state.get('voice_category')
            if not cid:
                if any(c.name==CATEGORY for c in channels):raise ValueError('Kategorie stejného názvu už existuje. Správce musí ověřit její původ.')
                cat=await g.create_category(CATEGORY,overwrites=self.base_acl(g),reason='POLYGON Dynamic Voice')
                self.state.put('voice_category',cat.id)
            else:
                cat=await self.bot.fetch_channel(cid)
                if not isinstance(cat,discord.CategoryChannel) or cat.guild.id!=g.id or self.locked(g,cat):raise ValueError('Spravovaná kategorie není dostupná.')
            if not self.state.get('voice_entry'):
                if any(c.name==ENTRY and c.category_id==cat.id for c in channels):raise ValueError('Vstupní místnost stejného názvu už existuje. Nutná ruční kontrola.')
                entry=await g.create_voice_channel(ENTRY,category=cat,overwrites=self.base_acl(g),reason='POLYGON Dynamic Voice entry')
                self.state.put('voice_entry',entry.id)
            return await self.objects(g)
    async def joined(self,member,before,after):
        g=member.guild
        if g.id!=self.guild.id or not self.bot.installed:return
        if g.unavailable or not self.bot.is_ready():
            self.store.reset_observations();return
        if after.channel:
            room=self.store.by_channel(after.channel.id)
            if room:self.store.observe(room['key'],True)
        if member.bot or member.pending or member.is_timed_out():return
        entry_id=self.state.get('voice_entry')
        if not entry_id or not after.channel or after.channel.id!=entry_id or (before.channel and before.channel.id==entry_id):return
        async with self.lock:
            try:
                cat,entry=await self.objects(g)
                # Read live gateway state, not the stale event payload.
                if member.id not in entry.voice_states:return
                if not entry.permissions_for(member).connect:return
                existing=self.store.by_owner(member.id)
                if existing:
                    if not existing['channel']:return
                    c=await self.managed(g,existing)
                    if not c.permissions_for(member).connect:return
                else:
                    r=self.store.reserve(member.id)
                    c=await g.create_voice_channel(r['name'],category=cat,overwrites=self.base_acl(g),user_limit=8,reason='POLYGON temporary voice room')
                    self.store.attach(r['key'],c.id)
                    c=await self.managed(g,self.store.get(r['key']))
                fresh=await g.fetch_member(member.id)
                if (fresh.id in entry.voice_states and not fresh.bot and not fresh.pending and not fresh.is_timed_out()
                        and c.permissions_for(fresh).view_channel and c.permissions_for(fresh).connect):
                    await fresh.move_to(c,reason='POLYGON temporary voice room')
            except (ValueError,discord.HTTPException,AttributeError,asyncio.TimeoutError,sqlite3.Error):
                LOG.warning('Dynamic Voice entry could not be completed; pending reservation preserved')
    async def managed(self,g,r,allow_pending=False):
        if not r or not r['channel']:raise ValueError('Místnost není evidována.')
        p=self.store.pending(r['key'])
        if p and not allow_pending:raise ValueError('Místnost čeká na ověření vlastníkem serveru.')
        c=await asyncio.wait_for(self.bot.fetch_channel(int(r['channel'])),10)
        if not isinstance(c,discord.VoiceChannel) or c.id!=int(r['channel']) or c.guild.id!=g.id or c.category_id!=self.state.get('voice_category') or c.id==self.state.get('voice_entry'):
            raise ValueError('Místnost už není ve spravované kategorii.')
        self.locked(g,c)
        names=(p['before'],p['after']) if p and p['action']=='name' else (r['name'],)
        if c.name not in names:raise ValueError('Název místnosti byl změněn mimo bota. Nutná ruční kontrola.')
        return c
    async def sweep(self,g):
        if g.id!=self.guild.id:return
        if g.unavailable or not self.bot.is_ready():
            self.store.reset_observations();return
        async with self.lock:
            try:await self.objects(g)
            except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error):return
            for r in self.store.all():
                if not r['channel'] or self.store.pending(r['key']):continue
                try:c=await self.managed(g,r)
                except discord.NotFound:
                    self.store.forget(r['key']);continue
                except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error):continue
                # Voice state cache is populated by the non-privileged voice_states intent.
                if not self.store.observe(r['key'],bool(c.voice_states)):continue
                if g.unavailable or not self.bot.is_ready():
                    self.store.reset_observations();return
                if c.voice_states:
                    self.store.observe(r['key'],True);continue
                try:
                    await c.delete(reason='POLYGON empty temporary voice room')
                    self.store.forget(r['key'])
                except discord.NotFound:self.store.forget(r['key'])
                except discord.HTTPException:LOG.warning('Voice room cleanup unverified; will reconcile by known ID')
    def register(self):
        group=app_commands.Group(name='voice',description='Dočasné hlasové místnosti Polygonu')
        svc=self
        def eligible(i):
            return svc.check_guild(i) and svc.bot.installed and not i.user.bot and not i.user.pending and not i.user.is_timed_out()
        async def ack(i):
            if not i.response.is_done():await i.response.defer(ephemeral=True,thinking=True)
        async def owner_context(i,allow_remote_unlock=False):
            if not eligible(i):raise ValueError('Služba není dostupná.')
            g=i.guild;member=await asyncio.wait_for(g.fetch_member(i.user.id),10)
            if member.id!=i.user.id or member.bot or member.pending or member.is_timed_out():raise ValueError('Služba není dostupná.')
            await svc.objects(g)
            r=svc.store.by_owner(member.id)
            c=await svc.managed(g,r)
            if not c.permissions_for(member).view_channel:raise ValueError('Místnost není dostupná.')
            if member.id not in c.voice_states and not (allow_remote_unlock and svc.locked(g,c)):
                raise ValueError('Ovládání je dostupné vlastníkovi přímo v jeho hlasové místnosti.')
            return g,c,r,member
        async def mutate(i,action,value):
            await ack(i)
            async with svc.lock:
                try:
                    g,c,r,m=await owner_context(i,allow_remote_unlock=action=='lock' and value is False)
                    if action in ('name','limit','lock'):
                        before={'name':c.name,'limit':c.user_limit,'lock':svc.locked(g,c)}[action]
                        after=room_name(value) if action=='name' else value
                        if before==after:return await svc.respond(i,'Místnost již má požadované nastavení.')
                        svc.store.begin_change(r['key'],action,before,after)
                        kwargs={'name':{'name':after},'limit':{'user_limit':after},'lock':{'overwrites':svc.base_acl(g,after)}}[action]
                        await asyncio.wait_for(c.edit(**kwargs,reason='POLYGON room owner settings'),15)
                        checked=await svc.managed(g,r,allow_pending=True)
                        observed={'name':checked.name,'limit':checked.user_limit,'lock':svc.locked(g,checked)}[action]
                        if observed!=after:raise ValueError('Změnu nelze ověřit. Čeká na ruční kontrolu.')
                        svc.store.reconcile_change(r['key'],observed)
                    else:
                        target=await asyncio.wait_for(g.fetch_member(value),10)
                        if target.id!=value or target.bot or target.pending or target.is_timed_out() or target.id not in c.voice_states:
                            raise ValueError('Předat lze pouze přítomnému způsobilému členovi.')
                        svc.store.transfer(r['key'],m.id,target.id)
                except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:
                    return await svc.respond(i,str(exc) if isinstance(exc,ValueError) else 'Změnu nelze ověřit. Zkontroluj místnost, neopakuj naslepo.')
            await svc.respond(i,'Změna byla provedena.')
        class Control(discord.ui.View):
            def __init__(self,uid):
                super().__init__(timeout=180);self.uid=uid
            async def act(self,i,value):
                if i.user.id!=self.uid:return await svc.respond(i,'Tento panel není tvůj.')
                await mutate(i,'lock',value)
            @discord.ui.button(label='Uzamknout vstup',style=discord.ButtonStyle.secondary)
            async def lock(self,i,button):await self.act(i,True)
            @discord.ui.button(label='Odemknout vstup',style=discord.ButtonStyle.success)
            async def unlock(self,i,button):await self.act(i,False)
        @group.command(name='panel',description='Průvodce a ovládání vlastní hlasové místnosti')
        async def panel(i:discord.Interaction):
            if not eligible(i):return await svc.respond(i,'Služba není dostupná.')
            await ack(i)
            e=svc.embed('Dynamic Voice | Tvoje místnost','Vstup do kanálu pro vytvoření místnosti. Bot založí vlastní dočasný prostor a přesune tě do něj, pokud má potřebná oprávnění.',0x83B9AA,'COMMUNITY / VOICE')
            entry=svc.state.get('voice_entry')
            e.add_field(name='Vstup',value=f'<#{entry}>' if entry else 'Služba čeká na aktivaci vlastníkem serveru.',inline=False)
            e.add_field(name='Ovládání',value='**/voice nazev** · **/voice limit** · **/voice predat**. Zámek brání běžným novým připojením; přítomné členy neodpojí. Vlastník může zamčenou místnost odemknout i mimo ni přes tento panel. Správci mohou omezení obejít.',inline=False)
            e.add_field(name='Životnost a soukromí',value='Prázdná místnost se po nejméně dvou minutách smaže. Bot nezaznamenává zvuk ani historii účasti. Uzamčení není skrytí kanálu.',inline=False)
            try:
                g,c,r,m=await owner_context(i,allow_remote_unlock=True)
            except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error):
                await i.followup.send(embed=e,ephemeral=True,allowed_mentions=svc.none);return
            e.add_field(name='Tvoje místnost',value=c.mention+'\n'+('Uzamčena' if svc.locked(g,c) else 'Otevřena')+f' · {len(c.voice_states)} připojených · limit {c.user_limit or "bez limitu"}',inline=False)
            await i.followup.send(embed=e,view=Control(i.user.id),ephemeral=True,allowed_mentions=svc.none)
        @group.command(name='nazev',description='Přejmenovat vlastní dočasnou místnost')
        async def rename(i:discord.Interaction,nazev:str):await mutate(i,'name',nazev)
        @group.command(name='limit',description='Změnit kapacitu vlastní místnosti (0 = bez limitu)')
        async def limit(i:discord.Interaction,pocet:app_commands.Range[int,0,25]):await mutate(i,'limit',pocet)
        @group.command(name='predat',description='Předat místnost jinému přítomnému členovi')
        async def transfer(i:discord.Interaction,clen:discord.Member):await mutate(i,'transfer',clen.id)
        @group.command(name='aktivovat',description='Vlastník serveru aktivuje samostatnou kategorii Dynamic Voice')
        async def install(i:discord.Interaction,potvrdit:bool=False):
            if not eligible(i) or i.user.id!=i.guild.owner_id:return await svc.respond(i,'Pouze vlastník serveru může aktivovat službu.')
            if not potvrdit:return await svc.respond(i,'Aktivace vytvoří samostatnou kategorii a vstupní hlasový kanál. Existující kanály nezmění. Spusť příkaz s potvrdit:true.')
            await ack(i)
            try:
                if not await server_owner(i):raise ValueError('Oprávnění nelze ověřit.')
                if not i.guild.me.guild_permissions.manage_channels or not i.guild.me.guild_permissions.move_members:raise ValueError('Bot potřebuje Manage Channels a Move Members.')
                cat,entry=await svc.install(i.guild)
            except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:return await svc.respond(i,str(exc) if isinstance(exc,ValueError) else 'Aktivaci nelze ověřit. Před opakováním zkontroluj stav.')
            await svc.respond(i,f'Služba je aktivní. Vstup: {entry.mention}.')
        async def server_owner(i):
            if not eligible(i) or i.user.id!=i.guild.owner_id:return False
            try:
                fresh=await asyncio.wait_for(svc.bot.fetch_guild(i.guild.id),10)
                m=await asyncio.wait_for(i.guild.fetch_member(i.user.id),10)
                return fresh.id==svc.guild.id and fresh.owner_id==i.guild.owner_id==m.id==i.user.id and not m.bot and not m.pending and not m.is_timed_out()
            except (discord.HTTPException,asyncio.TimeoutError):return False
        @group.command(name='overit-zmenu',description='Vlastník ověří rozpracované nastavení hlasové místnosti')
        async def reconcile(i:discord.Interaction,klic:str,potvrdit:bool=False):
            if not eligible(i) or i.user.id!=i.guild.owner_id:return await svc.respond(i,'Pouze vlastník serveru.')
            await ack(i)
            async with svc.lock:
                if not await server_owner(i):return await svc.respond(i,'Oprávnění nelze ověřit.')
                try:
                    r=svc.store.get(klic);p=svc.store.pending(klic)
                    if not r or not p:raise ValueError('Žádná rozpracovaná změna.')
                    await svc.objects(i.guild)
                    c=await svc.managed(i.guild,r,allow_pending=True)
                    observed={'name':c.name,'limit':c.user_limit,'lock':svc.locked(i.guild,c)}[p['action']]
                    if type(observed) is not type(p['before']) or observed not in (p['before'],p['after']):raise ValueError('Skutečný stav neodpovídá původní ani požadované hodnotě. Bot nic nezmění.')
                    if not potvrdit:return await svc.respond(i,'Ověřen '+('požadovaný' if observed==p['after'] else 'původní')+' stav. Potvrď dokončení evidence přes potvrdit:true. Discord se nezmění.')
                    applied=svc.store.reconcile_change(klic,observed)
                except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:return await svc.respond(i,str(exc) if isinstance(exc,ValueError) else 'Stav nelze ověřit.')
            await svc.respond(i,'Evidence srovnána; '+('změna byla provedena.' if applied else 'změna se neprovedla.')+' Žádný další zásah do Discordu.')
        @group.command(name='diagnostika',description='Vlastník serveru zkontroluje rezervace a spravované místnosti')
        async def diagnostic(i:discord.Interaction):
            if not eligible(i) or i.user.id!=i.guild.owner_id:return await svc.respond(i,'Diagnostika je dostupná vlastníkovi serveru.')
            await ack(i)
            if not await server_owner(i):return await svc.respond(i,'Oprávnění nelze ověřit.')
            e=svc.embed('Dynamic Voice | Evidence',f'Místnosti a rezervace: {len(svc.store.all())}/{CAPACITY}. Neověřené rezervace se automaticky neopakují.',0x83B9AA,'OPERATIONS / VOICE')
            for r in svc.store.all():
                p=svc.store.pending(r['key'])
                e.add_field(name=r['key'],value=f"Vlastník {r['owner']} · "+(f"<#{r['channel']}>" if r['channel'] else 'Neověřená rezervace')+(' · změna čeká na /voice overit-zmenu' if p else ''),inline=False)
            await i.followup.send(embed=e,ephemeral=True,allowed_mentions=svc.none)
        @group.command(name='uvolnit-rezervaci',description='Vlastník ověří a odstraní rezervaci bez vytvořeného kanálu')
        async def release(i:discord.Interaction,klic:str):
            if not eligible(i) or i.user.id!=i.guild.owner_id:return await svc.respond(i,'Pouze vlastník serveru.')
            await ack(i)
            async with svc.lock:
                if not await server_owner(i):return await svc.respond(i,'Oprávnění nelze ověřit.')
                r=svc.store.get(klic)
                if not r or r['channel']:return await svc.respond(i,'Tato rezervace není dostupná.')
                try:
                    cat,entry=await svc.objects(i.guild)
                    if any(c.name==r['name'] for c in await i.guild.fetch_channels()):
                        raise ValueError('Kanál s tímto názvem existuje. Nejdříve ověř jeho původ; bot jej nepřevezme ani nesmaže.')
                    svc.store.forget(klic)
                except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:return await svc.respond(i,str(exc) if isinstance(exc,ValueError) else 'Rezervaci nelze ověřit.')
            await svc.respond(i,'Rezervace byla uvolněna. Žádný kanál nebyl odstraněn.')
        svc.bot.tree.add_command(group,guild=svc.guild)
        return group
