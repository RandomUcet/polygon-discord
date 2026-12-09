"""Dynamic voice rooms scoped to a dedicated managed category."""
import asyncio,logging,sqlite3
import discord
from discord import app_commands
from voice import room_name,CAPACITY,MODES
from design import TEAL,validate_embed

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
        self.verification_role=lambda:None
        self.member_verified=lambda g,m:True
    def base_acl(self,g,locked=False,*,mode=None,owner_id=None,access=None):
        # Preserve legacy ACL shape for default public/locked rooms without explicit member rules.
        out={g.me:discord.PermissionOverwrite(view_channel=True,connect=True,move_members=True,manage_channels=True)}
        if mode is None and not access:
            if locked:out[g.default_role]=discord.PermissionOverwrite(connect=False)
            return self.gated_acl(g,out,private=False)
        effective=mode or ('locked' if locked else 'public')
        if effective=='private':
            out[g.default_role]=discord.PermissionOverwrite(view_channel=False,connect=False)
        elif effective=='locked':
            out[g.default_role]=discord.PermissionOverwrite(connect=False)
        if owner_id is not None and (effective=='private' or (effective=='locked' and access)):
            out[discord.Object(id=int(owner_id),type=discord.Member)]=discord.PermissionOverwrite(view_channel=True,connect=True)
        for uid in (access or {}).get('allow',()):
            out[discord.Object(id=int(uid),type=discord.Member)]=discord.PermissionOverwrite(view_channel=True,connect=True)
        for uid in (access or {}).get('deny',()):
            ow=discord.PermissionOverwrite(view_channel=False,connect=False) if effective=='private' else discord.PermissionOverwrite(connect=False)
            out[discord.Object(id=int(uid),type=discord.Member)]=ow
        return self.gated_acl(g,out,private=effective=='private')
    def gated_acl(self,g,out,*,private):
        rid=self.verification_role()
        if rid is not None:
            ow=out.setdefault(g.default_role,discord.PermissionOverwrite())
            ow.view_channel=False
            if not private:out[discord.Object(id=rid,type=discord.Role)]=discord.PermissionOverwrite(view_channel=True)
        return out
    def settings_acl(self,g,settings):
        mode=settings['mode'];access=settings['access']
        if mode in ('public','locked') and not (access['allow'] or access['deny']):
            return self.base_acl(g,mode=='locked')
        return self.base_acl(g,mode=mode,owner_id=settings['owner'],access=access)
    def settings(self,g,c,r):
        return {'owner':r['owner'],'mode':self.room_mode(g,c,r),'access':self.store.access_list(r['key'])}
    def observed_settings(self,g,c,pending):
        actual=shape(c.overwrites)
        for settings in (pending['after'],pending['before']):
            if actual==shape(self.settings_acl(g,settings)):return settings
        raise ValueError('Práva místnosti neodpovídají původní ani požadované změně.')
    async def change_settings(self,g,c,r,after):
        before=self.settings(g,c,r)
        if before==after:return
        self.store.begin_change(r['key'],'acl',before,after)
        target=self.settings_acl(g,after)
        if shape(c.overwrites)==shape(target):
            self.store.reconcile_change(r['key'],after);return
        await asyncio.wait_for(c.edit(overwrites=target,reason='CYLAB voice access settings'),15)
        checked=await self.managed(g,r,allow_pending=True)
        if self.observed_settings(g,checked,self.store.pending(r['key']))!=after:raise ValueError('Změna práv čeká na ověření vlastníkem serveru.')
        self.store.reconcile_change(r['key'],after)
    def locked(self,g,c):
        actual=shape(c.overwrites)
        if actual==shape(self.base_acl(g)):return False
        if actual==shape(self.base_acl(g,True)):return True
        raise ValueError('Místnost má vlastní oprávnění. Bot je nepřepíše.')
    def room_mode(self,g,c,r):
        """Identify managed room ACL mode while rejecting any untracked custom overwrites."""
        actual=shape(c.overwrites)
        access=self.store.access_list(r['key'])
        owner_id=int(r['owner'])
        if not access['allow'] and not access['deny']:
            if actual==shape(self.base_acl(g,False)):return 'public'
            if actual==shape(self.base_acl(g,True)):return 'locked'
            if actual==shape(self.base_acl(g,mode='private',owner_id=owner_id)):return 'private'
            if actual==shape(self.base_acl(g,mode='locked',owner_id=owner_id,access={'allow':[],'deny':[]})):return 'locked'
        else:
            for candidate in ('public','locked','private'):
                if actual==shape(self.base_acl(g,mode=candidate,owner_id=owner_id,access=access)):
                    return candidate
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
                cat=await g.create_category(CATEGORY,overwrites=self.base_acl(g),reason='CYLAB Dynamic Voice')
                self.state.put('voice_category',cat.id)
            else:
                cat=await self.bot.fetch_channel(cid)
                if not isinstance(cat,discord.CategoryChannel) or cat.guild.id!=g.id or self.locked(g,cat):raise ValueError('Spravovaná kategorie není dostupná.')
            if not self.state.get('voice_entry'):
                if any(c.name==ENTRY and c.category_id==cat.id for c in channels):raise ValueError('Vstupní místnost stejného názvu už existuje. Nutná ruční kontrola.')
                entry=await g.create_voice_channel(ENTRY,category=cat,overwrites=self.base_acl(g),reason='CYLAB Dynamic Voice entry')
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
        if self.state.get('voice_category') and after.channel and getattr(after.channel,'category_id',None)==self.state.get('voice_category') and not self.member_verified(g,member):
            try:await member.move_to(None,reason='CYLAB: hlasové místnosti vyžadují ověření')
            except discord.HTTPException:LOG.warning('Unable to disconnect unverified voice member')
            return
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
                    c=await g.create_voice_channel(r['name'],category=cat,overwrites=self.base_acl(g),user_limit=8,reason='CYLAB temporary voice room')
                    self.store.attach(r['key'],c.id)
                    c=await self.managed(g,self.store.get(r['key']))
                fresh=await g.fetch_member(member.id)
                if (fresh.id in entry.voice_states and not fresh.bot and not fresh.pending and not fresh.is_timed_out()
                        and self.member_verified(g,fresh) and c.permissions_for(fresh).view_channel and c.permissions_for(fresh).connect):
                    await fresh.move_to(c,reason='CYLAB temporary voice room')
            except (ValueError,discord.HTTPException,AttributeError,asyncio.TimeoutError,sqlite3.Error):
                LOG.warning('Dynamic Voice entry could not be completed; pending reservation preserved')
    async def managed(self,g,r,allow_pending=False):
        if not r or not r['channel']:raise ValueError('Místnost není evidována.')
        p=self.store.pending(r['key'])
        if p and not allow_pending:raise ValueError('Místnost čeká na ověření vlastníkem serveru.')
        c=await asyncio.wait_for(self.bot.fetch_channel(int(r['channel'])),10)
        if not isinstance(c,discord.VoiceChannel) or c.id!=int(r['channel']) or c.guild.id!=g.id or c.category_id!=self.state.get('voice_category') or c.id==self.state.get('voice_entry'):
            raise ValueError('Místnost už není ve spravované kategorii.')
        if p and p['action']=='acl':self.observed_settings(g,c,p)
        else:self.room_mode(g,c,r)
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
                    await c.delete(reason='CYLAB empty temporary voice room')
                    self.store.forget(r['key'])
                except discord.NotFound:self.store.forget(r['key'])
                except discord.HTTPException:LOG.warning('Voice room cleanup unverified; will reconcile by known ID')
    def register(self):
        group=app_commands.Group(name='voice',description='Dočasné hlasové místnosti CYLAB')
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
            mode=svc.room_mode(g,c,r)
            if member.id not in c.voice_states and not (allow_remote_unlock and mode in ('locked','private')):
                raise ValueError('Ovládání je dostupné vlastníkovi přímo v jeho hlasové místnosti.')
            return g,c,r,member
        async def mutate(i,action,value):
            await ack(i)
            async with svc.lock:
                try:
                    g,c,r,m=await owner_context(i,allow_remote_unlock=(action=='lock' and value is False) or (action=='mode' and value=='public'))
                    access=svc.store.access_list(r['key'])
                    has_access=bool(access['allow'] or access['deny'])
                    if action in ('name','limit','lock','mode'):
                        cur_mode=svc.room_mode(g,c,r)
                        if action in ('lock','mode'):
                            after=('locked' if value else 'public') if action=='lock' else value
                            await svc.change_settings(g,c,r,{'owner':r['owner'],'mode':after,'access':access})
                            return await svc.respond(i,'Režim místnosti byl aktualizován.')
                        elif action=='name':
                            before=c.name;after=room_name(value);target_mode=cur_mode
                        else:
                            before=c.user_limit;after=value;target_mode=cur_mode
                        if before==after:return await svc.respond(i,'Místnost již má požadované nastavení.')
                        svc.store.begin_change(r['key'],action,before,after)
                        kwargs={'name':after} if action=='name' else {'user_limit':after}
                        await asyncio.wait_for(c.edit(**kwargs,reason='CYLAB room owner settings'),15)
                        checked=await svc.managed(g,r,allow_pending=True)
                        if action=='name':observed=checked.name
                        elif action=='limit':observed=checked.user_limit
                        elif action=='lock':observed=svc.room_mode(g,checked,r)!='public'
                        else:observed=svc.room_mode(g,checked,r)
                        if observed!=after:raise ValueError('Změnu nelze ověřit. Čeká na ruční kontrolu.')
                        svc.store.reconcile_change(r['key'],observed)
                    else:
                        target=await asyncio.wait_for(g.fetch_member(value),10)
                        if target.id!=value or target.bot or target.pending or target.is_timed_out() or target.id not in c.voice_states:
                            raise ValueError('Předat lze pouze přítomnému způsobilému členovi.')
                        if target.id==m.id:raise ValueError('Vyber jiného člena.')
                        cur_mode=svc.room_mode(g,c,r)
                        new_access={kind:[uid for uid in ids if uid!=str(target.id)] for kind,ids in access.items()}
                        await svc.change_settings(g,c,r,{'owner':str(target.id),'mode':cur_mode,'access':new_access})
                except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:
                    return await svc.respond(i,str(exc) if isinstance(exc,ValueError) else 'Změnu nelze ověřit. Zkontroluj místnost, neopakuj naslepo.')
            await svc.respond(i,'Změna byla provedena.')
        class RenameModal(discord.ui.Modal,title='Přejmenovat hlasovou místnost'):
            nazev=discord.ui.TextInput(label='Nový název místnosti (3–65 znaků)',min_length=3,max_length=65,placeholder='Např. Linux lab')
            async def on_submit(self,i):await mutate(i,'name',self.nazev.value)
        class LimitModal(discord.ui.Modal,title='Změnit kapacitu místnosti'):
            pocet=discord.ui.TextInput(label='Limit osob (0 = bez limitu, max 25)',min_length=1,max_length=2,placeholder='8')
            async def on_submit(self,i):
                try:val=int(self.pocet.value.strip())
                except ValueError:return await svc.respond(i,'Zadej celé číslo 0–25.')
                if not 0<=val<=25:return await svc.respond(i,'Limit musí být mezi 0 a 25.')
                await mutate(i,'limit',val)
        class Control(discord.ui.View):
            def __init__(self,uid):
                super().__init__(timeout=180);self.uid=uid
            async def act(self,i,value):
                if i.user.id!=self.uid:return await svc.respond(i,'Tento panel není tvůj.')
                await mutate(i,'lock',value)
            @discord.ui.button(label='Uzamknout vstup',style=discord.ButtonStyle.secondary,row=0)
            async def lock(self,i,button):await self.act(i,True)
            @discord.ui.button(label='Odemknout vstup',style=discord.ButtonStyle.success,row=0)
            async def unlock(self,i,button):await self.act(i,False)
            @discord.ui.button(label='Soukromý režim',style=discord.ButtonStyle.primary,row=0)
            async def private_mode(self,i,button):
                if i.user.id!=self.uid:return await svc.respond(i,'Tento panel není tvůj.')
                await mutate(i,'mode','private')
            @discord.ui.button(label='Přejmenovat',style=discord.ButtonStyle.secondary,row=1)
            async def rename_btn(self,i,button):
                if i.user.id!=self.uid:return await svc.respond(i,'Tento panel není tvůj.')
                await i.response.send_modal(RenameModal())
            @discord.ui.button(label='Limit',style=discord.ButtonStyle.secondary,row=1)
            async def limit_btn(self,i,button):
                if i.user.id!=self.uid:return await svc.respond(i,'Tento panel není tvůj.')
                await i.response.send_modal(LimitModal())
        @group.command(name='panel',description='Průvodce a ovládání vlastní hlasové místnosti')
        async def panel(i:discord.Interaction):
            if not eligible(i):return await svc.respond(i,'Služba není dostupná.')
            await ack(i)
            e=svc.embed('Dynamic Voice | Tvoje místnost','Vstup do kanálu pro vytvoření místnosti. Bot založí vlastní dočasný prostor a přesune tě do něj, pokud má potřebná oprávnění.',TEAL,'COMMUNITY / VOICE')
            entry=svc.state.get('voice_entry')
            e.add_field(name='Vstup',value=f'<#{entry}>' if entry else 'Služba čeká na aktivaci vlastníkem serveru.',inline=False)
            e.add_field(name='Ovládání',value='**/voice nazev** · **/voice limit** · **/voice rezim** · **/voice pristup** · **/voice predat** · **/voice prevzit**. Zámek brání novým připojením; soukromý režim skryje kanál běžným členům mimo povolený seznam.',inline=False)
            e.add_field(name='Životnost a soukromí',value='Prázdná místnost se po nejméně dvou minutách smaže. Bot nezaznamenává zvuk ani historii účasti. Správci serveru mohou omezení obejít.',inline=False)
            try:
                g,c,r,m=await owner_context(i,allow_remote_unlock=True)
            except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error):
                await i.followup.send(embed=validate_embed(e),ephemeral=True,allowed_mentions=svc.none);return
            mode=svc.room_mode(g,c,r)
            access=svc.store.access_list(r['key'])
            acc_info=f" · povoleno {len(access['allow'])}, zakázáno {len(access['deny'])}" if (access['allow'] or access['deny']) else ''
            e.add_field(name='Tvoje místnost',value=c.mention+'\n'+MODES.get(mode,mode)+f' · {len(c.voice_states)} připojených · limit {c.user_limit or "bez limitu"}'+acc_info,inline=False)
            await i.followup.send(embed=validate_embed(e),view=Control(i.user.id),ephemeral=True,allowed_mentions=svc.none)
        @group.command(name='nazev',description='Přejmenovat vlastní dočasnou místnost')
        async def rename(i:discord.Interaction,nazev:str):await mutate(i,'name',nazev)
        @group.command(name='limit',description='Změnit kapacitu vlastní místnosti (0 = bez limitu)')
        async def limit(i:discord.Interaction,pocet:app_commands.Range[int,0,25]):await mutate(i,'limit',pocet)
        @group.command(name='rezim',description='Přepnout režim vlastní místnosti (veřejná, uzamčená, soukromá)')
        @app_commands.choices(rezim=[app_commands.Choice(name=v,value=k) for k,v in MODES.items()])
        async def set_mode(i:discord.Interaction,rezim:app_commands.Choice[str]):await mutate(i,'mode',rezim.value)
        @group.command(name='pristup',description='Spravovat výslovný přístup člena do vlastní místnosti')
        @app_commands.choices(akce=[
            app_commands.Choice(name='Povolit vstup',value='allow'),
            app_commands.Choice(name='Odebrat výjimku',value='remove'),
            app_commands.Choice(name='Zakázat vstup',value='deny'),
            app_commands.Choice(name='Odpojit z místnosti',value='kick'),
        ])
        async def access_cmd(i:discord.Interaction,clen:discord.Member,akce:app_commands.Choice[str]):
            await ack(i)
            async with svc.lock:
                try:
                    g,c,r,m=await owner_context(i)
                    target=await asyncio.wait_for(g.fetch_member(clen.id),10)
                    if target.id!=clen.id or target.bot or target.id==m.id:
                        raise ValueError('Tuto akci nelze použít na sebe ani na bota.')
                    if akce.value in ('deny','kick') and (target.id==g.owner_id or target.guild_permissions.administrator):
                        raise ValueError('Správce nebo vlastníka serveru nelze tímto příkazem omezit.')
                    if akce.value=='kick':
                        if target.id not in c.voice_states:raise ValueError('Člen není v tvé místnosti připojen.')
                        await asyncio.wait_for(target.move_to(None,reason='CYLAB voice room owner disconnect'),10)
                        return await svc.respond(i,f'Člen <@{target.id}> byl odpojen z místnosti.')
                    if akce.value=='allow' and not svc.member_verified(g,target):raise ValueError('Člen musí nejprve dokončit komunitní ověření.')
                    cur_mode=svc.room_mode(g,c,r)
                    access=svc.store.propose_access(r['key'],target.id,None if akce.value=='remove' else akce.value)
                    await svc.change_settings(g,c,r,{'owner':r['owner'],'mode':cur_mode,'access':access})
                except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:
                    return await svc.respond(i,str(exc) if isinstance(exc,ValueError) else 'Přístup nelze ověřit.')
            await svc.respond(i,f'Přístup člena <@{clen.id}> byl aktualizován.')
        @group.command(name='predat',description='Předat místnost jinému přítomnému členovi')
        async def transfer(i:discord.Interaction,clen:discord.Member):await mutate(i,'transfer',clen.id)
        @group.command(name='prevzit',description='Převzít opuštěnou dočasnou místnost, pokud v ní vlastník už není')
        async def claim_room(i:discord.Interaction):
            if not eligible(i):return await svc.respond(i,'Služba není dostupná.')
            await ack(i)
            async with svc.lock:
                try:
                    g=i.guild;m=await asyncio.wait_for(g.fetch_member(i.user.id),10)
                    if m.id!=i.user.id or m.bot or m.pending or m.is_timed_out():raise ValueError('Služba není dostupná.')
                    await svc.objects(g)
                    target_room=None;target_channel=None
                    for r in svc.store.all():
                        if not r['channel'] or svc.store.pending(r['key']):continue
                        try:c=await svc.managed(g,r)
                        except (ValueError,discord.HTTPException,asyncio.TimeoutError):continue
                        if m.id in c.voice_states:
                            target_room=r;target_channel=c;break
                    if not target_room:raise ValueError('Pro převzetí musíš být přímo v dočasné hlasové místnosti.')
                    if int(target_room['owner']) in target_channel.voice_states:
                        raise ValueError('Současný vlastník je stále v místnosti. Může ji předat přes /voice predat.')
                    cur_mode=svc.room_mode(g,target_channel,target_room)
                    if cur_mode=='private':raise ValueError('Soukromou místnost může předat pouze její vlastník.')
                    access=svc.store.access_list(target_room['key'])
                    access={kind:[uid for uid in ids if uid!=str(m.id)] for kind,ids in access.items()}
                    await svc.change_settings(g,target_channel,target_room,{'owner':str(m.id),'mode':cur_mode,'access':access})
                except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:
                    return await svc.respond(i,str(exc) if isinstance(exc,ValueError) else 'Místnost nelze převzít.')
            await svc.respond(i,f'Převzal jsi vlastnictví místnosti {target_channel.mention}.')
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
                    if p['action']=='name':observed=c.name
                    elif p['action']=='limit':observed=c.user_limit
                    elif p['action']=='lock':observed=svc.room_mode(i.guild,c,r)!='public'
                    elif p['action']=='acl':observed=svc.observed_settings(i.guild,c,p)
                    else:observed=svc.room_mode(i.guild,c,r)
                    if type(observed) is not type(p['before']) or observed not in (p['before'],p['after']):raise ValueError('Skutečný stav neodpovídá původní ani požadované hodnotě. Bot nic nezmění.')
                    if not potvrdit:return await svc.respond(i,'Ověřen '+('požadovaný' if observed==p['after'] else 'původní')+' stav. Potvrď dokončení evidence přes potvrdit:true. Discord se nezmění.')
                    applied=svc.store.reconcile_change(klic,observed)
                except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:return await svc.respond(i,str(exc) if isinstance(exc,ValueError) else 'Stav nelze ověřit.')
            await svc.respond(i,'Evidence srovnána; '+('změna byla provedena.' if applied else 'změna se neprovedla.')+' Žádný další zásah do Discordu.')
        @group.command(name='pripojit-kanal',description='Vlastník připojí existující kanál k neověřené rezervaci po výpadku')
        async def adopt_channel(i:discord.Interaction,klic:str,kanal:discord.VoiceChannel,potvrdit:bool=False):
            if not eligible(i) or i.user.id!=i.guild.owner_id:return await svc.respond(i,'Pouze vlastník serveru.')
            await ack(i)
            async with svc.lock:
                if not await server_owner(i):return await svc.respond(i,'Oprávnění nelze ověřit.')
                try:
                    r=svc.store.get(klic)
                    if not r or r['channel']:raise ValueError('Rezervace nečeká na připojení kanálu.')
                    cat,entry=await svc.objects(i.guild)
                    c=await asyncio.wait_for(svc.bot.fetch_channel(kanal.id),10)
                    if not isinstance(c,discord.VoiceChannel) or c.id!=kanal.id or c.guild.id!=i.guild.id or c.category_id!=cat.id or c.id==entry.id:
                        raise ValueError('Kanál není ve spravované kategorii Dynamic Voice.')
                    if c.name!=r['name'] or svc.store.by_channel(c.id):
                        raise ValueError('Název nebo identita kanálu neodpovídá rezervaci.')
                    svc.locked(i.guild,c)
                    if not potvrdit:return await svc.respond(i,f'Kanál {c.mention} přesně odpovídá rezervaci `{klic}`. Potvrď připojení parametrem potvrdit:true.')
                    svc.store.attach(klic,c.id)
                except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:return await svc.respond(i,str(exc) if isinstance(exc,ValueError) else 'Kanál nelze ověřit.')
            await svc.respond(i,f'Kanál <#{kanal.id}> byl připojen k rezervaci `{klic}`.')
        @group.command(name='diagnostika',description='Vlastník serveru zkontroluje rezervace a spravované místnosti')
        async def diagnostic(i:discord.Interaction):
            if not eligible(i) or i.user.id!=i.guild.owner_id:return await svc.respond(i,'Diagnostika je dostupná vlastníkovi serveru.')
            await ack(i)
            if not await server_owner(i):return await svc.respond(i,'Oprávnění nelze ověřit.')
            e=svc.embed('Dynamic Voice | Evidence',f'Místnosti a rezervace: {len(svc.store.all())}/{CAPACITY}. Neověřené rezervace se automaticky neopakují.',TEAL,'OPERATIONS / VOICE')
            for r in svc.store.all():
                p=svc.store.pending(r['key'])
                mode=MODES.get(r.get('mode','public'),'Veřejná')
                e.add_field(name=f"{r['key']} · {mode}",value=f"Vlastník <@{r['owner']}> (`{r['owner']}`) · "+(f"<#{r['channel']}>" if r['channel'] else 'Neověřená rezervace (/voice pripojit-kanal nebo /voice uvolnit-rezervaci)')+(' · změna čeká na /voice overit-zmenu' if p else ''),inline=False)
            if not e.fields:e.add_field(name='Evidence',value='Žádné aktivní místnosti ani rezervace.')
            await i.followup.send(embed=validate_embed(e),ephemeral=True,allowed_mentions=svc.none)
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
                        raise ValueError('Kanál s tímto názvem existuje. Použij /voice pripojit-kanal nebo ruční kontrolu; bot jej nesmaže.')
                    svc.store.forget(klic)
                except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:return await svc.respond(i,str(exc) if isinstance(exc,ValueError) else 'Rezervaci nelze ověřit.')
            await svc.respond(i,'Rezervace byla uvolněna. Žádný kanál nebyl odstraněn.')
        svc.bot.tree.add_command(group,guild=svc.guild)
        return group
