"""Interactive Polygon Learning Hub UI — accessible via /uceni and /polygon dashboard."""
import discord
from discord import app_commands
from learning import SUBJECTS,DIFFICULTIES,LANGUAGES,PRICING,CREDENTIALS,PROGRESS_STATES,ROADMAPS
from design import card,safe_text

def register(bot,guild,roles,channels,store,embed,respond,check_guild,knowledge=None):
    group=app_commands.Group(name='uceni',description='Polygon Learning: ověřené kurzy, studijní cesty a vlastní postup')
    none=discord.AllowedMentions.none()
    role_by_id={rid:name for name,rid in roles.items()}

    def eligible(i):
        return check_guild(i) and not i.user.bot and not i.user.pending

    def member_role_names(member):
        return [role_by_id[r.id] for r in getattr(member,'roles',()) if r.id in role_by_id]

    def resource_card(r,progress=None):
        tone='accent' if r['pricing'] in ('free','free_paid_exam') else 'neutral'
        meta=(
            f"**Poskytovatel:** {safe_text(r['provider'],80)}\n"
            f"**Obor:** {SUBJECTS[r['subject']]} · **Úroveň:** {DIFFICULTIES[r['difficulty']]} · **Jazyk:** {LANGUAGES[r['language']]}\n"
            f"**Cena:** {PRICING[r['pricing']]} · **Doklad:** {CREDENTIALS[r['credential']]}\n"
            f"**Délka:** {safe_text(r['duration'],60)} · **Přístup:** {safe_text(r['access_req'],120)}"
        )
        fields=[('Přehled',meta,False)]
        if r['prerequisites'] and r['prerequisites']!='Žádné':
            fields.append(('Předpoklady',safe_text(r['prerequisites'],140),True))
        fields.append(('Ověřeno',safe_text(r['verified_at'],20),True))
        if progress:
            fields.append(('Tvůj záznam',PROGRESS_STATES.get(progress,progress)+' *(vlastní evidence — Polygon neověřuje absolvování externích kurzů)*',False))
        return card(safe_text(r['title'],180),safe_text(r['summary'],600),tone=tone,section='LEARNING / RESOURCE',fields=fields)

    class ResourceView(discord.ui.View):
        def __init__(self,uid,r,cur_state,back_cb=None):
            super().__init__(timeout=300);self.uid=uid;self.r=r;self.back_cb=back_cb
            self.add_item(discord.ui.Button(label='Otevřít oficiální kurz',style=discord.ButtonStyle.link,url=r['url'],row=0))
            for lbl,st,sty in (
                ('Uložit','saved',discord.ButtonStyle.secondary),
                ('Studuji','in_progress',discord.ButtonStyle.primary),
                ('Dokončeno','completed',discord.ButtonStyle.success),
            ):
                b=discord.ui.Button(label=lbl,style=sty,disabled=(cur_state==st),row=1)
                async def act(ev,target=st):
                    if ev.user.id!=self.uid or not eligible(ev):return await respond(ev,'Tato akce není dostupná.')
                    try:new_st=store.set_progress(ev.user.id,self.r['id'],target)
                    except ValueError as exc:return await respond(ev,str(exc))
                    self.stop()
                    await ev.response.edit_message(embed=resource_card(self.r,new_st),view=ResourceView(self.uid,self.r,new_st,self.back_cb),allowed_mentions=none)
                b.callback=act;self.add_item(b)
            if cur_state:
                rm=discord.ui.Button(label='Odebrat záznam',style=discord.ButtonStyle.secondary,row=1)
                async def rm_cb(ev):
                    if ev.user.id!=self.uid or not eligible(ev):return await respond(ev,'Tato akce není dostupná.')
                    store.set_progress(ev.user.id,self.r['id'],None)
                    self.stop()
                    await ev.response.edit_message(embed=resource_card(self.r,None),view=ResourceView(self.uid,self.r,None,self.back_cb),allowed_mentions=none)
                rm.callback=rm_cb;self.add_item(rm)
            if back_cb:
                bk=discord.ui.Button(label='Zpět',style=discord.ButtonStyle.secondary,row=1)
                async def bk_cb(ev):
                    if ev.user.id!=self.uid or not eligible(ev):return await respond(ev,'Tato akce není dostupná.')
                    self.stop();await back_cb(ev)
                bk.callback=bk_cb;self.add_item(bk)

    def render_browse(uid,subject=None,difficulty=None,free_only=False,certs_only=False,query='',page=1):
        rows,total=store.browse(subject=subject,difficulty=difficulty,free_only=free_only,certs_only=certs_only,query=query,page=page,page_size=7)
        prog=store.progress_map(uid)
        parts=[]
        if subject:parts.append(SUBJECTS[subject])
        if difficulty:parts.append(DIFFICULTIES[difficulty])
        if free_only:parts.append('Pouze zdarma / bezplatný základ')
        if certs_only:parts.append('Odznaky a certifikace')
        if query:parts.append(f'„{safe_text(query,40)}“')
        subtitle=(' · '.join(parts) if parts else 'Všechny ověřené zdroje')+f' · {total} položek'
        fields=[]
        for r in rows:
            mark={'saved':'[Uloženo] ','in_progress':'[Studuji] ','completed':'[Hotovo] '}.get(prog.get(r['id']),'')
            fields.append((
                f"{mark}{safe_text(r['title'],180)}",
                f"{safe_text(r['provider'],60)} · {DIFFICULTIES[r['difficulty']]} · {PRICING[r['pricing']]}",
                False,
            ))
        if not rows:
            if store.count_published()==0:
                fields.append(('Katalog zatím není inicializován','Vlastník může zavést ověřený startovní katalog 34 zdrojů v `/system centrum` → Obsah a katalogy.',False))
            else:
                fields.append(('Žádné výsledky','Zkus zrušit část filtrů nebo otevři doporučené studijní cesty.',False))
        e=card('Polygon Learning',subtitle,tone='accent' if rows else 'muted',section='LEARNING / CATALOG',fields=fields)
        v=discord.ui.View(timeout=300)
        if rows:
            sel=discord.ui.Select(placeholder='Otevřít kurz a uložit postup…',row=0,options=[
                discord.SelectOption(label=safe_text(r['title'],95),description=f"{r['provider']} · {PRICING[r['pricing']]}"[:100],value=str(r['id'])) for r in rows
            ])
            async def opened(ev):
                if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
                r=store.get(int(sel.values[0]))
                st=store.progress_map(uid).get(r['id'])
                v.stop()
                async def go_back(back_ev):
                    e2,v2=render_browse(uid,subject,difficulty,free_only,certs_only,query,page)
                    await back_ev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
                await ev.response.edit_message(embed=resource_card(r,st),view=ResourceView(uid,r,st,go_back),allowed_mentions=none)
            sel.callback=opened;v.add_item(sel)
        subj_sel=discord.ui.Select(placeholder='Filtrovat podle oboru…',row=1,options=[
            discord.SelectOption(label='Všechny obory',value='_all',default=subject is None),
            *[discord.SelectOption(label=lbl,value=k,default=subject==k) for k,lbl in SUBJECTS.items()],
        ])
        async def subj_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
            val=None if subj_sel.values[0]=='_all' else subj_sel.values[0]
            v.stop();e2,v2=render_browse(uid,val,difficulty,free_only,certs_only,query,1)
            await ev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
        subj_sel.callback=subj_cb;v.add_item(subj_sel)

        # Compact filter & navigation row
        b_free=discord.ui.Button(label='Zdarma: zap' if free_only else 'Jen zdarma',style=discord.ButtonStyle.primary if free_only else discord.ButtonStyle.secondary,row=2)
        async def free_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
            v.stop();e2,v2=render_browse(uid,subject,difficulty,not free_only,certs_only,query,1)
            await ev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
        b_free.callback=free_cb;v.add_item(b_free)

        b_beg=discord.ui.Button(label='Začátečník: zap' if difficulty=='beginner' else 'Pro začátečníky',style=discord.ButtonStyle.primary if difficulty=='beginner' else discord.ButtonStyle.secondary,row=2)
        async def beg_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
            v.stop();e2,v2=render_browse(uid,subject,None if difficulty=='beginner' else 'beginner',free_only,certs_only,query,1)
            await ev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
        b_beg.callback=beg_cb;v.add_item(b_beg)

        b_cert=discord.ui.Button(label='Certifikace: zap' if certs_only else 'Certifikace',style=discord.ButtonStyle.primary if certs_only else discord.ButtonStyle.secondary,row=2)
        async def cert_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
            v.stop();e2,v2=render_browse(uid,subject,difficulty,free_only,not certs_only,query,1)
            await ev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
        b_cert.callback=cert_cb;v.add_item(b_cert)

        b_rm=discord.ui.Button(label='Studijní cesty',style=discord.ButtonStyle.secondary,row=2)
        async def rm_btn(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            v.stop();e2,v2=render_roadmap(uid,'cyber')
            await ev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
        b_rm.callback=rm_btn;v.add_item(b_rm)

        b_my=discord.ui.Button(label='Můj postup',style=discord.ButtonStyle.secondary,row=2)
        async def my_btn(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            v.stop();e2,v2=render_mine(uid)
            await ev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
        b_my.callback=my_btn;v.add_item(b_my)

        if page>1:
            pb=discord.ui.Button(label='Předchozí',style=discord.ButtonStyle.secondary,row=3)
            async def p_cb(ev):
                if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
                v.stop();e2,v2=render_browse(uid,subject,difficulty,free_only,certs_only,query,page-1)
                await ev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
            pb.callback=p_cb;v.add_item(pb)
        if page*7<total and page<100:
            nb=discord.ui.Button(label='Další strana',style=discord.ButtonStyle.secondary,row=3)
            async def n_cb(ev):
                if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
                v.stop();e2,v2=render_browse(uid,subject,difficulty,free_only,certs_only,query,page+1)
                await ev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
            nb.callback=n_cb;v.add_item(nb)
        return e,v

    def render_roadmap(uid,key='cyber'):
        data=store.roadmap_detail(key,uid)
        fields=[]
        if data['resources']:
            lines=[]
            for idx,r in enumerate(data['resources'],1):
                st={'saved':' · uloženo','in_progress':' · studuji','completed':' · hotovo'}.get(r.get('progress_state'),'')
                lines.append(f"{idx}. **{safe_text(r['title'],80)}** ({r['provider']}) — {PRICING[r['pricing']]}{st}")
            fields.append(('Doporučený postup (externí kurzy)', '\n'.join(lines), False))
        else:
            fields.append(('Externí kurzy','Startovní katalog zdrojů zatím nebyl zaveden.',False))
        cp=data.get('challenge_progress')
        if cp:
            nxt=f"Další výzva: **#{cp['next']['id']} {safe_text(cp['next']['title'],80)}**" if cp.get('next') else ('Trasa výzev dokončena.' if cp['total'] else 'Výzvy v této trase zatím nejsou zveřejněny.')
            fields.append((f"Praktické výzvy Polygonu ({cp['solved']}/{cp['total']})",nxt,False))
        if knowledge is not None:
            arts=knowledge.search(topic=data['knowledge_topic'],page=1)[:3]
            if arts:
                fields.append(('Články ve Znalostní bázi','\n'.join(f"• **#{a['id']}** {safe_text(a['title'],90)}" for a in arts),False))
        e=card(f"Studijní cesta · {data['title']}",data['summary'],tone='accent',section='LEARNING / ROADMAP',fields=fields)
        v=discord.ui.View(timeout=300)
        rsel=discord.ui.Select(placeholder='Vybrat jinou studijní cestu…',row=0,options=[
            discord.SelectOption(label=rm['title'][:100],value=k,default=k==key) for k,rm in ROADMAPS.items()
        ])
        async def r_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            v.stop();e2,v2=render_roadmap(uid,rsel.values[0])
            await ev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
        rsel.callback=r_cb;v.add_item(rsel)
        if data['resources']:
            psel=discord.ui.Select(placeholder='Otevřít kurz z této cesty…',row=1,options=[
                discord.SelectOption(label=safe_text(r['title'],95),description=r['provider'][:100],value=str(r['id'])) for r in data['resources']
            ])
            async def p_cb(ev):
                if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
                r=store.get(int(psel.values[0]))
                st=store.progress_map(uid).get(r['id'])
                v.stop()
                async def go_back(bev):
                    e2,v2=render_roadmap(uid,key)
                    await bev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
                await ev.response.edit_message(embed=resource_card(r,st),view=ResourceView(uid,r,st,go_back),allowed_mentions=none)
            psel.callback=p_cb;v.add_item(psel)
        practice=discord.ui.Button(label='Praktické výzvy a trénink',style=discord.ButtonStyle.primary,row=2)
        async def open_practice(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            group=bot.tree.get_command('vyzvy',guild=guild)
            if group is None:return await respond(ev,'Výzvy nejsou dostupné.')
            await group.get_command('pokrok').callback(ev)
        practice.callback=open_practice;v.add_item(practice)
        back=discord.ui.Button(label='Zpět do katalogu',style=discord.ButtonStyle.secondary,row=2)
        async def back_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            v.stop();e2,v2=render_browse(uid)
            await ev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
        back.callback=back_cb;v.add_item(back)
        return e,v

    def render_mine(uid,state=None):
        s=store.progress_summary(uid)
        rows=store.member_items(uid,state=state,page=1,page_size=10)
        summary=f"Uloženo: **{s['saved']}** · Studuji: **{s['in_progress']}** · Dokončeno: **{s['completed']}**\n*Vlastní evidence — externí kurzy Polygon nezávisle neověřuje.*"
        fields=[]
        for r in rows:
            fields.append((f"{safe_text(r['title'],160)}",f"{r['provider']} · **{PROGRESS_STATES[r['progress_state']]}**",False))
        if not rows:
            fields.append(('Zatím bez záznamů','Otevři katalog a ulož si první kurz, nebo si vyber studijní cestu.',False))
        e=card('Můj studijní postup',summary,tone='neutral',section='LEARNING / PROGRESS',fields=fields)
        v=discord.ui.View(timeout=300)
        if rows:
            sel=discord.ui.Select(placeholder='Upravit stav kurzu nebo otevřít odkaz…',row=0,options=[
                discord.SelectOption(label=safe_text(r['title'],95),description=PROGRESS_STATES[r['progress_state']],value=str(r['id'])) for r in rows
            ])
            async def opened(ev):
                if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
                r=store.get(int(sel.values[0]))
                st=store.progress_map(uid).get(r['id'])
                v.stop()
                async def go_back(bev):
                    e2,v2=render_mine(uid,state)
                    await bev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
                await ev.response.edit_message(embed=resource_card(r,st),view=ResourceView(uid,r,st,go_back),allowed_mentions=none)
            sel.callback=opened;v.add_item(sel)
        back=discord.ui.Button(label='Otevřít katalog',style=discord.ButtonStyle.primary,row=1)
        async def b_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            v.stop();e2,v2=render_browse(uid)
            await ev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
        back.callback=b_cb;v.add_item(back)
        return e,v

    async def open_learning(i,subject=None,free_only=False):
        if not eligible(i):return await respond(i,'Polygon Learning je dostupný členům po dokončení vstupu.')
        e,v=render_browse(i.user.id,subject=subject,free_only=free_only)
        await i.response.send_message(embed=e,view=v,ephemeral=True,allowed_mentions=none)

    async def open_recommended(i):
        if not eligible(i):return await respond(i,'Doporučení jsou dostupná členům po dokončení vstupu.')
        recs,subjs=store.recommend_for_roles(i.user.id,member_role_names(i.user),limit=5)
        fields=[]
        for r in recs:
            fields.append((safe_text(r['title'],160),f"{r['provider']} · {DIFFICULTIES[r['difficulty']]} · {PRICING[r['pricing']]}",False))
        if not recs:
            fields.append(('Zatím bez doporučení','Otevři kompletní katalog nebo si v `/role` vyber odborné zájmy.',False))
        e=card('Doporučené studium pro tebe','Vybráno podle tvých odborných rolí na serveru ('+', '.join(SUBJECTS[s] for s in subjs[:3])+').',tone='accent',section='LEARNING / FOR YOU',fields=fields)
        v=discord.ui.View(timeout=300)
        if recs:
            sel=discord.ui.Select(placeholder='Otevřít doporučený kurz…',row=0,options=[
                discord.SelectOption(label=safe_text(r['title'],95),description=f"{r['provider']} · {PRICING[r['pricing']]}"[:100],value=str(r['id'])) for r in recs
            ])
            async def opened(ev):
                if ev.user.id!=i.user.id or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
                r=store.get(int(sel.values[0]));st=store.progress_map(ev.user.id).get(r['id'])
                v.stop()
                async def go_back(bev):
                    e2,v2=render_browse(ev.user.id)
                    await bev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
                await ev.response.edit_message(embed=resource_card(r,st),view=ResourceView(ev.user.id,r,st,go_back),allowed_mentions=none)
            sel.callback=opened;v.add_item(sel)
        all_b=discord.ui.Button(label='Celý katalog',style=discord.ButtonStyle.secondary,row=1)
        async def all_cb(ev):
            if ev.user.id!=i.user.id or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
            v.stop();e2,v2=render_browse(ev.user.id)
            await ev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
        all_b.callback=all_cb;v.add_item(all_b)
        rm_b=discord.ui.Button(label='Studijní cesty',style=discord.ButtonStyle.secondary,row=1)
        async def rm_cb(ev):
            if ev.user.id!=i.user.id or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            v.stop();e2,v2=render_roadmap(ev.user.id,subjs[0] if subjs else 'cyber')
            await ev.response.edit_message(embed=e2,view=v2,allowed_mentions=none)
        rm_b.callback=rm_cb;v.add_item(rm_b)
        await i.response.send_message(embed=e,view=v,ephemeral=True,allowed_mentions=none)

    @group.command(name='katalog',description='Procházet ověřené kurzy, laboratoře a certifikační cesty')
    @app_commands.choices(obor=[app_commands.Choice(name=v,value=k) for k,v in SUBJECTS.items()],obtiznost=[app_commands.Choice(name=v,value=k) for k,v in DIFFICULTIES.items()])
    async def catalog_cmd(i:discord.Interaction,obor:app_commands.Choice[str]|None=None,obtiznost:app_commands.Choice[str]|None=None,jen_zdarma:bool=False,hledat:str=''):
        if not eligible(i):return await respond(i,'Polygon Learning není dostupný.')
        e,v=render_browse(i.user.id,obor.value if obor else None,obtiznost.value if obtiznost else None,jen_zdarma,False,hledat,1)
        await i.response.send_message(embed=e,view=v,ephemeral=True,allowed_mentions=none)

    @group.command(name='cesty',description='Kurátorské studijní cesty (kurzy, výzvy a znalosti)')
    @app_commands.choices(obor=[app_commands.Choice(name=v['title'][:100],value=k) for k,v in ROADMAPS.items()])
    async def roadmaps_cmd(i:discord.Interaction,obor:app_commands.Choice[str]|None=None):
        if not eligible(i):return await respond(i,'Studijní cesty nejsou dostupné.')
        e,v=render_roadmap(i.user.id,obor.value if obor else 'cyber')
        await i.response.send_message(embed=e,view=v,ephemeral=True,allowed_mentions=none)

    @group.command(name='doporuceni',description='Osobní doporučení kurzů podle tvých rolí na serveru')
    async def recommend_cmd(i:discord.Interaction):
        await open_recommended(i)

    @group.command(name='moje',description='Tvoje uložené kurzy a vlastní studijní postup')
    async def mine_cmd(i:discord.Interaction):
        if not eligible(i):return await respond(i,'Přehled není dostupný.')
        e,v=render_mine(i.user.id)
        await i.response.send_message(embed=e,view=v,ephemeral=True,allowed_mentions=none)

    bot.tree.add_command(group,guild=guild)
    return {'group':group,'open':open_learning,'recommend':open_recommended,'roadmap':render_roadmap}
