"""Community proposals inside the existing forum access boundary."""
import json,logging
from pathlib import Path
import discord
from discord import app_commands
from culture import TOPICS,STATES,TRANSITIONS,VOTES,clean
from design import TEAL,validate_embed

PUBLIC={'open','review','accepted','declined','implemented'}
def register(bot,guild,roles,channels,store,embed,respond,check_guild):
    group=app_commands.Group(name='napady',description='Návrhy komunity, hlasování a rozhodnutí Polygonu')
    none=discord.AllowedMentions.none()
    review_ids={roles[k] for k in ('Administrator','Moderator','Community Manager') if k in roles}
    def read(i):
        if not check_guild(i) or i.user.bot or i.user.pending:return False
        if 'suggestions' in channels:
            c=i.guild.get_channel(channels['suggestions'])
            return isinstance(c,discord.ForumChannel) and c.permissions_for(i.user).view_channel
        # Physically consolidated topology: suggestions run via /napady bounded by verified general channel access.
        c=i.guild.get_channel(channels.get('general',0))
        return isinstance(c,discord.TextChannel) and c.permissions_for(i.user).view_channel
    def participate(i):
        return read(i) and not i.user.is_timed_out()
    def reviewer(i):
        return participate(i) and (i.user.id==i.guild.owner_id or bool(review_ids & {r.id for r in i.user.roles}))
    def safe(s,limit=1000):
        return discord.utils.escape_mentions(discord.utils.escape_markdown(s,ignore_links=False)).replace('<','‹').replace('>','›')[:limit]
    def card(r,private=False):
        e=embed(f"#{r['id']} · "+safe(r['title'],200) if r['title'] else f"#{r['id']} · Stažený návrh",safe(r['body'],2400) or 'Obsah návrhu byl stažen.',0x313131,'COMMUNITY / IDEAS')
        e.add_field(name='Oblast',value=TOPICS[r['topic']])
        e.add_field(name='Stav',value=STATES[r['status']])
        if r['credit'] and r['status'] in PUBLIC:e.add_field(name='Autor',value=f"<@{r['author']}>",inline=False)
        if r['status'] in PUBLIC:
            c=store.counts(r['id'])
            e.add_field(name='Hlasování',value=' · '.join(f'{VOTES[k]}: {v}' for k,v in c.items())+'\nVýsledek je poradní, nikoliv závazné rozhodnutí.',inline=False)
        if r['note'] and (private or r['status'] in PUBLIC):e.add_field(name='Vyjádření týmu',value=safe(r['note']),inline=False)
        return e
    class Intake(discord.ui.Modal,title='Navrhni zlepšení Polygonu'):
        heading=discord.ui.TextInput(label='Název návrhu',min_length=3,max_length=100)
        body=discord.ui.TextInput(label='Problém, návrh a přínos',style=discord.TextStyle.paragraph,min_length=20,max_length=1200,placeholder='Co by se mělo změnit? Komu to pomůže? Jak by se to dalo provést?')
        def __init__(self,uid,topic,credit):
            super().__init__(timeout=300);self.uid=uid;self.topic=topic;self.credit=credit
        async def on_submit(self,i):
            if i.user.id!=self.uid or not participate(i):return await respond(i,'Formulář již není dostupný.')
            try:r=store.submit(i.user.id,self.topic,self.heading.value,self.body.value,self.credit,True)
            except ValueError as exc:return await respond(i,str(exc))
            await i.response.send_message('Návrh je uložený a zatím neveřejný. Tým zkontroluje, zda je vhodný ke komunitnímu hlasování. Stav najdeš přes /napady moje.',embed=card(r,True),ephemeral=True,allowed_mentions=none)
    class Consent(discord.ui.View):
        def __init__(self,uid,topic,credit):
            super().__init__(timeout=180);self.uid=uid;self.topic=topic;self.credit=credit;self.used=False
        @discord.ui.button(label='Souhlasím a vyplním návrh',style=discord.ButtonStyle.primary)
        async def confirm(self,i,button):
            if self.used or i.user.id!=self.uid or not participate(i):return await respond(i,'Tento formulář není dostupný.')
            self.used=True;self.stop();await i.response.send_modal(Intake(self.uid,self.topic,self.credit))
        @discord.ui.button(label='Zrušit',style=discord.ButtonStyle.secondary)
        async def cancel(self,i,button):
            if self.used or i.user.id!=self.uid:return await respond(i,'Tato akce není dostupná.')
            self.used=True;self.stop();await i.response.edit_message(content='Návrh nebyl vytvořen.',embed=None,view=None)
    class Vote(discord.ui.View):
        def __init__(self,uid,pid):
            super().__init__(timeout=180);self.uid=uid;self.pid=pid
        async def act(self,i,choice):
            if i.user.id!=self.uid or not participate(i):return await respond(i,'Hlasování není dostupné.')
            try:store.vote(self.pid,i.user.id,choice)
            except ValueError as exc:return await respond(i,str(exc))
            await i.response.edit_message(content='Tvůj hlas byl odebrán.' if choice=='remove' else 'Tvůj hlas byl uložen. Můžeš jej změnit.',embed=card(store.get(self.pid)),view=self,allowed_mentions=none)
        @discord.ui.button(label='Podporuji',style=discord.ButtonStyle.success)
        async def yes(self,i,button):await self.act(i,'yes')
        @discord.ui.button(label='Nepodporuji',style=discord.ButtonStyle.secondary)
        async def no(self,i,button):await self.act(i,'no')
        @discord.ui.button(label='Zdržuji se',style=discord.ButtonStyle.secondary)
        async def abstain(self,i,button):await self.act(i,'abstain')
        @discord.ui.button(label='Odebrat hlas',style=discord.ButtonStyle.secondary)
        async def remove(self,i,button):await self.act(i,'remove')
    class Decision(discord.ui.View):
        def __init__(self,uid,action):
            super().__init__(timeout=180);self.uid=uid;self.action=action;self.used=False
        @discord.ui.button(label='Potvrdit rozhodnutí',style=discord.ButtonStyle.primary)
        async def confirm(self,i,button):
            if self.used or i.user.id!=self.uid or not participate(i):return await respond(i,'Toto potvrzení není dostupné.')
            self.used=True;self.stop()
            try:result=self.action(i)
            except ValueError as exc:return await respond(i,str(exc))
            await i.response.edit_message(content=result,embed=None,view=None)
        @discord.ui.button(label='Zrušit',style=discord.ButtonStyle.secondary)
        async def cancel(self,i,button):
            if self.used or i.user.id!=self.uid:return await respond(i,'Tato akce není dostupná.')
            self.used=True;self.stop();await i.response.edit_message(content='Rozhodnutí zrušeno.',embed=None,view=None)
    @group.command(name='pridat',description='Připravit návrh na zlepšení komunity')
    @app_commands.choices(oblast=[app_commands.Choice(name=v,value=k) for k,v in TOPICS.items()])
    async def submit(i:discord.Interaction,oblast:app_commands.Choice[str],uvest_autora:bool=False):
        if not participate(i):return await respond(i,'Návrhy nejsou dostupné.')
        e=embed('Tvůj nápad má prostor','Navrhni změnu, vysvětli problém a očekávaný přínos. Návrh nejprve posoudí tým; potom jej mohou členové podpořit nebo odmítnout.',0x313131,'COMMUNITY / IDEAS')
        e.add_field(name='Co bude zveřejněno',value='Název, popis a oblast po schválení. '+('Tvůj Discord účet bude uveden.' if uvest_autora else 'Autor nebude veřejně uveden; tým má přístup k internímu záznamu.'),inline=False)
        e.add_field(name='Soukromí',value='Citlivá hlášení patří do /ticket. Nevkládej soukromé zprávy, osobní údaje ani tajné klíče. Hlasy nejsou veřejně přiřazené členům; provozovatel databáze je může dohledat.',inline=False)
        e.add_field(name='Jak se rozhoduje',value='Hlasování je poradní. Tým zveřejní odůvodnění dalšího postupu; přijetí návrhu není příslib termínu realizace.',inline=False)
        await i.response.send_message(embed=e,view=Consent(i.user.id,oblast.value,uvest_autora),ephemeral=True,allowed_mentions=none)
    def proposal_view(j,r):
        uid=j.user.id;own=r['author']==str(uid)
        v=Vote(uid,r['id']) if (r['status']=='open' and participate(j)) else discord.ui.View(timeout=300)
        row=1 if isinstance(v,Vote) else 0
        if r['status']=='pending' and reviewer(j) and not own:
            for label,approve,style in (('Schválit k hlasování',True,discord.ButtonStyle.success),('Vrátit autorovi',False,discord.ButtonStyle.danger)):
                b=discord.ui.Button(label=label,style=style,row=row)
                async def rev_cb(ev,ok=approve):
                    if ev.user.id!=uid or not reviewer(ev):return await respond(ev,'Tato akce není dostupná.')
                    m=discord.ui.Modal(title=('Schválit' if ok else 'Vrátit')+f' návrh #{r["id"]}',timeout=300)
                    why=discord.ui.TextInput(label='Odůvodnění rozhodnutí',style=discord.TextStyle.paragraph,min_length=3,max_length=500)
                    m.add_item(why)
                    async def on_sub(s):
                        if s.user.id!=uid or not reviewer(s):return await respond(s,'Tato akce není dostupná.')
                        try:
                            note=clean(str(why),500);cur=store.get(r['id'])
                            if cur['author']==str(s.user.id) or cur['status']!='pending':raise ValueError('Posoudit lze pouze cizí čekající návrh.')
                        except ValueError as exc:return await respond(s,str(exc))
                        def operation(x):
                            if not reviewer(x):raise ValueError('Oprávnění už není dostupné.')
                            res=store.review(cur['id'],x.user.id,ok,note);return STATES[res['status']]
                        await s.response.send_message(('Schválením otevřeš návrh komunitnímu hlasování.' if ok else 'Návrh bude vrácen autorovi k dopracování.'),embed=validate_embed(card(cur,True)),view=Decision(s.user.id,operation),ephemeral=True,allowed_mentions=none)
                    m.on_submit=on_sub;await ev.response.send_modal(m)
                b.callback=rev_cb;v.add_item(b)
        if r['status']=='returned' and own and participate(j):
            rb=discord.ui.Button(label='Upravit návrh',style=discord.ButtonStyle.primary,row=row)
            async def edit_cb(ev):
                if ev.user.id!=uid or not participate(ev):return await respond(ev,'Úprava není dostupná.')
                try:cur=store.get(r['id'])
                except ValueError:return await respond(ev,'Návrh není dostupný.')
                if cur['author']!=str(ev.user.id) or cur['status']!='returned':return await respond(ev,'Upravit lze pouze vlastní vrácený návrh.')
                modal=discord.ui.Modal(title=f'Upravit návrh #{cur["id"]}',timeout=300)
                ti=discord.ui.TextInput(label='Název návrhu',min_length=3,max_length=100,default=cur['title'][:100])
                bi=discord.ui.TextInput(label='Problém, návrh a přínos',style=discord.TextStyle.paragraph,min_length=20,max_length=1200,default=cur['body'][:1200])
                modal.add_item(ti);modal.add_item(bi)
                async def on_sub(s):
                    if s.user.id!=uid or not participate(s):return await respond(s,'Formulář již není dostupný.')
                    try:updated=store.revise(cur['id'],s.user.id,ti.value,bi.value,bool(cur['credit']),True)
                    except ValueError as exc:return await respond(s,str(exc))
                    await s.response.send_message('Upravený návrh byl znovu odeslán ke kontrole týmem.',embed=validate_embed(card(updated,True)),ephemeral=True,allowed_mentions=none)
                modal.on_submit=on_sub;await ev.response.send_modal(modal)
            rb.callback=edit_cb;v.add_item(rb)
        if own and r['status'] in ('pending','returned','open','review') and participate(j):
            wb=discord.ui.Button(label='Stáhnout návrh',style=discord.ButtonStyle.secondary,row=row)
            async def wd_cb(ev):
                if ev.user.id!=uid or not participate(ev):return await respond(ev,'Návrh není dostupný.')
                try:cur=store.get(r['id'])
                except ValueError:return await respond(ev,'Návrh není dostupný.')
                if cur['author']!=str(ev.user.id) or cur['status'] not in ('pending','returned','open','review'):return await respond(ev,'Návrh není dostupný ke stažení.')
                def operation(x):store.withdraw(cur['id'],x.user.id);return 'Návrh byl stažen, text a hlasy odstraněny z aktivní evidence.'
                await ev.response.send_message('Stažením odstraníš text a hlasy z aktivní evidence.',embed=validate_embed(card(cur,True)),view=Decision(ev.user.id,operation),ephemeral=True,allowed_mentions=none)
            wb.callback=wd_cb;v.add_item(wb)
        transitions=sorted(TRANSITIONS.get(r['status'],set()))
        if r['status'] in PUBLIC and reviewer(j) and not own and transitions:
            ssel=discord.ui.Select(placeholder='Změnit stav návrhu (tým)…',row=row+1,options=[discord.SelectOption(label=STATES[st],value=st) for st in transitions])
            async def st_cb(ev):
                if ev.user.id!=uid or not reviewer(ev):return await respond(ev,'Tato akce není dostupná.')
                target_st=ssel.values[0]
                m=discord.ui.Modal(title=f'Stav #{r["id"]}: {STATES[target_st]}'[:45],timeout=300)
                why=discord.ui.TextInput(label='Odůvodnění změny stavu',style=discord.TextStyle.paragraph,min_length=3,max_length=500)
                m.add_item(why)
                async def on_sub(s):
                    if s.user.id!=uid or not reviewer(s):return await respond(s,'Tato akce není dostupná.')
                    try:
                        note=clean(str(why),500);cur=store.get(r['id'])
                        if cur['author']==str(s.user.id) or target_st not in TRANSITIONS.get(cur['status'],set()):raise ValueError('Tato změna stavu není dostupná.')
                    except ValueError as exc:return await respond(s,str(exc))
                    def operation(x):
                        if not reviewer(x):raise ValueError('Oprávnění už není dostupné.')
                        res=store.decide(cur['id'],x.user.id,target_st,note);return STATES[res['status']]
                    await s.response.send_message('Nový stav: '+STATES[target_st]+'\nDůvod: '+safe(note),embed=validate_embed(card(cur)),view=Decision(s.user.id,operation),ephemeral=True,allowed_mentions=none)
                m.on_submit=on_sub;await ev.response.send_modal(m)
            ssel.callback=st_cb;v.add_item(ssel)
        return v if v.children else None
    async def listing(i,mode,page):
        if not read(i) or (mode=='pending' and not reviewer(i)):return await respond(i,'Přehled není dostupný.')
        rows=store.listing(mode,page,i.user.id)
        e=embed({'public':'Nápady komunity','mine':'Moje návrhy','pending':'Fronta návrhů'}[mode],f'Strana {page} · Vyber návrh níže pro detail, hlasování nebo posouzení.',TEAL,'COMMUNITY / IDEAS')
        for r in rows:e.add_field(name=f"#{r['id']} · "+(safe(r['title'],200) or 'Stažený návrh'),value=TOPICS[r['topic']]+' · '+STATES[r['status']],inline=False)
        if not rows:e.add_field(name='Žádné položky',value='Na této straně není žádný návrh.',inline=False)
        uid=i.user.id;v=discord.ui.View(timeout=300)
        if rows:
            pick=discord.ui.Select(placeholder='Otevřít návrh a akce',options=[discord.SelectOption(label=f"#{r['id']} · {(r['title'] or 'Stažený návrh')}"[:100],description=f"{TOPICS[r['topic']]} · {STATES[r['status']]}"[:100],value=str(r['id'])) for r in rows])
            async def opened(j):
                if j.user.id!=uid or not read(j):return await respond(j,'Návrh není dostupný.')
                try:r=store.get(int(pick.values[0]))
                except ValueError:return await respond(j,'Návrh není dostupný.')
                priv=r['author']==str(j.user.id) or reviewer(j)
                if r['status'] not in PUBLIC and not priv:return await respond(j,'Návrh není dostupný.')
                kw={'embed':validate_embed(card(r,priv)),'ephemeral':True,'allowed_mentions':none}
                pv=proposal_view(j,r)
                if pv is not None:kw['view']=pv
                await j.response.send_message(**kw)
            pick.callback=opened;v.add_item(pick)
        if page>1:
            pb=discord.ui.Button(label='Předchozí',style=discord.ButtonStyle.secondary,row=1)
            async def prev_cb(j):
                if j.user.id!=uid or not read(j):return await respond(j,'Přehled není dostupný.')
                await listing(j,mode,page-1)
            pb.callback=prev_cb;v.add_item(pb)
        if len(rows)==10 and page<100:
            nb=discord.ui.Button(label='Další',style=discord.ButtonStyle.secondary,row=1)
            async def next_cb(j):
                if j.user.id!=uid or not read(j):return await respond(j,'Přehled není dostupný.')
                await listing(j,mode,page+1)
            nb.callback=next_cb;v.add_item(nb)
        kw=dict(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
        if v.children:kw['view']=v
        await i.response.send_message(**kw)
    @group.command(name='upravit',description='Upravit vlastní vrácený návrh pro nové posouzení')
    async def revise_cmd(i:discord.Interaction,cislo:int,uvest_autora:bool|None=None):
        if not participate(i):return await respond(i,'Úprava není dostupná.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Návrh není dostupný.')
        if r['author']!=str(i.user.id) or r['status']!='returned':
            return await respond(i,'Upravit lze pouze vlastní vrácený návrh.')
        credit=bool(r['credit']) if uvest_autora is None else uvest_autora
        modal=discord.ui.Modal(title=f'Upravit návrh #{cislo}',timeout=300)
        ti=discord.ui.TextInput(label='Název návrhu',min_length=3,max_length=100,default=r['title'][:100])
        bi=discord.ui.TextInput(label='Problém, návrh a přínos',style=discord.TextStyle.paragraph,min_length=20,max_length=1200,default=r['body'][:1200])
        modal.add_item(ti);modal.add_item(bi)
        uid=i.user.id
        async def on_sub(j):
            if j.user.id!=uid or not participate(j):return await respond(j,'Formulář již není dostupný.')
            try:updated=store.revise(cislo,j.user.id,ti.value,bi.value,credit,True)
            except ValueError as exc:return await respond(j,str(exc))
            await j.response.send_message('Upravený návrh byl znovu odeslán ke kontrole týmem.',embed=validate_embed(card(updated,True)),ephemeral=True,allowed_mentions=none)
        modal.on_submit=on_sub
        await i.response.send_modal(modal)
    @group.command(name='prehled',description='Prohlédnout zveřejněné návrhy a rozhodnutí')
    async def public(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await listing(i,'public',strana)
    @group.command(name='moje',description='Přehled vlastních návrhů')
    async def mine(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await listing(i,'mine',strana)
    @group.command(name='fronta',description='Neveřejné návrhy čekající na kontrolu')
    async def queue(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await listing(i,'pending',strana)
    @group.command(name='detail',description='Detail návrhu a interaktivní hlasování')
    async def detail(i:discord.Interaction,cislo:int):
        if not read(i):return await respond(i,'Návrh není dostupný.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Návrh není dostupný.')
        private=r['author']==str(i.user.id) or reviewer(i)
        if r['status'] not in PUBLIC and not private:return await respond(i,'Návrh není dostupný.')
        kwargs={'embed':validate_embed(card(r,private)),'ephemeral':True,'allowed_mentions':none}
        pv=proposal_view(i,r)
        if pv is not None:kwargs['view']=pv
        await i.response.send_message(**kwargs)
    @group.command(name='posoudit',description='Schválit cizí návrh k hlasování nebo jej vrátit')
    async def review(i:discord.Interaction,cislo:int,schvalit:bool,duvod:str):
        if not reviewer(i):return await respond(i,'Tato akce není dostupná.')
        try:
            note=clean(duvod,500);r=store.get(cislo)
            if r['author']==str(i.user.id) or r['status']!='pending':raise ValueError('Posoudit lze pouze cizí čekající návrh.')
        except ValueError as exc:return await respond(i,str(exc))
        def operation(j):
            if not reviewer(j):raise ValueError('Oprávnění už není dostupné.')
            r=store.review(cislo,j.user.id,schvalit,note);return STATES[r['status']]
        await i.response.send_message('Schválením otevřeš návrh všem členům s přístupem do fóra návrhů. Zkontroluj soukromí, pravidla a obsah.',embed=card(r,True),view=Decision(i.user.id,operation),ephemeral=True,allowed_mentions=none)
    @group.command(name='rozhodnout',description='Změnit stav zveřejněného návrhu s odůvodněním')
    @app_commands.choices(stav=[app_commands.Choice(name=STATES[k],value=k) for k in ('review','accepted','declined','implemented','open')])
    async def decide(i:discord.Interaction,cislo:int,stav:app_commands.Choice[str],duvod:str):
        if not reviewer(i):return await respond(i,'Tato akce není dostupná.')
        try:
            note=clean(duvod,500);r=store.get(cislo)
            if r['author']==str(i.user.id) or stav.value not in TRANSITIONS.get(r['status'],set()):raise ValueError('Tato změna stavu není dostupná.')
        except ValueError as exc:return await respond(i,str(exc))
        def operation(j):
            if not reviewer(j):raise ValueError('Oprávnění už není dostupné.')
            r=store.decide(cislo,j.user.id,stav.value,note);return STATES[r['status']]
        await i.response.send_message('Nový stav: '+STATES[stav.value]+'\nDůvod: '+safe(note),embed=card(r),view=Decision(i.user.id,operation),ephemeral=True,allowed_mentions=none)
    @group.command(name='stahnout',description='Stáhnout vlastní nedokončený návrh a jeho hlasy')
    async def withdraw(i:discord.Interaction,cislo:int):
        if not participate(i):return await respond(i,'Návrh není dostupný.')
        try:
            r=store.get(cislo)
            if r['author']!=str(i.user.id) or r['status'] not in ('pending','returned','open','review'):raise ValueError('Návrh není dostupný ke stažení.')
        except ValueError as exc:return await respond(i,str(exc))
        def operation(j):store.withdraw(cislo,j.user.id);return 'Návrh byl stažen, text a hlasy odstraněny z aktivní evidence.'
        await i.response.send_message('Stažením odstraníš text a hlasy z aktivní evidence. Zůstane minimální záznam o stažení; již sdílené kopie a zálohy nezmizí automaticky.',embed=card(r,True),view=Decision(i.user.id,operation),ephemeral=True,allowed_mentions=none)
    @group.command(name='skryt',description='Skrýt závadný zveřejněný návrh s odůvodněním')
    async def hide(i:discord.Interaction,cislo:int,duvod:str):
        if not reviewer(i):return await respond(i,'Tato akce není dostupná.')
        try:
            note=clean(duvod,500);r=store.get(cislo)
            if r['author']==str(i.user.id) or r['status'] not in PUBLIC:raise ValueError('Skrýt lze pouze zveřejněný cizí návrh.')
        except ValueError as exc:return await respond(i,str(exc))
        def operation(j):
            if not reviewer(j):raise ValueError('Oprávnění už není dostupné.')
            store.hide(cislo,j.user.id,note);return 'Návrh byl skryt z komunitního přehledu. Autor a pověřený tým mají nadále přístup k evidenci.'
        e=embed('Skrytí návrhu', 'Návrh zmizí z komunitního přehledu a hlasování bude zastaveno. Podklady zůstanou v neveřejné evidenci; nejde o smazání.',0xAB400D,'COMMUNITY / REVIEW')
        e.add_field(name='Návrh',value=f"#{r['id']} · "+safe(r['title'],200),inline=False)
        e.add_field(name='Důvod sdílený s autorem',value=safe(note),inline=False)
        await i.response.send_message(embed=e,view=Decision(i.user.id,operation),ephemeral=True,allowed_mentions=none)
    class IdeasPanel(discord.ui.View):
        def __init__(self):super().__init__(timeout=None)
        @discord.ui.button(label='Prohlédnout návrhy',style=discord.ButtonStyle.primary,custom_id='polygon:ideas:browse:v1')
        async def browse(self,i,button):await listing(i,'public',1)
        @discord.ui.button(label='Jak přidat nápad',style=discord.ButtonStyle.secondary,custom_id='polygon:ideas:guide:v1')
        async def guide(self,i,button):
            if not read(i):return await respond(i,'Nápady nejsou dostupné.')
            e=embed('Tvůj nápad má prostor','Vyber oblast níže a rovnou otevři formulář návrhu. Po kontrole týmem se návrh otevře komunitnímu hlasování.',0x313131,'COMMUNITY / IDEAS')
            e.add_field(name='Soukromí a autorství',value='Výchozí návrh neuvádí autora veřejně (chceš-li veřejný kredit, použij **/napady pridat** s `uvest_autora:true`). Citlivá hlášení patří do **/ticket**.',inline=False)
            e.add_field(name='Jak se rozhoduje',value='Hlasování je poradní. Tým zveřejní odůvodnění dalšího postupu.',inline=False)
            kw={'embed':validate_embed(e),'ephemeral':True,'allowed_mentions':none}
            if participate(i):
                uid=i.user.id;v=discord.ui.View(timeout=180)
                tsel=discord.ui.Select(placeholder='Vyber oblast a založ návrh…',options=[discord.SelectOption(label=lbl,value=k) for k,lbl in TOPICS.items()])
                async def picked(j):
                    if j.user.id!=uid or not participate(j):return await respond(j,'Formulář není dostupný.')
                    topic=tsel.values[0]
                    ce=embed('Potvrzení návrhu',f'Oblast: **{TOPICS[topic]}**\nNázev, popis a oblast budou po schválení veřejné. Autor nebude veřejně uveden; tým má přístup k internímu záznamu.',0x313131,'COMMUNITY / IDEAS')
                    v.stop()
                    await j.response.edit_message(embed=validate_embed(ce),view=Consent(uid,topic,False),allowed_mentions=none)
                tsel.callback=picked;v.add_item(tsel)
                mine_b=discord.ui.Button(label='Moje návrhy',style=discord.ButtonStyle.secondary,row=1)
                async def mine_cb(j):
                    if j.user.id!=uid or not read(j):return await respond(j,'Přehled není dostupný.')
                    await listing(j,'mine',1)
                mine_b.callback=mine_cb;v.add_item(mine_b)
                kw['view']=v
            await i.response.send_message(**kw)
    bot.tree.add_command(group,guild=guild)
    return group,IdeasPanel


IDEAS_IDS={'polygon:ideas:browse:v1','polygon:ideas:guide:v1'}
SEED_TEXT='Popiš problém, koho ovlivňuje a jak by se dal řešit. Citlivá hlášení patří moderátorům.'

async def sync_ideas_panel(bot,g,installer,parent_id,view_factory):
    """Attach buttons only to the original unarchived installer forum starter."""
    try:
        if parent_id is None:return 'not-configured'
        state=json.loads((Path(installer)/'state'/f'{g.id}-server.json').read_text())
        tid=state.get('forums',{}).get('suggestions')
        if not tid:return 'not-configured'
        if str(state.get('channels',{}).get('suggestions'))!=str(parent_id):return 'state-mismatch'
        thread=await bot.fetch_channel(int(tid))
        if not isinstance(thread,discord.Thread) or thread.guild.id!=g.id or thread.parent_id!=parent_id or thread.owner_id!=bot.user.id:
            return 'unmanaged-thread'
        if thread.archived or thread.locked:return 'archived-or-locked'
        m=await thread.fetch_message(thread.id)
        if m.author.id!=bot.user.id or m.webhook_id is not None or m.content!=SEED_TEXT:
            return 'unmanaged-message'
        if any(not getattr(row,'children',None) for row in m.components):return 'custom-components-preserved'
        children=[child for row in m.components for child in row.children]
        ids={getattr(child,'custom_id',None) for child in children}
        if ids-IDEAS_IDS or len(ids)!=len(children):return 'custom-components-preserved'
        if ids==IDEAS_IDS:return 'already-current'
        await m.edit(view=view_factory(),allowed_mentions=discord.AllowedMentions.none())
        return 'updated'
    except (OSError,ValueError,TypeError,KeyError,AttributeError,discord.HTTPException):
        logging.getLogger('polygon.culture').warning('Ideas panel unavailable; existing forum preserved')
        return 'unavailable'
