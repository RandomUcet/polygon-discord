import asyncio,json,logging
from pathlib import Path
import discord
from discord import app_commands
from challenges import LEVELS,TOPICS,POINTS,PATHS,LAB_ENVS,LAB_STATES,EXTERNAL_PLATFORMS,CylabCtfBoundary
from design import TEAL,GOLD,command_links,validate_embed

def register(bot,guild,roles,channels,store,embed,respond,check_guild):
    group=app_commands.Group(name='vyzvy',description='Praktické vzdělávací výzvy a Open Lab CYLAB')
    none=discord.AllowedMentions.none()
    team={roles[k] for k in ('Education Team','Administrator') if k in roles}
    lab_team={roles[k] for k in ('Infrastructure','Education Team','Administrator') if k in roles}
    def read(i):
        if not check_guild(i) or i.user.bot or i.user.pending:return False
        c=i.guild.get_channel(channels.get('challenges',0))
        return isinstance(c,discord.ForumChannel) and c.permissions_for(i.user).view_channel
    def participate(i):return read(i) and not i.user.is_timed_out()
    def staff(i):return participate(i) and (i.user.id==i.guild.owner_id or bool(team & {r.id for r in i.user.roles}))
    def lab_staff(i):return participate(i) and (i.user.id==i.guild.owner_id or bool(lab_team & {r.id for r in i.user.roles}))
    def admin(i):return staff(i) and (i.user.id==i.guild.owner_id or roles.get('Administrator') in {r.id for r in i.user.roles})
    def safe(s,n=900):
        return discord.utils.escape_mentions(discord.utils.escape_markdown(s,ignore_links=False)).replace('<','‹').replace('>','›')[:n]
    def card(r,private=False):
        e=embed(f"#{r['id']} · "+safe(r['title'],200),safe(r['task'],1800),TEAL,'LEARNING / CHALLENGE')
        e.add_field(name='Obtížnost',value=LEVELS[r['level']]);e.add_field(name='Oblast',value=TOPICS[r['topic']])
        e.add_field(name='Body za uznané řešení',value=str(POINTS[r['level']]))
        if r.get('path') in PATHS:e.add_field(name='Studijní trasa',value=PATHS[r['path']][0])
        if r.get('prerequisite'):e.add_field(name='Prerekvizita',value=f"Výzva #{r['prerequisite']}")
        if r.get('external_platform') in EXTERNAL_PLATFORMS:
            ext=EXTERNAL_PLATFORMS[r['external_platform']]
            if r.get('external_ref'):ext+=f" · `{safe(r['external_ref'],150)}`"
            e.add_field(name='Externí platforma',value=ext,inline=False)
        e.add_field(name='Povolené prostředí',value=safe(r['scope'],450),inline=False)
        e.add_field(name='Bezpečnost',value='Pouze vlastní nebo výslovně povolené izolované prostředí. Žádné cizí účty, produkční cíle, tajné klíče ani osobní údaje. Discord výzva sama neuděluje přístup do CYLAB.',inline=False)
        if private:
            e.add_field(name='Interní hodnoticí kritéria',value=safe(r['rubric'],900),inline=False)
            if r['note']:e.add_field(name='Poznámka týmu',value=safe(r['note'],450),inline=False)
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
        def __init__(self,uid,topic,level,prerequisite=None,path=None,platform=None,ext_ref=None,revise_id=None,initial=None):
            super().__init__(timeout=300);self.uid=uid;self.topic=topic;self.level=level
            self.prerequisite=prerequisite;self.path=path;self.platform=platform;self.ext_ref=ext_ref;self.revise_id=revise_id
            if initial:
                self.heading.default=initial['title'][:100]
                self.task.default=initial['task'][:1800]
                self.scope.default=initial['scope'][:500]
                self.rubric.default=initial['rubric'][:1000]
        async def on_submit(self,i):
            if i.user.id!=self.uid or not staff(i):return await respond(i,'Formulář není dostupný.')
            try:
                if self.revise_id is not None:
                    r=store.revise(self.revise_id,i.user.id,self.heading.value,self.task.value,self.scope.value,self.rubric.value,self.topic,self.level,prerequisite=self.prerequisite,path=self.path,external_platform=self.platform,external_ref=self.ext_ref)
                    msg=f"Upravený koncept #{r['id']} (revize {r['revision']}) byl znovu odeslán k nezávislému schválení."
                else:
                    r=store.create(i.user.id,self.heading.value,self.task.value,self.scope.value,self.rubric.value,self.topic,self.level,prerequisite=self.prerequisite,path=self.path,external_platform=self.platform,external_ref=self.ext_ref)
                    msg='Koncept uložen. Jiný pedagog musí ověřit bezpečnost, oprávnění k prostředí a kritéria hodnocení.'
            except ValueError as exc:return await respond(i,str(exc))
            await i.response.send_message(msg,embed=card(r,True),ephemeral=True,allowed_mentions=none)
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
            await i.response.send_modal(Submit(self.uid,self.cid))
        @discord.ui.button(label='Nápověda',style=discord.ButtonStyle.secondary)
        async def hint(self,i,button):
            if i.user.id!=self.uid or not participate(i):return await respond(i,'Nápověda není dostupná.')
            from learning_practice import hint
            try:r=store.get(self.cid)
            except ValueError:return await respond(i,'Výzva není dostupná.')
            if r['status']!='open':return await respond(i,'Výzva není dostupná.')
            text=hint(store,self.cid)
            await respond(i,text or 'K této výzvě zatím není připravena samostatná nápověda. Vycházej ze zadání a povoleného prostředí.')
    class Practice(discord.ui.View):
        def __init__(self,uid,path,answers=()):
            super().__init__(timeout=300);self.uid=uid;self.path=path;self.answers=answers;self.used=False
            from learning_practice import QUESTIONS
            q=QUESTIONS[path][len(answers)]
            for idx,choice in enumerate(q[1]):
                b=discord.ui.Button(label=choice[:80],style=discord.ButtonStyle.secondary,row=idx)
                async def pick(i,n=idx):
                    if self.used or i.user.id!=self.uid or not participate(i):return await respond(i,'Procvičování není dostupné.')
                    self.used=True;self.stop()
                    answers=self.answers+(n,)
                    correct=n==q[2]
                    e=embed('Správně' if correct else 'Zkus si zapamatovat',q[3],TEAL if correct else GOLD,'LEARNING / PRACTICE')
                    if len(answers)==len(QUESTIONS[self.path]):
                        from learning_practice import record
                        score=record(store,i.user.id,self.path,answers)
                        e.add_field(name='Výsledek',value=f'{score}/{len(answers)} správně · nejlepší výsledek uložen',inline=False)
                        e.add_field(name='Co dál',value='Procvičování neuděluje soutěžní body. Pokračuj praktickou výzvou ve studijní trase.',inline=False)
                        v=discord.ui.View(timeout=180)
                        again=discord.ui.Button(label='Zkusit znovu',style=discord.ButtonStyle.primary)
                        async def retry(j):
                            if j.user.id!=self.uid or not participate(j):return await respond(j,'Procvičování není dostupné.')
                            nxt=Practice(self.uid,self.path)
                            await j.response.edit_message(embed=nxt.card(),view=nxt)
                        again.callback=retry;v.add_item(again)
                    else:
                        v=discord.ui.View(timeout=180)
                        next_b=discord.ui.Button(label='Další otázka',style=discord.ButtonStyle.primary)
                        async def advance(j):
                            if j.user.id!=self.uid or not participate(j):return await respond(j,'Procvičování není dostupné.')
                            nxt=Practice(self.uid,self.path,answers)
                            await j.response.edit_message(embed=nxt.card(),view=nxt)
                        next_b.callback=advance;v.add_item(next_b)
                    await i.response.edit_message(embed=validate_embed(e),view=v)
                b.callback=pick;self.add_item(b)
        def card(self):
            from learning_practice import QUESTIONS
            q=QUESTIONS[self.path][len(self.answers)]
            e=embed(PATHS[self.path][0],q[0],TEAL,'LEARNING / PRACTICE')
            e.add_field(name='Otázka',value=f'{len(self.answers)+1}/{len(QUESTIONS[self.path])}')
            return validate_embed(e)
    @group.command(name='procvicit',description='Krátké procvičování s okamžitou zpětnou vazbou')
    @app_commands.choices(trasa=[app_commands.Choice(name=v[0],value=k) for k,v in PATHS.items()])
    async def practice(i:discord.Interaction,trasa:app_commands.Choice[str]):
        if not participate(i):return await respond(i,'Procvičování není dostupné.')
        v=Practice(i.user.id,trasa.value)
        await i.response.send_message(embed=v.card(),view=v,ephemeral=True,allowed_mentions=none)
    class GradeModal(discord.ui.Modal):
        def __init__(self,uid,aid,accept):
            super().__init__(title=('Uznat řešení' if accept else 'Vrátit řešení')+f' #{aid}',timeout=300)
            self.uid=uid;self.aid=aid;self.accept=accept
            self.fb=discord.ui.TextInput(label='Co je správně / co chybí',style=discord.TextStyle.paragraph,min_length=5,max_length=550)
            self.add_item(self.fb)
            self.next_step=discord.ui.TextInput(label='Doporučený další krok',style=discord.TextStyle.paragraph,min_length=5,max_length=350,required=not accept)
            self.add_item(self.next_step)
        async def on_submit(self,i):
            if i.user.id!=self.uid or not staff(i):return await respond(i,'Hodnocení není dostupné.')
            fb=self.fb.value.strip()
            if self.next_step.value.strip():fb+='\n\nDalší krok: '+self.next_step.value.strip()
            def op(j):
                store.grade(self.aid,j.user.id,self.accept,fb);return 'Hodnocení uloženo. Člen jej uvidí v detailu řešení.'
            await i.response.send_message(('Uznat řešení' if self.accept else 'Vrátit k dopracování')+f' #{self.aid}?\n'+safe(fb),view=Confirm(self.uid,op,staff),ephemeral=True,allowed_mentions=none)
    class LabRequestModal(discord.ui.Modal,title='Žádost o laboratorní prostředí'):
        purpose=discord.ui.TextInput(label='Účel a vzdělávací cíl (bez citlivých údajů)',style=discord.TextStyle.paragraph,min_length=15,max_length=1000,placeholder='Jaký experiment nebo výzvu chceš vyzkoušet v izolovaném prostředí?')
        hours=discord.ui.TextInput(label='Požadovaná délka v hodinách (1–168)',max_length=3,default='24')
        def __init__(self,uid,env_type,challenge_id=None):
            super().__init__(timeout=300);self.uid=uid;self.env_type=env_type;self.challenge_id=challenge_id
        async def on_submit(self,i):
            if i.user.id!=self.uid or not participate(i):return await respond(i,'Formulář není dostupný.')
            try:
                hrs=int(self.hours.value.strip())
                r=store.create_lab_request(i.user.id,self.env_type,self.purpose.value,hrs,self.challenge_id)
            except ValueError as exc:return await respond(i,str(exc))
            await respond(i,f"Laboratorní žádost #{r['id']} ({LAB_ENVS[r['env_type']]}, {r['duration_hours']} h) uložena k posouzení týmem. Discord bot sám nevytváří virtuální stroje.")
    @group.command(name='pripravit',description='Připravit koncept praktické výzvy')
    @app_commands.choices(
        oblast=[app_commands.Choice(name=v,value=k) for k,v in TOPICS.items()],
        obtiznost=[app_commands.Choice(name=v,value=k) for k,v in LEVELS.items()],
        trasa=[app_commands.Choice(name=v[0],value=k) for k,v in PATHS.items()],
        platforma=[app_commands.Choice(name=v,value=k) for k,v in EXTERNAL_PLATFORMS.items()],
    )
    async def create(i:discord.Interaction,oblast:app_commands.Choice[str],obtiznost:app_commands.Choice[str],prerekvizita:int|None=None,trasa:app_commands.Choice[str]|None=None,platforma:app_commands.Choice[str]|None=None,externi_odkaz:str|None=None):
        if not staff(i):return await respond(i,'Příprava je dostupná vzdělávacímu týmu.')
        await i.response.send_modal(Create(i.user.id,oblast.value,obtiznost.value,prerekvizita,trasa.value if trasa else None,platforma.value if platforma else None,externi_odkaz))
    @group.command(name='upravit',description='Upravit vlastní vrácený koncept výzvy pro nové posouzení')
    async def revise_cmd(i:discord.Interaction,cislo:int):
        if not staff(i):return await respond(i,'Úprava je dostupná vzdělávacímu týmu.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Výzva není dostupná.')
        if r['author']!=str(i.user.id) or r['status']!='returned':
            return await respond(i,'Upravit lze pouze vlastní vrácený koncept.')
        await i.response.send_modal(Create(i.user.id,r['topic'],r['level'],r.get('prerequisite'),r.get('path'),r.get('external_platform'),r.get('external_ref'),revise_id=cislo,initial=r))
    @group.command(name='schvalit',description='Nezávisle schválit nebo vrátit koncept výzvy')
    async def publish(i:discord.Interaction,cislo:int,schvalit:bool,duvod:str):
        if not staff(i):return await respond(i,'Výzva není dostupná.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Výzva není dostupná.')
        if r['status']!='draft' or r['author']==str(i.user.id):return await respond(i,'Posoudit lze pouze cizí koncept.')
        def op(j):
            store.publish(cislo,j.user.id,schvalit,duvod,expected=r['revision']);return 'Rozhodnutí uloženo.'
        await i.response.send_message('Ověř izolaci, oprávnění k prostředí, zadání bez úniku řešení a přiměřenost hodnocení. Schválením zpřístupníš zadání, nikoli hodnoticí kritéria.',embed=card(r,True),view=Confirm(i.user.id,op,staff),ephemeral=True,allowed_mentions=none)
    def render_listing(uid,page,topic,level,path=None):
        rows=store.listing('public',page,topic=topic,level=level,path=path)
        solved=store.solved_ids(uid)
        subtitle=f"Strana {page}"+(f" · {TOPICS[topic]}" if topic else '')+(f" · {LEVELS[level]}" if level else '')+(f" · {PATHS[path][0]}" if path else '')
        e=embed('Challenge Engine',subtitle+'. Vyber výzvu ze seznamu níže pro zadání a odevzdání.',TEAL,'LEARNING / CHALLENGES')
        for r in rows:
            mark='✅ ' if r['id'] in solved else ''
            pre=f" · prerekvizita #{r['prerequisite']}" if r.get('prerequisite') else ''
            e.add_field(name=f"{mark}#{r['id']} · "+safe(r['title'],180),value=LEVELS[r['level']]+' · '+TOPICS[r['topic']]+f" · {POINTS[r['level']]} bodů{pre}",inline=False)
        if not rows:e.add_field(name='Zatím bez výzev',value='Pro zvolený filtr zatím nejsou zveřejněny žádné výzvy.')
        v=discord.ui.View(timeout=300)
        if rows:
            pick=discord.ui.Select(placeholder='Otevřít zadání výzvy',options=[discord.SelectOption(label=f"#{r['id']} · {r['title']}"[:100],description=f"{LEVELS[r['level']]} · {TOPICS[r['topic']]} · {POINTS[r['level']]} b"[:100],value=str(r['id'])) for r in rows])
            async def opened(j):
                if j.user.id!=uid or not read(j):return await respond(j,'Přehled není dostupný.')
                try:r=store.get(int(pick.values[0]))
                except ValueError:return await respond(j,'Výzva není dostupná.')
                priv=staff(j)
                if r['status']!='open' and not priv:return await respond(j,'Výzva není dostupná.')
                kw=dict(embed=card(r,priv),ephemeral=True,allowed_mentions=none)
                if r['status']=='open' and participate(j) and not priv:kw['view']=Solve(j.user.id,r['id'])
                await j.response.send_message(**kw)
            pick.callback=opened;v.add_item(pick)
        if page>1:
            pb=discord.ui.Button(label='Předchozí',style=discord.ButtonStyle.secondary,row=1)
            async def prev_p(j):
                if j.user.id!=uid or not read(j):return await respond(j,'Přehled není dostupný.')
                e2,v2=render_listing(uid,page-1,topic,level,path);await j.response.edit_message(embed=e2,view=v2)
            pb.callback=prev_p;v.add_item(pb)
        if len(rows)==10 and page<100:
            nb=discord.ui.Button(label='Další',style=discord.ButtonStyle.secondary,row=1)
            async def next_p(j):
                if j.user.id!=uid or not read(j):return await respond(j,'Přehled není dostupný.')
                e2,v2=render_listing(uid,page+1,topic,level,path);await j.response.edit_message(embed=e2,view=v2)
            nb.callback=next_p;v.add_item(nb)
        tb=discord.ui.Button(label='Studijní trasy',emoji='🗺️',style=discord.ButtonStyle.secondary,row=1)
        async def paths_btn(j):
            if j.user.id!=uid or not read(j):return await respond(j,'Studijní trasy nejsou dostupné.')
            await paths_cmd.callback(j,None)
        tb.callback=paths_btn;v.add_item(tb)
        sb=discord.ui.Button(label='Žebříček',emoji='🏆',style=discord.ButtonStyle.secondary,row=1)
        async def board_btn(j):
            if j.user.id!=uid or not read(j):return await respond(j,'Žebříček není dostupný.')
            await board.callback(j)
        sb.callback=board_btn;v.add_item(sb)
        pf=discord.ui.Button(label='Můj studijní přehled',style=discord.ButtonStyle.secondary,row=2)
        async def portfolio_btn(j):
            if j.user.id!=uid or not read(j):return await respond(j,'Přehled není dostupný.')
            await open_portfolio(j)
        pf.callback=portfolio_btn;v.add_item(pf)
        return validate_embed(e),v
    @group.command(name='prehled',description='Dostupné schválené výzvy')
    @app_commands.choices(oblast=[app_commands.Choice(name=v,value=k) for k,v in TOPICS.items()],obtiznost=[app_commands.Choice(name=v,value=k) for k,v in LEVELS.items()],trasa=[app_commands.Choice(name=v[0],value=k) for k,v in PATHS.items()])
    async def listing(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1,oblast:app_commands.Choice[str]|None=None,obtiznost:app_commands.Choice[str]|None=None,trasa:app_commands.Choice[str]|None=None):
        if not read(i):return await respond(i,'Přehled není dostupný.')
        e,v=render_listing(i.user.id,strana,oblast.value if oblast else None,obtiznost.value if obtiznost else None,trasa.value if trasa else None)
        await i.response.send_message(embed=e,view=v,ephemeral=True,allowed_mentions=none)
    @group.command(name='trasy',description='Kurátorské studijní trasy a tvůj osobní postup')
    @app_commands.choices(trasa=[app_commands.Choice(name=v[0],value=k) for k,v in PATHS.items()])
    async def paths_cmd(i:discord.Interaction,trasa:app_commands.Choice[str]|None=None):
        if not read(i):return await respond(i,'Studijní trasy nejsou dostupné.')
        items=store.path_progress(i.user.id,trasa.value if trasa else None)
        e=embed('Challenge Engine | Studijní trasy','Postupuj systematicky od základů k pokročilým laboratorním výzvám.',TEAL,'LEARNING / PATHS')
        for p in items:
            nxt=f"\nDoporučený další krok: **#{p['next']['id']} · {safe(p['next']['title'],80)}**" if p['next'] else ('\nTrasa dokončena.' if p['total'] and p['solved']==p['total'] else ('\nDalší krok zatím čeká na hodnocení nebo není dostupný.' if p['total'] else '\nZatím bez zveřejněných výzev.'))
            e.add_field(name=f"{p['title']} ({p['solved']}/{p['total']})",value=p['summary']+nxt,inline=False)
        from learning_practice import progress
        practice_scores=progress(store,i.user.id)
        v=discord.ui.View(timeout=300)
        uid=i.user.id
        select=discord.ui.Select(placeholder='Procvičit znalosti ve studijní trase',options=[discord.SelectOption(label=PATHS[k][0],value=k,description=('Nejlepší výsledek: '+str(practice_scores[k]['best'])+'/3') if k in practice_scores else 'Tři otázky s okamžitou zpětnou vazbou') for k in PATHS])
        async def start(j):
            if j.user.id!=uid or not participate(j):return await respond(j,'Procvičování není dostupné.')
            pv=Practice(uid,select.values[0])
            await j.response.send_message(embed=pv.card(),view=pv,ephemeral=True,allowed_mentions=none)
        select.callback=start;v.add_item(select)
        drill=discord.ui.Button(label='Praktický trénink',style=discord.ButtonStyle.primary,row=2)
        async def drills_cb(j):
            if j.user.id!=uid or not participate(j):return await respond(j,'Procvičování není dostupné.')
            await open_drills(j)
        drill.callback=drills_cb;v.add_item(drill)
        options=[discord.SelectOption(label=p['next']['title'][:100],description=p['title'][:100],value=str(p['next']['id'])) for p in items if p['next']]
        if options:
            nxt=discord.ui.Select(placeholder='Otevřít další výzvu',options=options,row=1)
            async def open_next(j):
                if j.user.id!=uid or not read(j):return await respond(j,'Výzva není dostupná.')
                await detail.callback(j,int(nxt.values[0]))
            nxt.callback=open_next;v.add_item(nxt)
        await i.response.send_message(embed=validate_embed(e),view=v,ephemeral=True,allowed_mentions=none)
    @group.command(name='detail',description='Zadání výzvy a neveřejné odevzdání')
    async def detail(i:discord.Interaction,cislo:int):
        if not read(i):return await respond(i,'Výzva není dostupná.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Výzva není dostupná.')
        # Staff who can grade may see rubrics; staff cannot submit competitive attempts.
        private=staff(i)
        if r['status']!='open' and not private:return await respond(i,'Výzva není dostupná.')
        kw=dict(embed=card(r,private),ephemeral=True,allowed_mentions=none)
        if r['status']=='open' and participate(i) and not private:
            kw.update(view=Solve(i.user.id,cislo),content='Řešení a Discord ID jsou dostupné pověřeným hodnotitelům. Žebříček je dobrovolný; řešení se veřejně nepublikuje.')
        await i.response.send_message(**kw)
    @group.command(name='fronta',description='Koncepty výzev nebo řešení k posouzení')
    async def queue(i:discord.Interaction,reseni:bool=False,strana:app_commands.Range[int,1,100]=1):
        if not staff(i):return await respond(i,'Fronta není dostupná.')
        if reseni:return await open_review_queue(i,strana)
        rows=store.listing('draft',strana)
        e=embed('Fronta hodnocení' if reseni else 'Koncepty výzev','Vyber položku ze seznamu nebo použij /vyzvy reseni a /vyzvy schvalit.',TEAL,'LEARNING / REVIEW')
        for r in rows:
            e.add_field(name=f"#{r['id']} · "+safe(r['title'],200),value=LEVELS[r['level']],inline=False)
        if not rows:e.add_field(name='Prázdná fronta',value='Žádné položky na této straně.')
        v=discord.ui.View(timeout=300)
        if rows:
            uid=i.user.id
            pick=discord.ui.Select(placeholder='Otevřít k posouzení',options=[discord.SelectOption(label=f"#{r['id']} · {r['title']}"[:100],description=LEVELS[r['level']],value=str(r['id'])) for r in rows])
            async def opened(j):
                if j.user.id!=uid or not staff(j):return await respond(j,'Fronta není dostupná.')
                rid=int(pick.values[0])
                if reseni:
                    try:a=store.attempt(rid);ch=store.get(a['challenge'])
                    except ValueError:return await respond(j,'Řešení není dostupné.')
                    ae=embed(f"Řešení #{rid} · "+safe(ch['title'],180),safe(a['answer'],1800) or 'Text byl stažen.',TEAL,'LEARNING / SUBMISSION')
                    ae.add_field(name='Kritéria',value=safe(ch['rubric'],900),inline=False)
                    av=discord.ui.View(timeout=300)
                    if a['member']!=str(j.user.id) and a['status']=='pending':
                        ok_b=discord.ui.Button(label='Uznat řešení',style=discord.ButtonStyle.success)
                        ret_b=discord.ui.Button(label='Vrátit k dopracování',style=discord.ButtonStyle.danger)
                        ok_b.callback=lambda k:k.response.send_modal(GradeModal(uid,rid,True))
                        ret_b.callback=lambda k:k.response.send_modal(GradeModal(uid,rid,False))
                        av.add_item(ok_b);av.add_item(ret_b)
                    await j.response.send_message(embed=validate_embed(ae),view=av if av.children else None,ephemeral=True,allowed_mentions=none)
                else:
                    try:ch=store.get(rid)
                    except ValueError:return await respond(j,'Výzva není dostupná.')
                    dv=discord.ui.View(timeout=300)
                    if ch['status']=='draft' and ch['author']!=str(j.user.id):
                        for lbl,ok,sty in (('Schválit a otevřít',True,discord.ButtonStyle.success),('Vrátit k úpravě',False,discord.ButtonStyle.danger)):
                            b=discord.ui.Button(label=lbl,style=sty)
                            async def rev_draft(ev,approve=ok,title_lbl=lbl,rev=ch['revision']):
                                if ev.user.id!=uid or not staff(ev):return await respond(ev,'Fronta není dostupná.')
                                m=discord.ui.Modal(title=f'{title_lbl} #{rid}'[:45],timeout=300)
                                note=discord.ui.TextInput(label='Odůvodnění posouzení',style=discord.TextStyle.paragraph,min_length=3,max_length=500)
                                m.add_item(note)
                                async def on_sub(s):
                                    if s.user.id!=uid or not staff(s):return await respond(s,'Fronta není dostupná.')
                                    def op(x):
                                        store.publish(rid,x.user.id,approve,str(note).strip(),expected=rev);return 'Rozhodnutí uloženo.'
                                    await s.response.send_message(('Schválit výzvu' if approve else 'Vrátit koncept')+f' #{rid}?\n'+safe(str(note).strip(),500),embed=card(ch,True),view=Confirm(s.user.id,op,staff),ephemeral=True,allowed_mentions=none)
                                m.on_submit=on_sub;await ev.response.send_modal(m)
                            b.callback=rev_draft;dv.add_item(b)
                    await j.response.send_message(embed=card(ch,True),view=dv if dv.children else None,ephemeral=True,allowed_mentions=none)
            pick.callback=opened;v.add_item(pick)
        await i.response.send_message(embed=validate_embed(e),view=v if v.children else None,ephemeral=True,allowed_mentions=none)
    @group.command(name='moje',description='Tvoje odevzdaná řešení a stav hodnocení')
    async def mine(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):
        if not read(i):return await respond(i,'Přehled není dostupný.')
        e=embed('Moje řešení','Vyber odevzdání níže pro detail a zpětnou vazbu, nebo uprav viditelnost v žebříčku.',TEAL,'LEARNING / PROGRESS')
        counts,points,visible=store.progress(i.user.id)
        e.add_field(name='Tvůj pokrok',value=f'{points} bodů · {sum(counts.values())} uznaných výzev\n'+' · '.join(f'{LEVELS[k]}: {v}' for k,v in counts.items())+'\nŽebříček: '+('zveřejněno' if visible else 'skryto'),inline=False)
        labels={'pending':'Čeká na posouzení','accepted':'Uznáno','returned':'Vráceno','withdrawn':'Staženo'}
        rows=store.attempts(member=i.user.id,page=strana)
        for a in rows:e.add_field(name=f"#{a['id']} · "+safe(a['title'],200),value=labels[a['status']],inline=False)
        if not rows:e.add_field(name='Žádná řešení',value=command_links('Vyber výzvu přes **/vyzvy prehled** nebo **/vyzvy trasy**.',getattr(bot,'command_ids',{})))
        uid=i.user.id;v=discord.ui.View(timeout=300)
        if rows:
            pick=discord.ui.Select(placeholder='Otevřít detail řešení a zpětnou vazbu',options=[discord.SelectOption(label=f"#{a['id']} · {a['title']}"[:100],description=labels[a['status']],value=str(a['id'])) for a in rows])
            async def opened(j):
                if j.user.id!=uid or not read(j):return await respond(j,'Řešení není dostupné.')
                aid=int(pick.values[0])
                try:a=store.attempt(aid);ch=store.get(a['challenge'])
                except ValueError:return await respond(j,'Řešení není dostupné.')
                if a['member']!=str(j.user.id):return await respond(j,'Řešení není dostupné.')
                ae=embed(f"Řešení #{aid} · "+safe(ch['title'],180),safe(a['answer'],1800) or 'Text byl stažen.',TEAL,'LEARNING / SUBMISSION')
                ae.add_field(name='Stav',value=labels[a['status']])
                if a['feedback']:ae.add_field(name='Zpětná vazba',value=safe(a['feedback'],900),inline=False)
                av=discord.ui.View(timeout=180)
                if a['status']=='pending' and participate(j):
                    wb=discord.ui.Button(label='Stáhnout řešení',style=discord.ButtonStyle.danger)
                    async def wd_cb(ev):
                        if ev.user.id!=uid or not participate(ev):return await respond(ev,'Řešení není dostupné.')
                        def op(x):store.withdraw(aid,x.user.id);return 'Text řešení byl odstraněn z aktivní evidence.'
                        await ev.response.send_message('Stáhnout vlastní čekající řešení?',view=Confirm(ev.user.id,op,participate),ephemeral=True,allowed_mentions=none)
                    wb.callback=wd_cb;av.add_item(wb)
                if a['status']=='returned' and ch['status']=='open' and participate(j) and not staff(j):
                    retry=discord.ui.Button(label='Dopracovat řešení',style=discord.ButtonStyle.primary)
                    async def retry_cb(ev):
                        if ev.user.id!=uid or not participate(ev) or staff(ev):return await respond(ev,'Řešení není dostupné.')
                        await detail.callback(ev,ch['id'])
                    retry.callback=retry_cb;av.add_item(retry)
                await j.response.send_message(embed=validate_embed(ae),view=av if av.children else None,ephemeral=True,allowed_mentions=none)
            pick.callback=opened;v.add_item(pick)
        if participate(i):
            vb=discord.ui.Button(label='Skrýt ze žebříčku' if visible else 'Zveřejnit v žebříčku',style=discord.ButtonStyle.secondary,row=1)
            async def vis_cb(j):
                if j.user.id!=uid or not participate(j):return await respond(j,'Volba není dostupná.')
                target=not visible
                def op(x):store.visibility(x.user.id,target);return 'Viditelnost v žebříčku byla změněna.'
                await j.response.send_message('Zveřejnit Discord účet, součet bodů a počet uznaných výzev v žebříčku?' if target else 'Skrýt výsledky ze žebříčku? Hodnocení zůstane zachované.',view=Confirm(j.user.id,op,participate),ephemeral=True,allowed_mentions=none)
            vb.callback=vis_cb;v.add_item(vb)
        pf=discord.ui.Button(label='Studijní přehled',style=discord.ButtonStyle.primary,row=2)
        async def open_pf(j):
            if j.user.id!=uid or not read(j):return await respond(j,'Přehled není dostupný.')
            await open_portfolio(j)
        pf.callback=open_pf;v.add_item(pf)
        await i.response.send_message(embed=validate_embed(e),view=v,ephemeral=True,allowed_mentions=none)
    @group.command(name='reseni',description='Detail vlastního řešení nebo neveřejné hodnocení')
    async def attempt(i:discord.Interaction,cislo:int):
        if not read(i):return await respond(i,'Řešení není dostupné.')
        try:a=store.attempt(cislo);r=store.get(a['challenge'])
        except ValueError:return await respond(i,'Řešení není dostupné.')
        if a['member']!=str(i.user.id) and not staff(i):return await respond(i,'Řešení není dostupné.')
        e=embed(f"Řešení #{cislo} · "+safe(r['title'],180),safe(a['answer'],1800) or 'Text byl stažen.',TEAL,'LEARNING / SUBMISSION')
        e.add_field(name='Stav',value={'pending':'Čeká na posouzení','accepted':'Uznáno','returned':'Vráceno','withdrawn':'Staženo'}[a['status']])
        if a['feedback']:e.add_field(name='Zpětná vazba',value=safe(a['feedback'],900),inline=False)
        if staff(i):e.add_field(name='Kritéria',value=safe(r['rubric'],900),inline=False)
        v=discord.ui.View(timeout=300)
        if staff(i) and a['member']!=str(i.user.id) and a['status']=='pending':
            uid=i.user.id
            ok_b=discord.ui.Button(label='Uznat řešení',style=discord.ButtonStyle.success)
            ret_b=discord.ui.Button(label='Vrátit k dopracování',style=discord.ButtonStyle.danger)
            ok_b.callback=lambda k:k.response.send_modal(GradeModal(uid,cislo,True))
            ret_b.callback=lambda k:k.response.send_modal(GradeModal(uid,cislo,False))
            v.add_item(ok_b);v.add_item(ret_b)
        kw=dict(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
        if v.children:kw['view']=v
        await i.response.send_message(**kw)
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
        e=embed('CYLAB | Výzvy','Pouze dobrovolně zveřejněné výsledky. Body neudělují pravomoci ani přístup do laboratoře.',GOLD,'LEARNING / SCOREBOARD')
        rows=store.scoreboard()
        if not rows:e.add_field(name='Výsledky',value='Zatím bez zveřejněných výsledků.',inline=False)
        for start in range(0,len(rows),5):
            e.add_field(name=f'Pořadí {start+1}–{min(start+5,len(rows))}',value='\n'.join(f"{n}. <@{r['member']}> · {r['points']} b · {r['solved']} výzev" for n,r in enumerate(rows[start:start+5],start+1)),inline=False)
        await i.response.send_message(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
    @group.command(name='viditelnost',description='Změnit dobrovolné zveřejnění výsledků v žebříčku')
    async def visibility(i:discord.Interaction,zverejnit:bool):
        if not participate(i):return await respond(i,'Volba není dostupná.')
        def op(j):store.visibility(j.user.id,zverejnit);return 'Viditelnost byla změněna.'
        await i.response.send_message('Zveřejnit Discord účet, součet bodů a počet uznaných výzev ostatním členům?' if zverejnit else 'Skrýt výsledky ze žebříčku? Tvoje hodnocení zůstane zachované.',view=Confirm(i.user.id,op,participate),ephemeral=True,allowed_mentions=none)
    @group.command(name='lab',description='Open Lab: žádost o laboratorní prostředky a správa fronty')
    @app_commands.choices(
        akce=[
            app_commands.Choice(name='Podat žádost o prostředí',value='request'),
            app_commands.Choice(name='Moje laboratorní žádosti',value='mine'),
            app_commands.Choice(name='Týmová fronta žádostí',value='queue'),
        ],
        prostredi=[app_commands.Choice(name=v,value=k) for k,v in LAB_ENVS.items()],
    )
    async def lab_cmd(i:discord.Interaction,akce:app_commands.Choice[str],prostredi:app_commands.Choice[str]|None=None,vyzva:int|None=None):
        if not read(i):return await respond(i,'Open Lab není dostupný.')
        if akce.value=='status':
            b=CylabCtfBoundary.status()
            e=embed('Open Lab | Napojení externích platforem','CYLAB nikdy neobchází autentizaci ani nepoužívá studentské relace.',TEAL,'LEARNING / OPEN LAB')
            e.add_field(name='CYLAB Intranet CTF',value=f"Stav: **Vypnuto (chybí servisní kontrakt)**\n{b['verified_blocker']}",inline=False)
            e.add_field(name='Požadovaný kontrakt',value=b['required_contract'],inline=False)
            return await i.response.send_message(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
        if akce.value=='request':
            if not store.lab_enabled():return await respond(i,'Open Lab je dočasně pozastaven. Nové žádosti nepřijímáme.')
            if not participate(i):return await respond(i,'Podání žádosti není dostupné.')
            if prostredi is None:return await respond(i,'Vyber typ laboratorního prostředí v parametru prostredi.')
            return await i.response.send_modal(LabRequestModal(i.user.id,prostredi.value,vyzva))
        if akce.value=='mine':
            rows=store.list_lab_requests(requester=i.user.id)
            e=embed('Open Lab | Moje žádosti','Schválenou žádost předává operátor do autorizovaného prostředí. Bot sám VM nezřizuje.',TEAL,'LEARNING / OPEN LAB')
            for r in rows:
                ch_txt=f" · výzva #{r['challenge_id']}" if r['challenge_id'] else ''
                e.add_field(name=f"#{r['id']} · {LAB_ENVS.get(r['env_type'],r['env_type'])}",value=f"{LAB_STATES[r['status']]} · {r['duration_hours']} h{ch_txt}"+(f"\nPoznámka: {safe(r['note'],200)}" if r['note'] else ''),inline=False)
            if not rows:e.add_field(name='Žádné žádosti',value='Žádost podáš přes `/vyzvy lab akce:Podat žádost o prostředí`.')
            return await i.response.send_message(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
        if not lab_staff(i):return await respond(i,'Fronta laboratorních žádostí je dostupná týmům Infrastructure a Education.')
        rows=store.list_lab_requests(status='pending')
        e=embed('Open Lab | Fronta žádostí','Nezávislé posouzení laboratorních žádostí. Schválení je provozní záznam, nikoli automatické spuštění VM.',TEAL,'LEARNING / OPEN LAB')
        for r in rows:
            e.add_field(name=f"#{r['id']} · {LAB_ENVS.get(r['env_type'],r['env_type'])} ({r['duration_hours']} h)",value=f"Žadatel <@{r['requester']}> · {safe(r['purpose'],300)}",inline=False)
        if not rows:e.add_field(name='Prázdná fronta',value='Žádné čekající žádosti.')
        v=discord.ui.View(timeout=300)
        if rows:
            uid=i.user.id
            pick=discord.ui.Select(placeholder='Posoudit žádost',options=[discord.SelectOption(label=f"#{r['id']} · {LAB_ENVS.get(r['env_type'],r['env_type'])}"[:100],value=str(r['id'])) for r in rows])
            async def pick_req(j):
                if j.user.id!=uid or not lab_staff(j):return await respond(j,'Fronta není dostupná.')
                rid=int(pick.values[0])
                try:req=store.lab_request(rid)
                except ValueError:return await respond(j,'Žádost není dostupná.')
                rv=discord.ui.View(timeout=180)
                for lbl,acc,sty in (('Schválit',True,discord.ButtonStyle.success),('Zamítnout',False,discord.ButtonStyle.danger)):
                    b_act=discord.ui.Button(label=lbl,style=sty)
                    async def open_m(k,a=acc,t=lbl):
                        m=discord.ui.Modal(title=f'{t} žádost #{rid}')
                        ni=discord.ui.TextInput(label='Odůvodnění pro žadatele',style=discord.TextStyle.paragraph,min_length=5,max_length=500)
                        m.add_item(ni)
                        async def sub(l):
                            if l.user.id!=uid or not lab_staff(l):return await respond(l,'Oprávnění není dostupné.')
                            try:store.review_lab_request(rid,l.user.id,a,ni.value)
                            except ValueError as exc:return await respond(l,str(exc))
                            await respond(l,f'Laboratorní žádost #{rid} aktualizována.')
                        m.on_submit=sub;await k.response.send_modal(m)
                    b_act.callback=open_m;rv.add_item(b_act)
                re_e=embed(f"Laboratorní žádost #{rid}",safe(req['purpose'],1000),TEAL,'LEARNING / OPEN LAB')
                re_e.add_field(name='Prostředí',value=f"{LAB_ENVS[req['env_type']]} · {req['duration_hours']} h")
                await j.response.send_message(embed=validate_embed(re_e),view=rv,ephemeral=True,allowed_mentions=none)
            pick.callback=pick_req;v.add_item(pick)
        await i.response.send_message(embed=validate_embed(e),view=v if v.children else None,ephemeral=True,allowed_mentions=none)
    @group.command(name='lab-rezim',description='Vlastník: pozastavit nebo obnovit nové laboratorní žádosti')
    async def lab_mode(i:discord.Interaction,zapnuto:bool|None=None,potvrdit:bool=False):
        if not check_guild(i) or i.user.bot or i.user.pending or i.user.is_timed_out() or i.user.id!=i.guild.owner_id:
            return await respond(i,'Pouze vlastník serveru.')
        if zapnuto is None:return await respond(i,'Open Lab: '+('aktivní' if store.lab_enabled() else 'pozastaven'))
        if not potvrdit:return await respond(i,'Pro změnu režimu zopakuj příkaz s potvrdit:True. Existující žádosti a tickety zůstanou zachovány.')
        await i.response.defer(ephemeral=True,thinking=True)
        try:
            async with bot.lock:
                fresh=await asyncio.wait_for(bot.fetch_guild(guild.id),timeout=10)
                member=await asyncio.wait_for(fresh.fetch_member(i.user.id),timeout=10)
                if fresh.id!=guild.id or fresh.owner_id!=i.user.id or member.id!=i.user.id or member.bot or member.pending or member.is_timed_out():
                    raise ValueError('Vlastnictví nelze ověřit.')
                store.set_lab_enabled(zapnuto,i.user.id)
                result='Open Lab: '+('aktivní' if store.lab_enabled() else 'pozastaven. Nové žádosti a schvalování jsou vypnuty.')
        except (discord.HTTPException,asyncio.TimeoutError,ValueError,AttributeError):
            result='Změnu režimu nelze ověřit.'
        await i.followup.send(result,ephemeral=True,allowed_mentions=none)
    @group.command(name='startovni-balicek',description='Vlastník: zkontrolovat a schválit vzdělávací balíček CYLAB')
    @app_commands.choices(balicek=[app_commands.Choice(name='Základní výzvy',value='foundation-2026-01'),app_commands.Choice(name='Případové studie a projekty',value='case-studies-2026-01')])
    async def starter_pack(i:discord.Interaction,potvrdit:bool=False,balicek:app_commands.Choice[str]|None=None):
        if not check_guild(i) or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():
            return await respond(i,'Pouze vlastník serveru.')
        from challenge_catalog import preview,install,PACK,pack_items
        pack=balicek.value if balicek else PACK
        import io
        if not potvrdit:
            await i.response.send_message(f'Balíček obsahuje {len(pack_items(pack))} výzev ve čtyřech trasách. Projdi celé zadání a kritéria v příloze; po schválení použij tento příkaz s potvrdit:true. Existující výzvy se nepřepisují.',file=discord.File(io.BytesIO(preview(pack).encode('utf-8')),filename=pack+'.txt'),ephemeral=True,allowed_mentions=none)
            return
        await i.response.defer(ephemeral=True,thinking=True)
        try:
            fresh=await bot.fetch_guild(guild.id)
            actor=await i.guild.fetch_member(i.user.id)
            if fresh.owner_id!=actor.id or actor.id!=i.user.id or actor.bot or actor.pending or actor.is_timed_out():return await respond(i,'Oprávnění vlastníka nelze ověřit.')
            count=install(store,bot.user.id,actor.id,pack)
        except (discord.HTTPException,ValueError) as exc:return await respond(i,'Balíček nebyl zaveden: '+type(exc).__name__)
        await respond(i,(f'Zveřejněno {count} výzev.' if count else 'Vybraný balíček již existuje. Žádné výzvy nebyly přepsány.')+' Pro skutečné příspěvky ve fóru použij /vyzvy forum.')
    from learning_review_ui import register as register_review
    open_review_queue=register_review(store,embed,respond,staff,safe,GradeModal)
    from learning_drills_ui import register as register_drills
    open_drills=register_drills(group,store,embed,respond,participate)
    from learning_journey_ui import register as register_journey
    open_portfolio=register_journey(group,store,embed,respond,read,participate,lambda i:paths_cmd.callback(i,None),open_drills,lambda i,cid:detail.callback(i,cid))
    class ChallengePanel(discord.ui.View):
        def __init__(self):super().__init__(timeout=None)
        @discord.ui.button(label='Prohlédnout výzvy',style=discord.ButtonStyle.primary,custom_id='polygon:challenges:browse:v1')
        async def browse(self,i,button):await listing.callback(i)
        @discord.ui.button(label='Můj pokrok',style=discord.ButtonStyle.secondary,custom_id='polygon:challenges:progress:v1')
        async def progress(self,i,button):await mine.callback(i)
        # Keep the existing persistent panel IDs unchanged; new entry is in the path browser.
    from challenge_forum_ui import register as register_forum
    ChallengePanel.ForumView=register_forum(bot,group,guild,channels,store,card,respond,read,check_guild,lambda i,cid:detail.callback(i,cid))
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

