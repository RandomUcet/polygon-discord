import json,logging
from pathlib import Path
import discord
from discord import app_commands
from challenges import LEVELS,TOPICS,POINTS
from design import validate_embed
LEARNING_STATES={'ready':'Připraveno k řešení','locked':'Nejprve předchozí výzvy','solved':'Splněno','pending':'Čeká na hodnocení','staff':'Nesoutěžní výzva','closed':'Uzavřeno'}

def register(bot,guild,roles,channels,store,embed,respond,check_guild):
    group=app_commands.Group(name='vyzvy',description='Praktické vzdělávací výzvy Polygonu')
    none=discord.AllowedMentions.none()
    team={roles[k] for k in ('Education Team','Administrator') if k in roles}
    def read(i):
        if not check_guild(i) or i.user.bot or i.user.pending:return False
        c=i.guild.get_channel(channels.get('challenges',0))
        return isinstance(c,discord.ForumChannel) and c.permissions_for(i.user).view_channel
    def participate(i):return read(i) and not i.user.is_timed_out()
    def staff(i):return participate(i) and (i.user.id==i.guild.owner_id or bool(team & {r.id for r in i.user.roles}))
    def admin(i):return staff(i) and (i.user.id==i.guild.owner_id or roles.get('Administrator') in {r.id for r in i.user.roles})
    def safe(s,n=1000):
        return discord.utils.escape_mentions(discord.utils.escape_markdown(s,ignore_links=False)).replace('<','‹').replace('>','›')[:n]
    def card(r,private=False,member=None):
        e=embed(f"#{r['id']} · "+safe(r['title'],200),safe(r['task'],3000),0x83B9AA,'LEARNING / CHALLENGE')
        e.add_field(name='Obtížnost',value=LEVELS[r['level']]);e.add_field(name='Oblast',value=TOPICS[r['topic']])
        e.add_field(name='Body za uznané řešení',value=str(POINTS[r['level']]))
        e.add_field(name='Povolené prostředí',value=safe(r['scope']),inline=False)
        e.add_field(name='Bezpečnost',value='Pouze vlastní nebo výslovně povolené izolované prostředí. Žádné cizí účty, produkční cíle, tajné klíče ani osobní údaje. Discord výzva sama neuděluje přístup do CYLAB.',inline=False)
        prerequisites=store.prerequisites(r['id'],member)
        if prerequisites:
            e.add_field(name='Předchozí výzvy',value='\n'.join(('✓ ' if p['solved'] else '○ ')+f"#{p['id']} · "+safe(p['title'],180) for p in prerequisites),inline=False)
        if private:
            e.add_field(name='Interní hodnoticí kritéria',value=safe(r['rubric']),inline=False)
            if r['note']:e.add_field(name='Poznámka týmu',value=safe(r['note']),inline=False)
        return validate_embed(e)
    class Confirm(discord.ui.View):
        def __init__(self,uid,op,check):
            super().__init__(timeout=180);self.uid=uid;self.op=op;self.check=check;self.used=False
        @discord.ui.button(label='Potvrdit',style=discord.ButtonStyle.primary)
        async def confirm(self,i,button):
            if self.used or i.user.id!=self.uid or not self.check(i):return await respond(i,'Toto potvrzení není dostupné.')
            self.used=True;self.stop()
            try:msg=self.op(i)
            except ValueError as exc:return await respond(i,str(exc))
            await i.response.edit_message(content=msg,embed=None,view=None,allowed_mentions=none)
        @discord.ui.button(label='Zrušit',style=discord.ButtonStyle.secondary)
        async def cancel(self,i,button):
            if self.used or i.user.id!=self.uid:return await respond(i,'Toto potvrzení není dostupné.')
            self.used=True;self.stop();await i.response.edit_message(content='Změna zrušena.',embed=None,view=None)
    class Create(discord.ui.Modal,title='Připrav vzdělávací výzvu'):
        heading=discord.ui.TextInput(label='Název',max_length=100)
        task=discord.ui.TextInput(label='Zadání a očekávaný výsledek',style=discord.TextStyle.paragraph,max_length=1800)
        scope=discord.ui.TextInput(label='Výslovně povolené izolované prostředí',style=discord.TextStyle.paragraph,max_length=500)
        rubric=discord.ui.TextInput(label='Neveřejná kritéria hodnocení',style=discord.TextStyle.paragraph,max_length=1000)
        def __init__(self,uid,topic,level):
            super().__init__(timeout=300);self.uid=uid;self.topic=topic;self.level=level
        async def on_submit(self,i):
            if i.user.id!=self.uid or not staff(i):return await respond(i,'Formulář není dostupný.')
            try:r=store.create(i.user.id,self.heading.value,self.task.value,self.scope.value,self.rubric.value,self.topic,self.level)
            except ValueError as exc:return await respond(i,str(exc))
            await i.response.send_message('Koncept uložen. Jiný pedagog musí ověřit bezpečnost, oprávnění k prostředí a kritéria hodnocení.',embed=card(r,True),ephemeral=True,allowed_mentions=none)
    class Revise(discord.ui.Modal,title='Upravit koncept výzvy'):
        def __init__(self,uid,r):
            super().__init__(timeout=300);self.uid=uid;self.cid=r['id'];self.revision=r['revision']
            self.fields=[]
            for key,label,limit in (('title','Název',100),('task','Zadání a očekávaný výsledek',1800),('scope','Povolené prostředí',500),('rubric','Interní kritéria hodnocení',1000)):
                field=discord.ui.TextInput(label=label,default=r[key],max_length=limit,style=discord.TextStyle.short if key=='title' else discord.TextStyle.paragraph)
                self.fields.append(field);self.add_item(field)
        async def on_submit(self,i):
            if i.user.id!=self.uid or not staff(i):return await respond(i,'Formulář není dostupný.')
            try:r=store.revise(self.cid,i.user.id,self.revision,*(field.value for field in self.fields))
            except ValueError as exc:return await respond(i,str(exc))
            await i.response.send_message('Koncept upraven; čeká na nové nezávislé schválení.',embed=card(r,True),ephemeral=True,allowed_mentions=none)
    @group.command(name='upravit',description='Upravit vlastní koncept nebo vrácenou výzvu')
    async def revise(i:discord.Interaction,cislo:int):
        if not staff(i):return await respond(i,'Výzva není dostupná.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Výzva není dostupná.')
        if r['author']!=str(i.user.id) or r['status'] not in ('draft','returned'):return await respond(i,'Upravit lze jen vlastní nezveřejněný koncept.')
        await i.response.send_modal(Revise(i.user.id,r))
    @group.command(name='navaznost',description='Nastavit předchozí výzvy vlastního konceptu')
    async def prerequisites(i:discord.Interaction,cislo:int,prvni:int|None=None,druha:int|None=None,treti:int|None=None):
        if not staff(i):return await respond(i,'Výzva není dostupná.')
        try:
            r=store.get(cislo)
            store.set_prerequisites(cislo,i.user.id,[x for x in (prvni,druha,treti) if x is not None],r['revision'])
        except ValueError as exc:return await respond(i,str(exc))
        await i.response.send_message('Návaznost uložena. Bez zadaných předchozích výzev je koncept samostatný.',embed=card(store.get(cislo),True),ephemeral=True,allowed_mentions=none)
    @group.command(name='koncepty',description='Vlastní výzvy včetně vrácených konceptů')
    async def drafts(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):
        if not staff(i):return await respond(i,'Přehled není dostupný.')
        rows=store.listing('mine',strana,author=i.user.id)
        labels={'draft':'Čeká na schválení','returned':'Vráceno k úpravě','open':'Zveřejněno','retired':'Uzavřeno'}
        e=embed('Moje výzvy','Vrácený koncept otevři přes /vyzvy detail a uprav přes /vyzvy upravit.',0x83B9AA,'LEARNING / AUTHOR')
        for r in rows:e.add_field(name=f"#{r['id']} · "+safe(r['title'],180),value=labels[r['status']],inline=False)
        if not rows:e.add_field(name='Bez výzev',value='Vytvoř koncept přes /vyzvy pripravit.')
        await i.response.send_message(embed=e,ephemeral=True,allowed_mentions=none)
    class Submit(discord.ui.Modal,title='Odevzdej vlastní řešení'):
        answer=discord.ui.TextInput(label='Postup, výsledek a ověření',style=discord.TextStyle.paragraph,min_length=10,max_length=1800,placeholder='Vysvětli vlastní postup. Nevkládej hesla, klíče ani údaje z cizích systémů.')
        def __init__(self,uid,cid):
            super().__init__(timeout=300);self.uid=uid;self.cid=cid
        async def on_submit(self,i):
            if i.user.id!=self.uid or not participate(i) or staff(i):return await respond(i,'Formulář není dostupný.')
            try:aid=store.submit(self.cid,i.user.id,self.answer.value)
            except ValueError as exc:return await respond(i,str(exc))
            await respond(i,f'Řešení #{aid} je neveřejně uloženo. Hodnotitel poskytne zpětnou vazbu. Stav sleduj přes /vyzvy moje.')
    class Solve(discord.ui.View):
        def __init__(self,uid,cid):
            super().__init__(timeout=180);self.uid=uid;self.cid=cid
        @discord.ui.button(label='Odevzdat řešení',style=discord.ButtonStyle.primary)
        async def solve(self,i,button):
            if i.user.id!=self.uid or not participate(i) or staff(i):return await respond(i,'Formulář není dostupný.')
            if store.learning_state(self.cid,i.user.id)!='ready':return await respond(i,'Výzva ještě není připravena k odevzdání nebo už čeká na hodnocení.')
            await i.response.send_modal(Submit(self.uid,self.cid))
    @group.command(name='pripravit',description='Připravit koncept praktické výzvy')
    @app_commands.choices(oblast=[app_commands.Choice(name=v,value=k) for k,v in TOPICS.items()],obtiznost=[app_commands.Choice(name=v,value=k) for k,v in LEVELS.items()])
    async def create(i:discord.Interaction,oblast:app_commands.Choice[str],obtiznost:app_commands.Choice[str]):
        if not staff(i):return await respond(i,'Příprava je dostupná vzdělávacímu týmu.')
        await i.response.send_modal(Create(i.user.id,oblast.value,obtiznost.value))
    @group.command(name='schvalit',description='Nezávisle schválit nebo vrátit koncept výzvy')
    async def publish(i:discord.Interaction,cislo:int,schvalit:bool,duvod:str):
        if not staff(i):return await respond(i,'Výzva není dostupná.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Výzva není dostupná.')
        if r['status']!='draft' or r['author']==str(i.user.id):return await respond(i,'Posoudit lze pouze cizí koncept.')
        def op(j):
            store.publish(cislo,j.user.id,schvalit,duvod,expected=r['revision']);return 'Rozhodnutí uloženo.'
        await i.response.send_message('Ověř izolaci, oprávnění k prostředí, zadání bez úniku řešení a přiměřenost hodnocení. Schválením zpřístupníš zadání, nikoli hodnoticí kritéria.',embed=card(r,True),view=Confirm(i.user.id,op,staff),ephemeral=True,allowed_mentions=none)
    class Browse(discord.ui.View):
        def __init__(self,uid,rows,page,topic,level,ready_only):
            super().__init__(timeout=300);self.uid=uid
            if rows:
                pick=discord.ui.Select(placeholder='Otevřít výzvu',options=[discord.SelectOption(label=f"#{r['id']} · "+r['title'][:80],value=str(r['id']),description=LEARNING_STATES[r['learning_state']]) for r in rows])
                allowed={r['id'] for r in rows}
                async def selected(i):
                    if i.user.id!=uid or not read(i):return await respond(i,'Přehled není dostupný.')
                    cid=int(pick.values[0])
                    if cid not in allowed:return await respond(i,'Výzva není dostupná.')
                    await detail.callback(i,cid)
                pick.callback=selected;self.add_item(pick)
            for label,destination in [('Předchozí',page-1),('Další',page+1)]:
                if destination<1 or destination>100 or (destination>page and len(rows)<10):continue
                button=discord.ui.Button(label=label,style=discord.ButtonStyle.secondary,row=1)
                async def navigate(i,destination=destination):
                    if i.user.id!=uid:return await respond(i,'Přehled není dostupný.')
                    await browse(i,destination,topic,level,ready_only)
                button.callback=navigate;self.add_item(button)
        async def interaction_check(self,i):
            if i.user.id==self.uid and read(i):return True
            await respond(i,'Přehled není dostupný.');return False
    async def browse(i,page,topic,level,ready_only):
        if not read(i):return await respond(i,'Přehled není dostupný.')
        rows=store.learning(i.user.id,page,topic,level,ready_only)
        e=embed('Další krok' if ready_only else 'Vzdělávací výzvy',f'Strana {page} · '+('Výzvy, které můžeš začít řešit.' if ready_only else 'Vyber zadání. Návazné výzvy se odemknou uznáním předchozích řešení.'),0x83B9AA,'LEARNING / CHALLENGES')
        for r in rows:e.add_field(name=f"#{r['id']} · "+safe(r['title'],180),value=f"{LEVELS[r['level']]} · {TOPICS[r['topic']]} · {LEARNING_STATES[r['learning_state']]}",inline=False)
        if not rows:e.add_field(name='Žádné výzvy',value='V tomto přehledu nejsou další výzvy. Zkus jiné filtry nebo se vrať do katalogu.')
        await i.response.send_message(embed=validate_embed(e),view=Browse(i.user.id,rows,page,topic,level,ready_only),ephemeral=True,allowed_mentions=none)
    @group.command(name='prehled',description='Dostupné schválené výzvy')
    @app_commands.choices(oblast=[app_commands.Choice(name=v,value=k) for k,v in TOPICS.items()],obtiznost=[app_commands.Choice(name=v,value=k) for k,v in LEVELS.items()])
    async def listing(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1,oblast:app_commands.Choice[str]|None=None,obtiznost:app_commands.Choice[str]|None=None):
        await browse(i,strana,oblast.value if oblast else None,obtiznost.value if obtiznost else None,False)
    @group.command(name='cesta',description='Výzvy navazující na tvůj současný pokrok')
    @app_commands.choices(oblast=[app_commands.Choice(name=v,value=k) for k,v in TOPICS.items()])
    async def path(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1,oblast:app_commands.Choice[str]|None=None):
        if not participate(i) or staff(i):return await respond(i,'Vzdělávací cesta je určena účastníkům.')
        await browse(i,strana,oblast.value if oblast else None,None,True)
    @group.command(name='detail',description='Zadání výzvy a neveřejné odevzdání')
    async def detail(i:discord.Interaction,cislo:int):
        if not read(i):return await respond(i,'Výzva není dostupná.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Výzva není dostupná.')
        # Staff who can grade may see rubrics; staff cannot submit competitive attempts.
        private=staff(i)
        if r['status']!='open' and not private:return await respond(i,'Výzva není dostupná.')
        e=card(r,private,i.user.id)
        state=store.learning_state(cislo,i.user.id)
        if not private:e.add_field(name='Tvůj stav',value=LEARNING_STATES[state],inline=False)
        kw=dict(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
        if state=='ready' and participate(i) and not private:
            kw.update(view=Solve(i.user.id,cislo),content='Řešení a Discord ID jsou dostupné pověřeným hodnotitelům. Žebříček je dobrovolný; řešení se veřejně nepublikuje.')
        await i.response.send_message(**kw)
    @group.command(name='fronta',description='Koncepty výzev nebo řešení k posouzení')
    async def queue(i:discord.Interaction,reseni:bool=False,strana:app_commands.Range[int,1,100]=1):
        if not staff(i):return await respond(i,'Fronta není dostupná.')
        e=embed('Fronta hodnocení' if reseni else 'Koncepty výzev','Použij /vyzvy reseni nebo /vyzvy detail pro konkrétní záznam.',0x83B9AA,'LEARNING / REVIEW')
        for r in (store.attempts(pending=True,page=strana) if reseni else store.listing('draft',strana)):
            e.add_field(name=f"#{r['id']} · "+safe(r['title'],200),value=LEVELS[r['level']],inline=False)
        if not e.fields:e.add_field(name='Prázdná fronta',value='Žádné položky na této straně.')
        await i.response.send_message(embed=e,ephemeral=True,allowed_mentions=none)
    @group.command(name='moje',description='Tvoje odevzdaná řešení a stav hodnocení')
    async def mine(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):
        if not read(i):return await respond(i,'Přehled není dostupný.')
        e=embed('Moje řešení','Podrobnosti a zpětná vazba: /vyzvy reseni. Další doporučené výzvy: /vyzvy cesta.',0x83B9AA,'LEARNING / PROGRESS')
        counts,points,visible=store.progress(i.user.id)
        e.add_field(name='Tvůj pokrok',value=f'{points} bodů · {sum(counts.values())} uznaných výzev\n'+' · '.join(f'{LEVELS[k]}: {v}' for k,v in counts.items())+'\nŽebříček: '+('zveřejněno' if visible else 'skryto'),inline=False)
        labels={'pending':'Čeká na posouzení','accepted':'Uznáno','returned':'Vráceno','withdrawn':'Staženo'}
        for a in store.attempts(member=i.user.id,page=strana):e.add_field(name=f"#{a['id']} · "+safe(a['title'],200),value=labels[a['status']],inline=False)
        if len(e.fields)==1:e.add_field(name='Žádná řešení',value='Vyber výzvu přes /vyzvy prehled.')
        await i.response.send_message(embed=e,ephemeral=True,allowed_mentions=none)
    @group.command(name='reseni',description='Detail vlastního řešení nebo neveřejné hodnocení')
    async def attempt(i:discord.Interaction,cislo:int):
        if not read(i):return await respond(i,'Řešení není dostupné.')
        try:a=store.attempt(cislo);r=store.get(a['challenge'])
        except ValueError:return await respond(i,'Řešení není dostupné.')
        if a['member']!=str(i.user.id) and not staff(i):return await respond(i,'Řešení není dostupné.')
        e=embed(f"Řešení #{cislo} · "+safe(r['title'],180),safe(a['answer'],3000) or 'Text byl stažen.',0x83B9AA,'LEARNING / SUBMISSION')
        e.add_field(name='Stav',value={'pending':'Čeká na posouzení','accepted':'Uznáno','returned':'Vráceno','withdrawn':'Staženo'}[a['status']])
        if a['feedback']:e.add_field(name='Zpětná vazba',value=safe(a['feedback']),inline=False)
        if staff(i):e.add_field(name='Kritéria',value=safe(r['rubric']),inline=False)
        await i.response.send_message(embed=e,ephemeral=True,allowed_mentions=none)
    @group.command(name='ohodnotit',description='Posoudit cizí řešení s konkrétní zpětnou vazbou')
    async def grade(i:discord.Interaction,cislo:int,uznat:bool,zpetna_vazba:str):
        if not staff(i):return await respond(i,'Hodnocení není dostupné.')
        try:a=store.attempt(cislo)
        except ValueError:return await respond(i,'Řešení není dostupné.')
        if a['member']==str(i.user.id) or a['status']!='pending':return await respond(i,'Hodnotit lze pouze cizí čekající řešení.')
        def op(j):
            store.grade(cislo,j.user.id,uznat,zpetna_vazba);return 'Hodnocení uloženo. Člen jej uvidí v detailu řešení.'
        await i.response.send_message(('Uznat řešení' if uznat else 'Vrátit k dopracování')+f' #{cislo}?\n'+safe(zpetna_vazba),view=Confirm(i.user.id,op,staff),ephemeral=True,allowed_mentions=none)
    @group.command(name='stahnout',description='Stáhnout vlastní dosud neposouzené řešení')
    async def withdraw(i:discord.Interaction,cislo:int):
        if not participate(i):return await respond(i,'Řešení není dostupné.')
        def op(j):store.withdraw(cislo,j.user.id);return 'Text řešení byl odstraněn z aktivní evidence.'
        await i.response.send_message('Stáhnout vlastní čekající řešení? Zůstane minimální záznam o odevzdání; zálohy mohou obsahovat původní text.',view=Confirm(i.user.id,op,participate),ephemeral=True,allowed_mentions=none)
    @group.command(name='uzavrit',description='Ukončit výzvu bez dalších odevzdání')
    async def retire(i:discord.Interaction,cislo:int,duvod:str):
        if not staff(i):return await respond(i,'Výzva není dostupná.')
        def op(j):store.retire(cislo,j.user.id,duvod,admin(j));return 'Výzva uzavřena. Již odevzdaná řešení lze dokončit.'
        await i.response.send_message('Uzavření zastaví nová odevzdání; zachová již získané výsledky.',view=Confirm(i.user.id,op,staff),ephemeral=True,allowed_mentions=none)
    @group.command(name='zebricek',description='Dobrovolný žebříček uznaných řešení')
    async def board(i:discord.Interaction):
        if not read(i):return await respond(i,'Žebříček není dostupný.')
        e=embed('Polygon | Výzvy','Pouze dobrovolně zveřejněné výsledky. Body neudělují pravomoci ani přístup do laboratoře.',0xE6C57C,'LEARNING / SCOREBOARD')
        rows=store.scoreboard()
        if not rows:e.add_field(name='Výsledky',value='Zatím bez zveřejněných výsledků.',inline=False)
        for start in range(0,len(rows),5):
            e.add_field(name=f'Pořadí {start+1}–{min(start+5,len(rows))}',value='\n'.join(f"{n}. <@{r['member']}> · {r['points']} b · {r['solved']} výzev" for n,r in enumerate(rows[start:start+5],start+1)),inline=False)
        await i.response.send_message(embed=e,ephemeral=True,allowed_mentions=none)
    @group.command(name='viditelnost',description='Změnit dobrovolné zveřejnění výsledků v žebříčku')
    async def visibility(i:discord.Interaction,zverejnit:bool):
        if not participate(i):return await respond(i,'Volba není dostupná.')
        def op(j):store.visibility(j.user.id,zverejnit);return 'Viditelnost byla změněna.'
        await i.response.send_message('Zveřejnit Discord účet, součet bodů a počet uznaných výzev ostatním členům?' if zverejnit else 'Skrýt výsledky ze žebříčku? Tvoje hodnocení zůstane zachované.',view=Confirm(i.user.id,op,participate),ephemeral=True,allowed_mentions=none)
    class ChallengePanel(discord.ui.View):
        def __init__(self):super().__init__(timeout=None)
        @discord.ui.button(label='Prohlédnout výzvy',style=discord.ButtonStyle.primary,custom_id='polygon:challenges:browse:v1')
        async def browse(self,i,button):await listing.callback(i)
        @discord.ui.button(label='Můj pokrok',style=discord.ButtonStyle.secondary,custom_id='polygon:challenges:progress:v1')
        async def progress(self,i,button):await mine.callback(i)
    bot.tree.add_command(group,guild=guild)
    return group,ChallengePanel

PANEL_IDS={'polygon:challenges:browse:v1','polygon:challenges:progress:v1'}
SEED_TEXT='Pouze vlastní nebo výslovně povolené izolované cíle. Nepoužívej produkční systémy, cizí účty ani citlivá data.'
async def sync_challenge_panel(bot,g,installer,parent_id,view_factory):
    try:
        if not parent_id:return 'not-configured'
        state=json.loads((Path(installer)/'state'/f'{g.id}-server.json').read_text())
        tid=state.get('forums',{}).get('challenges')
        if not tid:return 'not-configured'
        if str(state.get('channels',{}).get('challenges'))!=str(parent_id):return 'state-mismatch'
        thread=await bot.fetch_channel(int(tid))
        if not isinstance(thread,discord.Thread) or thread.guild.id!=g.id or thread.parent_id!=parent_id or thread.owner_id!=bot.user.id:return 'unmanaged-thread'
        if thread.archived or thread.locked:return 'archived-or-locked'
        m=await thread.fetch_message(thread.id)
        if m.author.id!=bot.user.id or m.webhook_id is not None or m.content!=SEED_TEXT:return 'unmanaged-message'
        if any(not getattr(row,'children',None) for row in m.components):return 'custom-components-preserved'
        children=[child for row in m.components for child in row.children]
        ids={getattr(child,'custom_id',None) for child in children}
        if ids-PANEL_IDS or len(ids)!=len(children):return 'custom-components-preserved'
        if ids==PANEL_IDS:return 'already-current'
        await m.edit(view=view_factory(),allowed_mentions=discord.AllowedMentions.none())
        return 'updated'
    except (OSError,ValueError,TypeError,KeyError,AttributeError,discord.HTTPException):
        logging.getLogger('polygon.challenges').warning('Challenge panel unavailable; original forum preserved')
        return 'unavailable'

