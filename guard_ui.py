"""Owner policy configuration and moderator incident review."""
import asyncio,json,sqlite3
import discord
from discord import app_commands
from guard import RULES,INCIDENT_STATES,REACTION_LABELS,InviteTracker
from design import RED,GOLD,command_links,validate_embed
from core import MODERATION_STAFF

class GuardService:
    def __init__(self,bot,guild,audit,store,roles,member_events,content_events=False):
        self.bot,self.guild,self.audit,self.store,self.roles,self.member_events=bot,guild,audit,store,roles,member_events
        self.content_events=content_events
        self.staff={roles[k] for k in MODERATION_STAFF if k in roles}
        self.invites=InviteTracker()
    def message(self,m):
        if not self.audit.active() or not self.bot.installed or not self.bot.is_ready() or m.author.bot or m.webhook_id or not self.audit.visible_public(m.channel):return
        if not isinstance(m.author,discord.Member):return
        # Count distinct directly mentioned users and roles; everyone/here is a separate high-impact mention.
        count=len({x.id for x in m.mentions})+len({x.id for x in m.role_mentions})
        if m.mention_everyone:count=max(count,self.store.rules()['mentions']['threshold'])
        roles=[r.id for r in m.author.roles]
        ids=self.store.message(m.author.id,m.channel.id,m.id,roles,count)
        if self.content_events:
            content=getattr(m,'content','')
            self.store.link_message(m.author.id,m.channel.id,m.id,roles,content)
            if hasattr(self.store,'invite_message'):
                self.store.invite_message(m.author.id,m.channel.id,m.id,roles,content)
            if hasattr(self.store,'spam_message'):
                sid=self.store.spam_message(m.author.id,m.channel.id,m.id,roles,content)
                if sid is not None and isinstance(ids,list):ids.append(sid)
        return ids
    def edited(self,before,after):
        # Only cached, full public message edits. Never fetch uncached content.
        if not self.content_events or not self.audit.active() or not self.bot.installed or not self.bot.is_ready():return
        if not self.audit.visible_public(after.channel) or not self.audit.visible_public(before.channel):return
        if before.id!=after.id or before.channel.id!=after.channel.id or before.author.id!=after.author.id or not isinstance(after.author,discord.Member) or after.author.bot or after.webhook_id or before.webhook_id:return
        if before.content==after.content:return
        rules=self.store.rules()
        roles=[r.id for r in after.author.roles]
        out=None
        if rules.get('links',{}).get('enabled'):
            out=self.store.link_message(after.author.id,after.channel.id,after.id,roles,after.content)
        if rules.get('invites',{}).get('enabled') and hasattr(self.store,'invite_message'):
            inv_id=self.store.invite_message(after.author.id,after.channel.id,after.id,roles,after.content)
            if out is None:out=inv_id
        return out
    def join(self,m,invite_attr=None):
        if self.member_events and self.audit.active() and self.bot.installed and self.bot.is_ready() and m.guild.id==self.guild.id and not m.bot:
            age=None
            created=getattr(m,'created_at',None)
            if created is not None:
                try:age=max(0,(discord.utils.utcnow()-created).total_seconds()/86400)
                except (TypeError,ValueError):age=None
            kwargs={}
            if age is not None:kwargs['account_age_days']=age
            if invite_attr is not None:kwargs['invite_attr']=invite_attr
            if kwargs:self.store.join(m.id,[r.id for r in m.roles],**kwargs)
            else:self.store.join(m.id,[r.id for r in m.roles])
    async def refresh_invites(self,g):
        if not self.member_events or g is None or g.id!=self.guild.id or g.unavailable:return
        try:
            items=await asyncio.wait_for(g.invites(),timeout=10)
            self.invites.seed(items)
        except (discord.HTTPException,asyncio.TimeoutError,AttributeError):
            self.invites.reset()
    async def join_with_attribution(self,m):
        if not (self.member_events and self.audit.active() and self.bot.installed and self.bot.is_ready() and m.guild.id==self.guild.id and not m.bot):return
        attr=None
        if self.invites.ready and getattr(m.guild,'me',None) and m.guild.me.guild_permissions.manage_guild:
            try:
                items=await asyncio.wait_for(m.guild.invites(),timeout=8)
                attr=self.invites.attribute(items)
            except (discord.HTTPException,asyncio.TimeoutError,AttributeError):
                attr={'status':'unavailable'}
        self.join(m,invite_attr=attr)
    def register(self,embed,respond,check_guild):
        group=app_commands.Group(name='guard',description='CYLAB Guard: pravidla a bezpečnostní incidenty')
        none=discord.AllowedMentions.none()
        def allowed(i,owner=False):
            if not check_guild(i) or i.user.bot or i.user.pending or i.user.is_timed_out():return False
            return i.user.id==i.guild.owner_id or (not owner and bool(self.staff&{r.id for r in i.user.roles}) and i.user.guild_permissions.moderate_members)
        async def verify(i,owner=False):
            if not allowed(i,owner):
                await respond(i,'Oprávnění není dostupné.');return False
            if not i.response.is_done():await i.response.defer(ephemeral=True,thinking=True)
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
            e=embed('CYLAB | Guard','Pravidla generují signály. Vlastník může u zpráv výslovně povolit automatické evidované varování.',RED,'OPERATIONS / GUARD')
            for k,r in self.store.rules().items():
                available=self.audit.active() and (k!='raid' or self.member_events) and (k not in ('links','invites','spam') or self.content_events)
                react=REACTION_LABELS.get(r.get('reaction','signal'),r.get('reaction','signal'))
                e.add_field(name=RULES[k][0],value=f"{'Povoleno' if r['enabled'] else 'Vypnuto'} · {'příjem událostí dostupný' if available else 'příjem neaktivní'}\nLimit {r['threshold']} / {r['window']} s · {react}",inline=False)
            e.add_field(name='Výjimky',value=str(len(self.store.exemptions())))
            totals=self.store.summary()
            e.add_field(name='Kapacita fronty',value=f"{totals['counts']['open']} / {totals['open_limit']} otevřených",inline=False)
            e.add_field(name='Signály nezapsané kvůli plné frontě',value=str(totals['dropped'])+' · kumulativní čítač',inline=False)
            await i.followup.send(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
        @group.command(name='nastavit',description='Vlastník: nastavit pravidlo v režimu detekce')
        @app_commands.choices(pravidlo=[app_commands.Choice(name=v[0],value=k) for k,v in RULES.items() if k not in ('links','invites')])
        async def configure(i:discord.Interaction,pravidlo:app_commands.Choice[str],povolit:bool,limit:app_commands.Range[int,2,50],sekundy:app_commands.Range[int,1,300],potvrdit:bool=False):
            if not await verify(i,True):return
            if pravidlo.value=='spam' and povolit and not self.content_events:
                return await respond(i,'Detekce opakovaných zpráv vyžaduje výslovné povolení Message Content Intent a POLYGON_GUARD_LINKS=1.')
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
        @group.command(name='pozvanky',description='Vlastník: zapnout detekci Discord pozvánek ve veřejných kanálech')
        async def invite_rule(i:discord.Interaction,povolit:bool,potvrdit:bool=False):
            if not await verify(i,True):return
            if povolit and not self.content_events:return await respond(i,'Nejprve je nutné výslovně povolit Message Content Intent a POLYGON_GUARD_LINKS=1.')
            if not potvrdit:return await respond(i,'Detekce pozvánek pouze zaznamená incident bez ukládání kódu pozvánky. Potvrď potvrdit:true.')
            self.store.configure('invites',povolit,1,1,i.user.id)
            await respond(i,'Detekce pozvánek uložena. Shoda vytváří pouze incident k posouzení.')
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
            e=embed('CYLAB | Rizikové domény','Lokální seznam nastavený vlastníkem. Nejde o globální reputační databázi ani důkaz podvodu.',RED,'OPERATIONS / GUARD')
            for n,h in enumerate(rows[(strana-1)*20:strana*20],start=(strana-1)*20+1):
                e.add_field(name=f'#{n}',value=h.replace('.','[.]'),inline=False)
            if not e.fields:e.add_field(name='Seznam',value='Na této straně nejsou záznamy.')
            await i.followup.send(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
        @group.command(name='reakce',description='Vlastník: nastavit signál nebo automatické evidované varování')
        @app_commands.choices(pravidlo=[app_commands.Choice(name=RULES[k][0],value=k) for k in ('flood','mentions','spam')],rezim=[app_commands.Choice(name='Pouze signál',value='signal'),app_commands.Choice(name='Evidované varování',value='warning')])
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
            e=embed('CYLAB | Výjimky','Výjimky se vztahují pouze na Guard, nikoliv na oprávnění či ruční moderaci.',GOLD,'OPERATIONS / GUARD')
            for kind,label,fmt in (('role','Výjimky rolí','<@&{}>'),('channel','Výjimky kanálů','<#{}>')):
                ids=[v for k,v in rows if k==kind]
                for pos in range(0,len(ids),20):e.add_field(name=label,value='\n'.join(f'{fmt.format(v)} (`{v}`)' for v in ids[pos:pos+20]),inline=False)
            if not rows:e.add_field(name='Výjimky',value='Žádné.')
            await i.followup.send(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
        def incident_card(r):
            e=embed(f"CYLAB | Incident #{r['id']}",RULES[r['rule']][0],RED,'OPERATIONS / GUARD')
            e.add_field(name='Měření',value=f"{r['observed']} / {r['threshold']} · {r['window']} s")
            e.add_field(name='Stav',value=INCIDENT_STATES[r['state']])
            e.add_field(name='Zachyceno',value=f"<t:{r['created']}:F>")
            if r.get('resolved'):e.add_field(name='Posouzeno',value=f"<t:{r['resolved']}:F>")
            if r['subject']:e.add_field(name='Člen ID',value=f"<@{r['subject']}> (`{r['subject']}`)")
            if r['channel']:e.add_field(name='Kanál',value=f"<#{r['channel']}> (`{r['channel']}`)")
            if r['message']:e.add_field(name='Zpráva ID',value=r['message'])
            if r.get('meta'):
                try:
                    m=json.loads(r['meta'])
                    notes=[]
                    if m.get('new_accounts'):notes.append(f"Účty mladší 7 dní: {m['new_accounts']}")
                    if m.get('attributed_inviter'):
                        inv=m['attributed_inviter']
                        notes.append('Pozvánky: více zdrojů' if inv=='multiple' else f"Atribuovaný tvůrce pozvánky: <@{inv}>")
                    if m.get('flags'):
                        flag_names={'ip_literal':'IP adresa v URL','punycode_idn':'IDN/punycode doména','shortener':'zkracovač URL'}
                        notes.append('Indikátory: '+', '.join(flag_names.get(f,f) for f in m['flags']))
                    if notes:e.add_field(name='Kontextové indikátory',value='\n'.join(notes),inline=False)
                except (ValueError,TypeError):pass
            if r.get('minimized'):e.add_field(name='Minimalizace',value=f"<t:{r['minimized']}:D> · místní identifikátory odstraněny")
            if r['case_id']:e.add_field(name='Moderátorský případ',value=f"#{r['case_id']}")
            text='Ověř kontext v Discordu. Použij tlačítka níže nebo **/guard uzavrit**. Případný zásah se připravuje zvlášť přes **/moderace zasah**.' if r['state']=='open' else ('Propojené varování lze při omylu zrušit tlačítkem Falešně pozitivní nebo přes **/guard falesny-poplach**.' if r['state']=='linked' else 'Incident je již posouzený. Přehled nemění historické rozhodnutí.')
            e.add_field(name='Další postup',value=command_links(text,getattr(self.bot,'command_ids',{})),inline=False)
            return validate_embed(e)
        def incident_view(uid,r,back_args=None):
            v=discord.ui.View(timeout=300)
            if back_args is not None:
                page,state,rule,before=back_args
                button=discord.ui.Button(label='Zpět do přehledu',style=discord.ButtonStyle.secondary,row=1)
                async def return_queue(j):
                    if j.user.id!=uid:return await respond(j,'Tento přehled není dostupný.')
                    v.stop();await show_queue(j,page,state,rule,before)
                button.callback=return_queue;v.add_item(button)
            if r['state']=='open':
                for label,decision,style in (('Potvrdit bez sankce','confirmed',discord.ButtonStyle.primary),('Nepotvrzeno','dismissed',discord.ButtonStyle.secondary)):
                    btn=discord.ui.Button(label=label,style=style,row=0)
                    async def decide(j,dec=decision,lbl=label):
                        if j.user.id!=uid:return await respond(j,'Tento přehled není dostupný.')
                        if not await verify(j):return
                        confirm_v=discord.ui.View(timeout=180)
                        yes=discord.ui.Button(label=f'Potvrdit: {lbl}',style=discord.ButtonStyle.danger)
                        no=discord.ui.Button(label='Zrušit',style=discord.ButtonStyle.secondary)
                        async def run(k):
                            if k.user.id!=uid:return await respond(k,'Toto potvrzení není dostupné.')
                            if not await verify(k):return
                            confirm_v.stop()
                            try:self.store.resolve(r['id'],k.user.id,dec)
                            except ValueError as exc:return await respond(k,str(exc))
                            await respond(k,f"Incident #{r['id']} uzavřen: {INCIDENT_STATES[dec]}.")
                        async def cancel(k):
                            if k.user.id!=uid:return await respond(k,'Toto potvrzení není dostupné.')
                            confirm_v.stop();await k.response.edit_message(content='Rozhodnutí zrušeno.',embed=None,view=None)
                        yes.callback=run;no.callback=cancel;confirm_v.add_item(yes);confirm_v.add_item(no)
                        await j.followup.send(f"Opravdu uzavřít incident #{r['id']} jako **{lbl}**? Tento krok neprovádí sankci.",view=confirm_v,ephemeral=True,allowed_mentions=none)
                    btn.callback=decide;v.add_item(btn)
            if r['state'] in ('open','linked') and r['subject']!=str(uid):
                fp=discord.ui.Button(label='Falešně pozitivní',style=discord.ButtonStyle.danger,row=0)
                async def retract_prompt(j):
                    if j.user.id!=uid:return await respond(j,'Tento přehled není dostupný.')
                    modal=discord.ui.Modal(title=f"Falešně pozitivní #{r['id']}")
                    note_input=discord.ui.TextInput(label='Důvod zrušení signálu / varování',style=discord.TextStyle.paragraph,min_length=5,max_length=500,placeholder='Stručně vysvětli, proč šlo o falešně pozitivní vyhodnocení.')
                    modal.add_item(note_input)
                    async def on_submit(k):
                        if not await verify(k):return
                        try:inv_case=self.store.retract_false_positive(r['id'],k.user.id,note_input.value)
                        except ValueError as exc:return await respond(k,str(exc))
                        extra=f' Propojené varování #{inv_case} bylo zneplatněno.' if inv_case else ''
                        await respond(k,f"Incident #{r['id']} označen jako falešně pozitivní.{extra}")
                    modal.on_submit=on_submit
                    await j.response.send_modal(modal)
                fp.callback=retract_prompt;v.add_item(fp)
            return v
        async def show_queue(i,page,state,rule,before,checked=False):
            if not checked and not await verify(i):return
            try:
                rows=self.store.list(page,state,rule,before,viewer=i.user.id)
                totals=self.store.summary()
            except (ValueError,sqlite3.Error):return await respond(i,'Evidenci nebo filtr nelze ověřit.')
            e=embed('CYLAB | Incident Centre',f"{INCIDENT_STATES.get(state,'Všechny stavy')} · {RULES[rule][0] if rule else 'Všechna pravidla'} · strana {page}. Signál není důkazem porušení pravidel. Vlastní incidenty nejsou v pracovní frontě.",RED,'OPERATIONS / GUARD')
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
                            detail_v=incident_view(uid,matches[0],back_args=(page,state,rule,before))
                        except (ValueError,sqlite3.Error,IndexError):return await respond(i,'Incident nelze ověřit.')
                        view.used=True;view.stop()
                        await i.followup.send(embed=card,view=detail_v,ephemeral=True,allowed_mentions=none)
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
                v=incident_view(i.user.id,rows[0])
            except (ValueError,sqlite3.Error):return await respond(i,'Incident nelze ověřit.')
            await i.followup.send(embed=e,view=v,ephemeral=True,allowed_mentions=none)
        @group.command(name='falesny-poplach',description='Nezávisle označit falešně pozitivní incident a případně zneplatnit automatické varování')
        async def false_positive(i:discord.Interaction,cislo:int,duvod:str,potvrdit:bool=False):
            if not await verify(i):return
            if not potvrdit:return await respond(i,'Označí incident jako falešně pozitivní; u propojeného evidovaného varování jej atomicky zneplatní. Potvrď potvrdit:true.')
            try:inv_case=self.store.retract_false_positive(cislo,i.user.id,duvod)
            except ValueError as exc:return await respond(i,str(exc))
            extra=f' Propojené varování #{inv_case} bylo zneplatněno.' if inv_case else ''
            await respond(i,f'Incident #{cislo} označen jako falešně pozitivní.{extra}')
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
