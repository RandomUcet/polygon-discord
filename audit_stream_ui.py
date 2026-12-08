"""Owner-provisioned, bot-owned webhooks with strict private destinations."""
import asyncio,logging
import discord
from discord import app_commands
from audit_stream import STREAMS,FloodGuard

LOG=logging.getLogger('polygon.audit')
CATEGORY='━━・🔒 AUDIT & MODERATION・━━'
PUBLIC=('general','discussion','intro','show','off','development','projects')
NONE=discord.AllowedMentions.none()
EVENT_LABELS={'guard_links':'Odkaz na spravovanou rizikovou doménu','guard_invites':'Discord pozvánka ve veřejném kanálu','guard_spam':'Opakované zprávy (spam)','guard_false_positive':'Incident označen jako falešně pozitivní','guard_minimized':'Místní identifikátory incidentu minimalizovány','guard_domain_changed':'Změna seznamu domén','audit_uncertain_resolved':'Neověřený auditní záznam ručně uzavřen','false_positive_retracted':'Varování zrušeno jako falešně pozitivní','remedy_warning_invalidated':'Náprava: varování zneplatněno','remedy_timeout_inactive':'Náprava: timeout neaktivní','containment_requested':'Omezení tempa vyžádáno','containment_active':'Omezení tempa aktivní','containment_restoring':'Probíhá obnova tempa','containment_restored':'Původní tempo obnoveno','containment_external_change':'Omezení ukončeno (externí změna)','invite_created':'Pozvánka vytvořena','invite_deleted':'Pozvánka odstraněna','resource_published':'Znalostní zdroj schválen','resource_removed':'Znalostní zdroj odebrán','highlight_published':'Příspěvek zařazen do Starboardu','highlight_withdrawn':'Příspěvek odebrán ze Starboardu','role_permissions_changed':'Změna práv role','channel_permissions_changed':'Změna kanálových výjimek','state_ok':'Kontrola dostupnosti OK','state_down':'Závislost nedostupná','state_degraded':'Omezený provoz','state_unavailable':'Odpověď nelze ověřit','state_stale':'Neaktuální stav','state_configuration':'Neplatná konfigurace','state_verified':'Vydání ověřeno','state_completed':'Cyklus dokončen','state_failed':'Chyba cyklu','state_stopped':'Smyčka neběží','state_interrupted':'Cyklus přerušen','state_attention':'Doručování vyžaduje kontrolu','state_clear':'Bez evidovaných problémů doručení','guard_auto_warning':'Automatické evidované varování','guard_reaction_changed':'Změna automatické reakce','guard_flood':'Podezření na zahlcení','guard_mentions':'Hromadné zmínky','guard_raid':'Nárazový příchod členů','guard_dismissed':'Signál nepotvrzen','guard_confirmed':'Incident potvrzen bez sankce','guard_linked':'Incident propojen s provedeným zásahem','guard_rule_changed':'Změna pravidla Guard','guard_exemption_changed':'Změna výjimky Guard','warning_recorded':'Evidované varování','timeout_requested':'Timeout připraven k provedení','timeout_confirmed':'Timeout potvrzen','timeout_uncertain':'Timeout vyžaduje ověření','restart_uncertain':'Zásah přerušen restartem','manual_verified':'Zásah ručně potvrzen','manual_not_applied':'Zásah ručně označen jako neprovedený','appeal_submitted':'Podané odvolání','appeal_accepted':'Odvolání uznáno','appeal_upheld':'Rozhodnutí potvrzeno','registered':'Případ zaevidován','closed':'Případ uzavřen','reopened':'Případ znovu otevřen','message_edit':'Událost změny zprávy','message_delete':'Odstranění zprávy','bulk_delete':'Hromadné odstranění zpráv','voice_join':'Vstup do hlasové místnosti','voice_leave':'Odchod z hlasové místnosti','voice_move':'Přesun mezi místnostmi','member_join':'Příchod člena','member_leave':'Odchod člena','role_added':'Přidána role','role_removed':'Odebrána role','flood_signal':'Podezření na zahlcení zprávami'}
AUDIT_STATE_LABELS={'pending':'Čeká na odeslání','sending':'Odesílá se','sent':'Doručeno','uncertain':'Neověřené doručení','expired':'Expirováno / zahozeno','dropped':'Zahodilo se při plné frontě'}
COLORS={'invites':0xE15C19,'resources':0x313131,'ranking':0xE15C19,'infrastructure':0x313131,'automation':0x313131,'permissions':0xAB400D,'health':0x313131,'incidents':0xAB400D,'updates':0x313131,'warnings':0xAB400D,'reports':0xAB400D,'messages':0x313131,'voice':0x313131,'entrance':0x313131,'modlogs':0xAB400D,'roles':0xE15C19,'tickets':0xE15C19}

from permission_audit import AUDIT_READ,AUDIT_WRITE

def policy(g,staff,bot_member):
    deny=discord.PermissionOverwrite(view_channel=False)
    read=discord.PermissionOverwrite(**AUDIT_READ)
    write=discord.PermissionOverwrite(**AUDIT_WRITE)
    return {g.default_role:deny,bot_member:write,**{r:read for r in staff}}

def pairs(ows):
    return {x.id:tuple(p.value for p in ow.pair()) for x,ow in ows.items()}

class AuditService:
    def __init__(self,bot,guild,state,roles,channels,store,guard=False):
        self.bot,self.guild,self.state,self.roles,self.channels,self.store=bot,guild,state,roles,channels,store
        self.guard_enabled=guard;self.guard=FloodGuard();self.lock=asyncio.Lock()
        self.public={channels[k] for k in PUBLIC if k in channels}
        self.voice={channels[k] for k in ('lobby','after','talks','workroom') if k in channels}
    def active(self):return self.store.ready() and bool(self.state.get('audit_category'))
    def wanted(self,g):
        staff=[g.get_role(self.roles[k]) for k in ('Administrator','Moderator')]
        if g.me is None or any(r is None or r.is_default() for r in staff):raise ValueError('Chybí bezpečnostní role.')
        return policy(g,staff,g.me)
    def verify(self,g,ch,kind,parent=None):
        if not isinstance(ch,kind) or ch.guild.id!=self.guild.id or pairs(ch.overwrites)!=pairs(self.wanted(g)):
            raise ValueError('ACL auditního prostoru neodpovídá očekávání.')
        if parent is not None and ch.category_id!=parent:raise ValueError('Auditní kanál byl přesunut.')
        if ch.permissions_for(g.default_role).view_channel:raise ValueError('Auditní prostor není soukromý.')
    async def objects(self,g,stream):
        cat=await self.bot.fetch_channel(self.state.get('audit_category'))
        self.verify(g,cat,discord.CategoryChannel)
        ch=await self.bot.fetch_channel(self.state.get('audit_'+stream))
        self.verify(g,ch,discord.TextChannel,cat.id)
        hooks=await ch.webhooks()
        wid=self.state.get('audit_hook_'+stream)
        w=next((x for x in hooks if x.id==wid),None)
        if len(hooks)!=1 or not w or w.type!=discord.WebhookType.incoming or w.channel_id!=ch.id or w.guild_id!=g.id or not w.user or w.user.id!=self.bot.user.id or not w.token:
            raise ValueError('Spravovaný webhook nelze ověřit.')
        return ch,w
    async def provision(self,g):
        if g.id!=self.guild.id:raise ValueError('Nesprávný server.')
        async with self.lock:
            wanted=self.wanted(g)
            fresh=await g.fetch_channels()
            cid=self.state.get('audit_category')
            if cid:
                cat=await self.bot.fetch_channel(cid);self.verify(g,cat,discord.CategoryChannel)
            else:
                if any(c.name==CATEGORY for c in fresh):raise ValueError('Kolize názvu auditní kategorie; ruční kontrola.')
                cat=await g.create_category(CATEGORY,overwrites=wanted,reason='POLYGON audit setup')
                self.state.put('audit_category',cat.id)
                self.verify(g,await self.bot.fetch_channel(cat.id),discord.CategoryChannel)
            avatar=None
            if getattr(self.bot.user,'avatar',None) is not None:
                avatar=await self.bot.user.avatar.with_size(128).with_format('png').read()
                if len(avatar)>512*1024:raise ValueError('Avatar webhooku překročil limit.')
            for stream,(name,_) in STREAMS.items():
                key='audit_'+stream
                if self.state.get(key):
                    ch=await self.bot.fetch_channel(self.state.get(key));self.verify(g,ch,discord.TextChannel,cat.id)
                else:
                    if any(c.name==name and c.category_id==cat.id for c in fresh):raise ValueError('Kolize názvu auditního kanálu; ruční kontrola.')
                    ch=await g.create_text_channel(name,category=cat,overwrites=wanted,reason='POLYGON audit setup')
                    self.state.put(key,ch.id)
                    ch=await self.bot.fetch_channel(ch.id);self.verify(g,ch,discord.TextChannel,cat.id)
                hk='audit_hook_'+stream
                if not self.state.get(hk):
                    if await ch.webhooks():raise ValueError('Existující webhook vyžaduje ruční kontrolu.')
                    w=await ch.create_webhook(name='POLYGON · '+STREAMS[stream][1],avatar=avatar,reason='POLYGON audit setup')
                    self.state.put(hk,w.id)
                await self.objects(g,stream)
            self.store.start()
    def visible_public(self,ch):
        return isinstance(ch,discord.TextChannel) and ch.guild.id==self.guild.id and ch.id in self.public and ch.permissions_for(ch.guild.default_role).view_channel
    def message(self,m):
        if not self.active() or not self.guard_enabled or not self.bot.installed or m.author.bot or m.webhook_id or not self.visible_public(m.channel):return
        if self.guard.observe(m.author.id):self.store.record('reports','flood_signal',m.author.id,m.channel.id)
    def raw_message(self,p,event):
        if not self.active() or not self.bot.installed or p.guild_id!=self.guild.id or p.channel_id not in self.public:return
        ch=self.bot.get_channel(p.channel_id)
        if not self.visible_public(ch):return
        self.store.record('messages',event,subject=p.channel_id,object_id=p.message_id,actor=None)
    def bulk_message(self,p):
        if not self.active() or not self.bot.installed or p.guild_id!=self.guild.id or p.channel_id not in self.public:return
        if self.visible_public(self.bot.get_channel(p.channel_id)):
            self.store.record('messages','bulk_delete',subject=p.channel_id,object_id=len(p.message_ids))
    def voice_change(self,m,before,after):
        if not self.active() or not self.bot.installed or m.guild.id!=self.guild.id or m.bot or before.channel==after.channel:return
        # Public preconfigured rooms only. No private, temporary or internal room tracking.
        def allowed(c):return c is None or (c.id in self.voice and c.permissions_for(m.guild.default_role).view_channel)
        if not allowed(before.channel) or not allowed(after.channel):return
        self.store.record('voice','voice_join' if before.channel is None else 'voice_leave' if after.channel is None else 'voice_move',m.id,(after.channel or before.channel).id)
    def member_event(self,m,event):
        if self.active() and self.bot.installed and m.guild.id==self.guild.id and not m.bot:self.store.record('entrance',event,m.id)
    def roles_changed(self,before,after):
        if not self.active() or not self.bot.installed or after.guild.id!=self.guild.id or after.bot:return
        a={r.id for r in before.roles};b={r.id for r in after.roles}
        for role in sorted(a^b):self.store.record('roles','role_added' if role in b else 'role_removed',after.id,role)
    async def collect(self,g,embed):
        if not self.active() or not self.bot.installed or not self.bot.is_ready() or g.unavailable or self.lock.locked():return
        async with self.lock:
            self.store.project()
            rows=self.store.due();blocked=set()
            for r in rows:
                if not self.active() or not self.bot.is_ready() or g.unavailable:break
                key=r['stream']
                if key in blocked:continue
                try:ch,w=await self.objects(g,key)
                except (ValueError,TypeError,discord.HTTPException):
                    blocked.add(key);continue
                if not self.active() or not self.bot.is_ready() or g.unavailable:break
                if not self.store.claim(r):continue
                e=embed('Polygon | '+STREAMS[key][1],EVENT_LABELS.get(r['event'],'Auditní událost'),COLORS[key],'AUDIT / '+key.upper())
                e.add_field(name='Typ události',value=r['event'])
                e.add_field(name='Záznam',value=f"#{r['id']} · <t:{r['created']}:F>",inline=False)
                for k,label in [('subject','Člen / zdrojový kanál'),('object_id','Objekt / případ / počet'),('actor','Známý původce')]:
                    if r[k] is not None:e.add_field(name=label,value=r[k])
                if r['actor'] is None and key in ('messages','roles','invites','permissions'):e.add_field(name='Původce',value='Neověřen; z gateway události nelze určit odpovědnou osobu.',inline=False)
                if key=='reports':e.add_field(name='Posouzení',value='Automatický signál, nikoli potvrzené porušení. Aktuální rozhodnutí ověř v Incident Centre.',inline=False)
                try:m=await asyncio.wait_for(w.send(embed=e,wait=True,allowed_mentions=NONE),timeout=20)
                except asyncio.CancelledError:self.store.finish(r,'uncertain');raise
                except (discord.HTTPException,ValueError,OSError,asyncio.TimeoutError):
                    self.store.finish(r,'uncertain')
                else:
                    if getattr(m,'webhook_id',None)==w.id and getattr(getattr(m,'channel',None),'id',None)==ch.id and type(getattr(m,'id',None)) is int and m.id>0:
                        self.store.finish(r,'sent',(ch.id,w.id,m.id))
                    else:self.store.finish(r,'uncertain')
    def register(self,embed,respond,check_guild):
        group=self.bot.tree.get_command('system',guild=self.guild)
        @group.command(name='audit',description='Vlastník: stav auditní fronty a spravovaných webhooků')
        async def status(i:discord.Interaction):
            if not check_guild(i) or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():return await respond(i,'Pouze vlastník serveru.')
            e=embed('Polygon | Audit Centre','Soukromá evidence metadat. Aktivace: **/system audit-aktivovat**. Stav evidence není důkazem živého doručování.',0xE15C19,'OPERATIONS / AUDIT')
            e.add_field(name='Aktivace',value='Zapsána' if self.active() else 'Neaktivováno')
            e.add_field(name='Legacy Flood Guard',value='Signály povoleny' if self.guard_enabled else 'Vypnuto konfigurací')
            for k,v in sorted(self.store.counts().items()):e.add_field(name=AUDIT_STATE_LABELS.get(k,k),value=str(v))
            unc=self.store.uncertain_rows(5)
            if unc:
                e.add_field(name='Neověřené záznamy (ukázka)',value='\n'.join(f"#{r['id']} · {STREAMS.get(r['stream'],('',r['stream']))[1]} · {EVENT_LABELS.get(r['event'],r['event'])}" for r in unc)+'\nUzavři přes `/system audit-overit`.',inline=False)
            await i.response.send_message(embed=e,ephemeral=True,allowed_mentions=NONE)
        @group.command(name='audit-overit',description='Vlastník: ručně uzavřít neověřené doručení auditního záznamu')
        @app_commands.choices(vysledek=[app_commands.Choice(name='Doručeno v Discordu',value='sent'),app_commands.Choice(name='Nedoručeno / zahozeno',value='expired')])
        async def reconcile_audit(i:discord.Interaction,cislo:int,vysledek:app_commands.Choice[str],potvrdit:bool=False):
            if not check_guild(i) or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():return await respond(i,'Pouze vlastník serveru.')
            if not potvrdit:return await respond(i,'Nejprve zkontroluj cílový auditní kanál. Bot zprávu znovu neodešle. Potvrď potvrdit:true.')
            await i.response.defer(ephemeral=True,thinking=True)
            try:
                m=await i.guild.fetch_member(i.user.id)
                if m.id!=i.guild.owner_id or m.bot or m.pending or m.is_timed_out():raise ValueError('Oprávnění nelze ověřit.')
                async with self.lock:self.store.resolve_uncertain(cislo,i.user.id,vysledek.value)
            except (ValueError,discord.HTTPException) as exc:return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Oprávnění nelze ověřit.')
            await respond(i,f'Auditní záznam #{cislo} uzavřen: {AUDIT_STATE_LABELS.get(vysledek.value,vysledek.value)}.')
        @group.command(name='audit-aktivovat',description='Vlastník: vytvořit soukromé auditní kanály a webhooky')
        async def activate(i:discord.Interaction,potvrdit:bool=False):
            if not check_guild(i) or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():return await respond(i,'Pouze vlastník serveru.')
            if not self.bot.installed:return await respond(i,'Bot ještě není připraven.')
            if not potvrdit:return await respond(i,'Vytvoří nebo ověří všech sedmnáct soukromých kanálů a botem vlastněných webhooků. Nepřepisuje existující kanály. Po potvrzení začne sběr minimálních metadat. Administrator může soukromí obejít. Použij potvrdit:true až po schválení retence.')
            await i.response.defer(ephemeral=True,thinking=True)
            try:
                m=await i.guild.fetch_member(i.user.id)
                if m.id!=i.guild.owner_id or m.bot or m.pending or m.is_timed_out():raise ValueError('Oprávnění již není dostupné.')
                await self.provision(i.guild)
            except (ValueError,discord.HTTPException,TypeError) as exc:
                LOG.warning('Audit setup paused: %s',type(exc).__name__)
                return await respond(i,'Aktivace nedokončena. Existující ID jsou zachována; ověř práva, kolize a soukromí. Nic nemažeme.')
            await respond(i,'Auditní kategorie a webhooky ověřeny. Nové události budou evidovány; staré případy se zpětně neexportují.')
        @group.command(name='audit-pauza',description='Vlastník: zastavit sběr a doručování auditních logů')
        async def pause(i:discord.Interaction,potvrdit:bool=False):
            if not check_guild(i) or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():return await respond(i,'Pouze vlastník serveru.')
            if not potvrdit:return await respond(i,'Pozastaví nové logy, zahodí čekající doručení a ponechá existující kanály i záznamy. Potvrď potvrdit:true.')
            await i.response.defer(ephemeral=True,thinking=True)
            try:m=await i.guild.fetch_member(i.user.id)
            except discord.HTTPException:return await respond(i,'Oprávnění nelze ověřit.')
            if m.id!=i.guild.owner_id or m.bot or m.pending or m.is_timed_out():return await respond(i,'Oprávnění již není dostupné.')
            async with self.lock:self.store.pause()
            await respond(i,'Audit pozastaven. Existující logy nebyly smazány.')
        return group
