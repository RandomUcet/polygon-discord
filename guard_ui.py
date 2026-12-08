"""Owner policy configuration and moderator incident review."""
import asyncio,sqlite3
import discord
from discord import app_commands
from guard import RULES,INCIDENT_STATES
from design import command_links,validate_embed

class GuardService:
    def __init__(self,bot,guild,audit,store,roles,member_events,content_events=False):
        self.bot,self.guild,self.audit,self.store,self.roles,self.member_events=bot,guild,audit,store,roles,member_events
        self.content_events=content_events
        self.staff={roles[k] for k in ('Administrator','Moderator') if k in roles}
    def message(self,m):
        if not self.audit.active() or not self.bot.installed or not self.bot.is_ready() or m.author.bot or m.webhook_id or not self.audit.visible_public(m.channel):return
        if not isinstance(m.author,discord.Member):return
        # Count distinct directly mentioned users and roles; everyone/here is a separate high-impact mention.
        count=len({x.id for x in m.mentions})+len({x.id for x in m.role_mentions})
        if m.mention_everyone:count=max(count,self.store.rules()['mentions']['threshold'])
        roles=[r.id for r in m.author.roles]
        ids=self.store.message(m.author.id,m.channel.id,m.id,roles,count)
        if self.content_events:
            self.store.link_message(m.author.id,m.channel.id,m.id,roles,m.content)
        return ids
    def edited(self,before,after):
        # Only cached, full public message edits. Never fetch uncached content.
        if not self.content_events or not self.audit.active() or not self.bot.installed or not self.bot.is_ready():return
        if not self.audit.visible_public(after.channel) or not self.audit.visible_public(before.channel):return
        if before.id!=after.id or before.channel.id!=after.channel.id or before.author.id!=after.author.id or not isinstance(after.author,discord.Member) or after.author.bot or after.webhook_id or before.webhook_id:return
        if not self.store.rules()['links']['enabled']:return
        if before.content==after.content:return
        return self.store.link_message(after.author.id,after.channel.id,after.id,[r.id for r in after.author.roles],after.content)
    def join(self,m):
        if self.member_events and self.audit.active() and self.bot.installed and self.bot.is_ready() and m.guild.id==self.guild.id and not m.bot:
            self.store.join(m.id,[r.id for r in m.roles])
    def register(self,embed,respond,check_guild):
        group=app_commands.Group(name='guard',description='Polygon Guard: pravidla a bezpečnostní incidenty')
        none=discord.AllowedMentions.none()
        def allowed(i,owner=False):
            if not check_guild(i) or i.user.bot or i.user.pending or i.user.is_timed_out():return False
            return i.user.id==i.guild.owner_id or (not owner and bool(self.staff&{r.id for r in i.user.roles}) and i.user.guild_permissions.moderate_members)
        async def verify(i,owner=False):
            if not allowed(i,owner):
                await respond(i,'Oprávnění není dostupné.');return False
            await i.response.defer(ephemeral=True,thinking=True)
            try:
                fresh=await asyncio.wait_for(self.bot.fetch_guild(i.guild.id),timeout=10)
                m=await asyncio.wait_for(i.guild.fetch_member(i.user.id),timeout=10)
                if fresh.id!=self.guild.id or fresh.owner_id!=i.guild.owner_id or m.id!=i.user.id or m.bot or m.pending or m.is_timed_out():raise ValueError()
                if m.id!=fresh.owner_id:
                    if owner:raise ValueError()
                    roles={r.id:r for r in await asyncio.wait_for(i.guild.fetch_roles(),timeout=10)}
                    raw=getattr(m,'_roles',None)
                    if raw is None or not set(raw)<=roles.keys() or not ({i.guild.id}|self.staff)<=roles.keys() or not (self.staff&set(raw)):raise ValueError()
                    bits=roles[i.guild.id].permissions.value
                    for rid in raw:bits|=roles[rid].permissions.value
                    p=discord.Permissions(bits)
                    if not (p.moderate_members or p.administrator):raise ValueError()
                return True
            except (discord.HTTPException,ValueError,asyncio.TimeoutError):
                await respond(i,'Aktuální oprávnění nelze ověřit.');return False
        @group.command(name='pravidla',description='Přehled pravidel a jejich skutečné aktivace')
        async def rules(i:discord.Interaction):
            if not await verify(i):return
            e=embed('Polygon | Guard','Pravidla generují signály. Vlastník může u zpráv výslovně povolit automatické evidované varování.',0xE18484,'OPERATIONS / GUARD')
            for k,r in self.store.rules().items():
                available=self.audit.active() and (k!='raid' or self.member_events) and (k!='links' or self.content_events)
                e.add_field(name=RULES[k][0],value=f"{'Povoleno' if r['enabled'] else 'Vypnuto'} · {'příjem událostí dostupný' if available else 'příjem neaktivní'}\nLimit {r['threshold']} / {r['window']} s · {r.get('reaction','signal')}",inline=False)
            e.add_field(name='Výjimky',value=str(len(self.store.exemptions())))
            totals=self.store.summary()
            e.add_field(name='Kapacita fronty',value=f"{totals['counts']['open']} / {totals['open_limit']} otevřených",inline=False)
            e.add_field(name='Signály nezapsané kvůli plné frontě',value=str(totals['dropped'])+' · kumulativní čítač',inline=False)
            await i.followup.send(embed=e,ephemeral=True,allowed_mentions=none)
        @group.command(name='nastavit',description='Vlastník: nastavit pravidlo v režimu detekce')
        @app_commands.choices(pravidlo=[app_commands.Choice(name=v[0],value=k) for k,v in RULES.items() if k!='links'])
        async def configure(i:discord.Interaction,pravidlo:app_commands.Choice[str],povolit:bool,limit:app_commands.Range[int,3,50],sekundy:app_commands.Range[int,1,300],potvrdit:bool=False):
            if not await verify(i,True):return
            if not potvrdit:return await respond(i,'Změna se uloží až s potvrdit:true. Reakce se nastavuje samostatně přes /guard reakce.')
            try:self.store.configure(pravidlo.value,povolit,limit,sekundy,i.user.id)
            except ValueError as exc:return await respond(i,str(exc))
            await respond(i,'Pravidlo uloženo. Pokud audit není aktivní, detekce neběží.')
        @group.command(name='odkazy',description='Vlastník: zapnout detekci domén ze seznamu Guard')
        async def links(i:discord.Interaction,povolit:bool,potvrdit:bool=False):
            if not await verify(i,True):return
            if povolit and not self.content_events:return await respond(i,'Nejprve je nutné výslovně povolit Message Content Intent a POLYGON_GUARD_LINKS=1.')
            if not potvrdit:return await respond(i,'Detekce zpracuje odkazy pouze ve vybraných veřejných kanálech. Neukládá obsah a neotevírá URL. Potvrď potvrdit:true.')
            self.store.configure('links',povolit,1,1,i.user.id)
            await respond(i,'Nastavení uloženo. Detekce vyžaduje aktivní audit; shoda vytváří pouze incident.')
        @group.command(name='domena',description='Vlastník: přidat nebo odebrat doménu včetně subdomén')
        async def edit_domain(i:discord.Interaction,domena:str,povolit:bool,potvrdit:bool=False):
            if not await verify(i,True):return
            if not potvrdit:return await respond(i,'Záznam platí pro celou doménu i její subdomény. Ověř rozsah a potvrď potvrdit:true.')
            try:host=self.store.domain_change(domena,povolit,i.user.id)
            except ValueError as exc:return await respond(i,str(exc))
            await respond(i,'Seznam domén aktualizován.')
        @group.command(name='domeny',description='Neveřejný přehled spravovaných domén')
        async def domains(i:discord.Interaction,strana:app_commands.Range[int,1,25]=1):
            if not await verify(i):return
            rows=self.store.domains()
            e=embed('Polygon | Rizikové domény','Lokální seznam nastavený vlastníkem. Nejde o globální reputační databázi ani důkaz podvodu.',0xE18484,'OPERATIONS / GUARD')
            for n,h in enumerate(rows[(strana-1)*20:strana*20],start=(strana-1)*20+1):
                e.add_field(name=f'#{n}',value=h.replace('.','[.]'),inline=False)
            if not e.fields:e.add_field(name='Seznam',value='Na této straně nejsou záznamy.')
            await i.followup.send(embed=e,ephemeral=True,allowed_mentions=none)
        @group.command(name='reakce',description='Vlastník: nastavit signál nebo automatické evidované varování')
        @app_commands.choices(pravidlo=[app_commands.Choice(name=RULES[k][0],value=k) for k in ('flood','mentions')],rezim=[app_commands.Choice(name='Pouze signál',value='signal'),app_commands.Choice(name='Evidované varování',value='warning')])
        async def reaction(i:discord.Interaction,pravidlo:app_commands.Choice[str],rezim:app_commands.Choice[str],potvrdit:bool=False):
            if not await verify(i,True):return
            if not potvrdit:return await respond(i,'Varování bude evidováno a člen se může odvolat. Nejvýše jedno automatické varování za 24 hodin. Žádné automatické timeouty. Potvrď potvrdit:true až po živém ověření.')
            try:self.store.reaction(pravidlo.value,rezim.value,i.user.id)
            except ValueError as exc:return await respond(i,str(exc))
            await respond(i,'Reakce uložena. Změna se týká pouze nových incidentů.')
        @group.command(name='vyjimka',description='Vlastník: přidat nebo odebrat výjimku pro roli či kanál')
        async def exemption(i:discord.Interaction,povolit:bool,role:discord.Role|None=None,kanal:discord.TextChannel|None=None,potvrdit:bool=False):
            if not await verify(i,True):return
            if (role is None)==(kanal is None):return await respond(i,'Vyber právě jednu roli nebo jeden kanál.')
            if not potvrdit:return await respond(i,'Změnu potvrď parametrem potvrdit:true.')
            if role is not None and (role.guild.id!=self.guild.id or role.is_default()):return await respond(i,'Výjimka pro @everyone není povolena.')
            if kanal is not None and not self.audit.visible_public(kanal):return await respond(i,'Výjimka je možná pouze pro sledovaný veřejný kanál.')
            try:self.store.exempt('role' if role else 'channel',(role or kanal).id,povolit,i.user.id)
            except ValueError as exc:return await respond(i,str(exc))
            await respond(i,'Výjimka uložena.')
        @group.command(name='vyjimky',description='Přehled nastavených výjimek')
        async def exceptions(i:discord.Interaction):
            if not await verify(i):return
            rows=sorted(self.store.exemptions())
            e=embed('Polygon | Výjimky','Výjimky se vztahují pouze na Guard, nikoliv na oprávnění či ruční moderaci.',0xE6C57C,'OPERATIONS / GUARD')
            for kind in ('role','channel'):
                ids=[v for k,v in rows if k==kind]
                for pos in range(0,len(ids),30):e.add_field(name=kind,value='\n'.join(ids[pos:pos+30]),inline=False)
            if not rows:e.add_field(name='Výjimky',value='Žádné.')
            await i.followup.send(embed=e,ephemeral=True,allowed_mentions=none)
        def incident_card(r):
            e=embed(f"Polygon | Incident #{r['id']}",RULES[r['rule']][0],0xE18484,'OPERATIONS / GUARD')
            e.add_field(name='Měření',value=f"{r['observed']} / {r['threshold']} · {r['window']} s")
            e.add_field(name='Stav',value=INCIDENT_STATES[r['state']])
            e.add_field(name='Zachyceno',value=f"<t:{r['created']}:F>")
            if r.get('resolved'):e.add_field(name='Posouzeno',value=f"<t:{r['resolved']}:F>")
            if r['subject']:e.add_field(name='Člen ID',value=r['subject'])
            if r['channel']:e.add_field(name='Kanál ID',value=r['channel'])
            if r['message']:e.add_field(name='Zpráva ID',value=r['message'])
            if r.get('minimized'):e.add_field(name='Minimalizace',value=f"<t:{r['minimized']}:D> · místní identifikátory odstraněny")
            if r['case_id']:e.add_field(name='Moderátorský případ',value=f"#{r['case_id']}")
            text='Ověř kontext v Discordu. **/guard uzavrit** uloží nezávislé posouzení. Případný zásah se připravuje zvlášť přes **/moderace zasah**.' if r['state']=='open' else 'Incident je již posouzený. Přehled nemění historické rozhodnutí.'
            e.add_field(name='Další postup',value=command_links(text,getattr(self.bot,'command_ids',{})),inline=False)
            return validate_embed(e)
        async def show_queue(i,page,state,rule,before,checked=False):
            if not checked and not await verify(i):return
            try:
                rows=self.store.list(page,state,rule,before,viewer=i.user.id)
                totals=self.store.summary()
            except (ValueError,sqlite3.Error):return await respond(i,'Evidenci nebo filtr nelze ověřit.')
            e=embed('Polygon | Incident Centre',f"{INCIDENT_STATES.get(state,'Všechny stavy')} · {RULES[rule][0] if rule else 'Všechna pravidla'} · strana {page}. Signál není důkazem porušení pravidel. Vlastní incidenty nejsou v pracovní frontě.",0xE18484,'OPERATIONS / GUARD')
            e.add_field(name='Celková fronta serveru',value=f"{totals['counts']['open']} / {totals['open_limit']} · nezapsáno při plné frontě: {totals['dropped']}",inline=False)
            for r in rows:
                e.add_field(name=f"#{r['id']} · {RULES[r['rule']][0]}",value=f"{INCIDENT_STATES[r['state']]} · {r['observed']} / {r['threshold']} · <t:{r['created']}:R>",inline=False)
            if not rows:e.add_field(name='Fronta',value='Žádné položky pro tento filtr.')
            await i.followup.send(embed=validate_embed(e),view=IncidentQueue(i.user.id,page,state,rule,before,rows),ephemeral=True,allowed_mentions=none)
        class IncidentQueue(discord.ui.View):
            def __init__(view,uid,page,state,rule,before,rows):
                super().__init__(timeout=300);view.used=False
                async def authorized(i):
                    if view.used or i.user.id!=uid:
                        await respond(i,'Tento přehled není dostupný.');return False
                    return await verify(i)
                if rows:
                    ids={r['id'] for r in rows}
                    pick=discord.ui.Select(placeholder='Otevřít incident',options=[discord.SelectOption(label=f"#{r['id']} · {RULES[r['rule']][0]}",value=str(r['id'])) for r in rows])
                    async def selected(i):
                        if not await authorized(i):return
                        try:
                            cid=int(pick.values[0])
                            if cid not in ids:raise ValueError()
                            matches=self.store.list(1,state,rule,None,viewer=uid,incident_id=cid)
                            if not matches:return await respond(i,'Incident již není v této frontě. Obnov přehled.')
                            card=incident_card(matches[0])
                        except (ValueError,sqlite3.Error,IndexError):return await respond(i,'Incident nelze ověřit.')
                        view.used=True;view.stop()
                        back=discord.ui.View(timeout=300)
                        button=discord.ui.Button(label='Zpět do přehledu',style=discord.ButtonStyle.secondary)
                        async def return_queue(j):
                            if j.user.id!=uid:return await respond(j,'Tento přehled není dostupný.')
                            back.stop();await show_queue(j,page,state,rule,before)
                        button.callback=return_queue;back.add_item(button)
                        await i.followup.send(embed=card,view=back,ephemeral=True,allowed_mentions=none)
                    pick.callback=selected;view.add_item(pick)
                refresh=discord.ui.Button(label='Obnovit',style=discord.ButtonStyle.secondary,row=1)
                async def reload(i):
                    if not await authorized(i):return
                    view.used=True;view.stop();await show_queue(i,page,state,rule,before,checked=True)
                refresh.callback=reload;view.add_item(refresh)
                if len(rows)==10:
                    older=discord.ui.Button(label='Starší incidenty',style=discord.ButtonStyle.secondary,row=1)
                    async def next_page(i):
                        if not await authorized(i):return
                        view.used=True;view.stop();await show_queue(i,1,state,rule,rows[-1]['id'],checked=True)
                    older.callback=next_page;view.add_item(older)
        @group.command(name='fronta',description='Neveřejná fronta a historie incidentů s filtry')
        @app_commands.choices(stav=[app_commands.Choice(name='Všechny stavy',value='all'),*[app_commands.Choice(name=v,value=k) for k,v in INCIDENT_STATES.items()]],pravidlo=[app_commands.Choice(name=v[0],value=k) for k,v in RULES.items()])
        async def queue(i:discord.Interaction,strana:app_commands.Range[int,1,200]=1,stav:app_commands.Choice[str]|None=None,pravidlo:app_commands.Choice[str]|None=None,pred:int|None=None):
            await show_queue(i,strana,stav.value if stav else 'open',pravidlo.value if pravidlo else None,pred)
        @group.command(name='detail',description='Neveřejný detail signálu bez kopie obsahu zprávy')
        async def detail(i:discord.Interaction,cislo:int):
            if not await verify(i):return
            try:
                rows=self.store.list(1,'all',viewer=i.user.id,incident_id=cislo)
                if not rows:return await respond(i,'Incident není dostupný.')
                e=incident_card(rows[0])
            except (ValueError,sqlite3.Error):return await respond(i,'Incident nelze ověřit.')
            await i.followup.send(embed=e,ephemeral=True,allowed_mentions=none)
        @group.command(name='minimalizovat',description='Vlastník: odstranit místní identifikátory starého nepotvrzeného incidentu')
        async def minimize(i:discord.Interaction,cislo:int,potvrdit:bool=False):
            if not await verify(i,True):return
            if not self.bot.installed or not self.audit.active():return await respond(i,'Vyžaduje aktivní audit a ověřenou instalaci.')
            try:
                fresh=await asyncio.wait_for(self.bot.fetch_guild(i.guild.id),timeout=10)
                if fresh.id!=self.guild.id or fresh.owner_id!=i.user.id:
                    raise ValueError('Aktuální vlastnictví nelze ověřit.')
                if not self.store.can_minimize(cislo):
                    raise ValueError('Pouze nepotvrzený incident uzavřený nejméně 90 dní, bez sankce, opatření nebo auditní ochrany.')
                if not potvrdit:return await respond(i,'Odstraní místní ID člena, kanálu, zprávy a posuzovatele. Měření a výsledek zůstanou. Auditní kopie a zálohy se nemění. Nevratnou změnu potvrď potvrdit:true až po schválení retenční politiky.')
                self.store.minimize(cislo,i.user.id)
            except ValueError as exc:return await respond(i,str(exc))
            except (discord.HTTPException,asyncio.TimeoutError):return await respond(i,'Aktuální vlastnictví nelze ověřit.')
            await respond(i,'Místní identifikátory odstraněny. Auditní kopie, Discord a zálohy nebyly změněny.')
        @group.command(name='uzavrit',description='Posoudit signál nebo propojit provedený moderátorský případ')
        @app_commands.choices(vysledek=[app_commands.Choice(name=n,value=k) for k,n in [('dismissed','Nepotvrzeno'),('confirmed','Potvrzeno bez sankce'),('linked','Propojit provedený zásah')]])
        async def resolve(i:discord.Interaction,cislo:int,vysledek:app_commands.Choice[str],pripad:int|None=None,potvrdit:bool=False):
            if not await verify(i):return
            if not potvrdit:return await respond(i,'Nejprve ověř kontext. Potvrď rozhodnutí parametrem potvrdit:true.')
            try:self.store.resolve(cislo,i.user.id,vysledek.value,pripad)
            except ValueError as exc:return await respond(i,str(exc))
            await respond(i,'Incident uzavřen. Tento příkaz neprovádí sankci.')
        self.bot.tree.add_command(group,guild=self.guild)
        return group
