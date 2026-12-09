"""Interactive CYLAB Learning Hub UI (Discord Components V2) — /uceni and /cylab."""
import discord
from discord import app_commands
from learning import SUBJECTS,DIFFICULTIES,LANGUAGES,PRICING,CREDENTIALS,PROGRESS_STATES,ROADMAPS
from design import (
    SIGNAL_ORANGE,GRAPHITE,SLATE,
    safe_text,v2_container,v2_text,v2_sep,v2_section,
)

def register(bot,guild,roles,channels,store,embed,respond,check_guild,knowledge=None):
    group=app_commands.Group(name='uceni',description='CYLAB Learning: ověřené kurzy, studijní cesty a vlastní postup')
    none=discord.AllowedMentions.none()
    role_by_id={rid:name for name,rid in roles.items()}

    def eligible(i):
        return check_guild(i) and not i.user.bot and not i.user.pending
    def can_mutate(i):
        return eligible(i) and not i.user.is_timed_out()

    def member_role_names(member):
        return [role_by_id[r.id] for r in getattr(member,'roles',()) if r.id in role_by_id]

    def state_tag(st):
        return {'saved':' · Uloženo','in_progress':' · Studuji','completed':' · Dokončeno'}.get(st,'')

    def current_resource(rid):
        try:r=store.get(rid)
        except ValueError:return None
        return r if r['status']=='published' else None

    class ResourceLayout(discord.ui.LayoutView):
        def __init__(self,uid,r,cur_state,back_cb=None):
            super().__init__(timeout=300);self.uid=uid;self.r=r;self.back_cb=back_cb
            accent=SIGNAL_ORANGE if r['pricing'] in ('free','free_paid_exam') else GRAPHITE
            header_text=(
                f"-# CYLAB LEARNING · {SUBJECTS[r['subject']].upper()}\n"
                f"## {safe_text(r['title'],180)}\n"
                f"{safe_text(r['summary'],600)}"
            )
            open_btn=discord.ui.Button(label='Otevřít kurz',style=discord.ButtonStyle.link,url=r['url'])
            meta_lines=[
                f"**Poskytovatel:** {safe_text(r['provider'],80)} · **Úroveň:** {DIFFICULTIES[r['difficulty']]} · **Jazyk:** {LANGUAGES[r['language']]}",
                f"**Cena:** {PRICING[r['pricing']]} · **Doklad:** {CREDENTIALS[r['credential']]}",
                f"**Délka:** {safe_text(r['duration'],60)} · **Přístup:** {safe_text(r['access_req'],120)}",
            ]
            if r['prerequisites'] and r['prerequisites']!='Žádné':
                meta_lines.append(f"**Předpoklady:** {safe_text(r['prerequisites'],140)}")
            if cur_state:
                meta_lines.append(f"**Tvůj stav:** {PROGRESS_STATES.get(cur_state,cur_state)}")
            meta_lines.append(f"-# Ověřeno {safe_text(r['verified_at'],20)} · Vlastní evidence (CYLAB neověřuje absolvování externích kurzů).")

            row_items=[]
            for lbl,st,sty in (
                ('Uložit','saved',discord.ButtonStyle.secondary),
                ('Studuji','in_progress',discord.ButtonStyle.primary),
                ('Dokončeno','completed',discord.ButtonStyle.success),
            ):
                b=discord.ui.Button(label=lbl,style=sty,disabled=(cur_state==st))
                async def act(ev,target=st):
                    if ev.user.id!=self.uid or not can_mutate(ev):return await respond(ev,'Tato akce není dostupná.')
                    try:new_st=store.set_progress(ev.user.id,self.r['id'],target)
                    except ValueError as exc:return await respond(ev,str(exc))
                    self.stop()
                    await ev.response.edit_message(view=ResourceLayout(self.uid,self.r,new_st,self.back_cb),allowed_mentions=none)
                b.callback=act;row_items.append(b)
            if cur_state:
                rm=discord.ui.Button(label='Odebrat',style=discord.ButtonStyle.secondary)
                async def rm_cb(ev):
                    if ev.user.id!=self.uid or not eligible(ev):return await respond(ev,'Tato akce není dostupná.')
                    try:store.set_progress(ev.user.id,self.r['id'],None)
                    except ValueError as exc:return await respond(ev,str(exc))
                    self.stop()
                    await ev.response.edit_message(view=ResourceLayout(self.uid,self.r,None,self.back_cb),allowed_mentions=none)
                rm.callback=rm_cb;row_items.append(rm)
            if back_cb:
                bk=discord.ui.Button(label='Zpět',style=discord.ButtonStyle.secondary)
                async def bk_cb(ev):
                    if ev.user.id!=self.uid or not eligible(ev):return await respond(ev,'Tato akce není dostupná.')
                    self.stop();await back_cb(ev)
                bk.callback=bk_cb;row_items.append(bk)

            self.add_item(v2_container(
                v2_section(header_text,open_btn),
                v2_sep(),
                v2_text('\n'.join(meta_lines)),
                v2_sep(),
                discord.ui.ActionRow(*row_items),
                accent=accent,
            ))

    def render_browse(uid,subject=None,difficulty=None,free_only=False,certs_only=False,query='',page=1):
        per_page=5
        rows,total=store.browse(subject=subject,difficulty=difficulty,free_only=free_only,certs_only=certs_only,query=query,page=page,page_size=per_page)
        prog=store.progress_map(uid)
        parts=[]
        if subject:parts.append(SUBJECTS[subject])
        if difficulty:parts.append(DIFFICULTIES[difficulty])
        if free_only:parts.append('Zdarma')
        if certs_only:parts.append('Odznaky a certifikace')
        if query:parts.append(f'„{safe_text(query,40)}“')
        pages=max(1,(total+per_page-1)//per_page)
        subtitle=(' · '.join(parts) if parts else 'Všechny ověřené zdroje')+f' · {total} položek · strana {page}/{pages}'

        view=discord.ui.LayoutView(timeout=300)
        items=[
            v2_text(f"-# CYLAB LEARNING · KATALOG\n## Kurzy, laboratoře a certifikační příprava\n-# {subtitle}"),
            v2_sep(),
        ]
        if rows:
            for r in rows:
                st=prog.get(r['id'])
                line=(
                    f"**{safe_text(r['title'],120)}**\n"
                    f"-# {safe_text(r['provider'],50)} · {DIFFICULTIES[r['difficulty']]} · {PRICING[r['pricing']]}{state_tag(st)}"
                )
                det=discord.ui.Button(label='Detail',style=discord.ButtonStyle.secondary)
                async def opened(ev,res=r):
                    if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
                    res=current_resource(res['id'])
                    if res is None:return await respond(ev,'Kurz již není zveřejněn.')
                    st_now=store.progress_map(uid).get(res['id'])
                    view.stop()
                    async def go_back(bev):
                        await bev.response.edit_message(view=render_browse(uid,subject,difficulty,free_only,certs_only,query,page),allowed_mentions=none)
                    await ev.response.edit_message(view=ResourceLayout(uid,res,st_now,go_back),allowed_mentions=none)
                det.callback=opened
                items.append(v2_section(line,det))
        else:
            if store.count_published()==0:
                items.append(v2_text('**Katalog zatím není zaveden**\nVlastník může načíst startovní sadu ověřených zdrojů v `/system centrum` → Obsah a katalogy.'))
            else:
                items.append(v2_text('**Žádné odpovídající zdroje**\nZkus uvolnit část filtrů nebo otevři kurátorské studijní cesty.'))

        items.append(v2_sep())
        subj_sel=discord.ui.Select(placeholder='Filtrovat podle oboru…',options=[
            discord.SelectOption(label='Všechny obory',value='_all',default=subject is None),
            *[discord.SelectOption(label=lbl,value=k,default=subject==k) for k,lbl in SUBJECTS.items()],
        ])
        async def subj_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
            val=None if subj_sel.values[0]=='_all' else subj_sel.values[0]
            view.stop()
            await ev.response.edit_message(view=render_browse(uid,val,difficulty,free_only,certs_only,query,1),allowed_mentions=none)
        subj_sel.callback=subj_cb
        items.append(discord.ui.ActionRow(subj_sel))

        b_free=discord.ui.Button(label='Zdarma: zap' if free_only else 'Jen zdarma',style=discord.ButtonStyle.primary if free_only else discord.ButtonStyle.secondary)
        async def free_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
            view.stop();await ev.response.edit_message(view=render_browse(uid,subject,difficulty,not free_only,certs_only,query,1),allowed_mentions=none)
        b_free.callback=free_cb

        b_beg=discord.ui.Button(label='Začátečník: zap' if difficulty=='beginner' else 'Pro začátečníky',style=discord.ButtonStyle.primary if difficulty=='beginner' else discord.ButtonStyle.secondary)
        async def beg_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
            view.stop();await ev.response.edit_message(view=render_browse(uid,subject,None if difficulty=='beginner' else 'beginner',free_only,certs_only,query,1),allowed_mentions=none)
        b_beg.callback=beg_cb

        b_cert=discord.ui.Button(label='Certifikace: zap' if certs_only else 'Certifikace',style=discord.ButtonStyle.primary if certs_only else discord.ButtonStyle.secondary)
        async def cert_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
            view.stop();await ev.response.edit_message(view=render_browse(uid,subject,difficulty,free_only,not certs_only,query,1),allowed_mentions=none)
        b_cert.callback=cert_cb

        b_rm=discord.ui.Button(label='Studijní cesty',style=discord.ButtonStyle.secondary)
        async def rm_btn(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            view.stop();await ev.response.edit_message(view=render_roadmap(uid,subject if subject in ROADMAPS else 'cyber'),allowed_mentions=none)
        b_rm.callback=rm_btn

        b_my=discord.ui.Button(label='Můj postup',style=discord.ButtonStyle.secondary)
        async def my_btn(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            view.stop();await ev.response.edit_message(view=render_mine(uid),allowed_mentions=none)
        b_my.callback=my_btn

        items.append(discord.ui.ActionRow(b_free,b_beg,b_cert,b_rm,b_my))

        nav_btns=[]
        if page>1:
            pb=discord.ui.Button(label='Předchozí',style=discord.ButtonStyle.secondary)
            async def p_cb(ev):
                if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
                view.stop();await ev.response.edit_message(view=render_browse(uid,subject,difficulty,free_only,certs_only,query,page-1),allowed_mentions=none)
            pb.callback=p_cb;nav_btns.append(pb)
        if page*per_page<total and page<100:
            nb=discord.ui.Button(label='Další strana',style=discord.ButtonStyle.secondary)
            async def n_cb(ev):
                if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
                view.stop();await ev.response.edit_message(view=render_browse(uid,subject,difficulty,free_only,certs_only,query,page+1),allowed_mentions=none)
            nb.callback=n_cb;nav_btns.append(nb)
        if nav_btns:
            items.append(discord.ui.ActionRow(*nav_btns))

        view.add_item(v2_container(*items,accent=SIGNAL_ORANGE if rows else SLATE))
        return view

    def render_roadmap(uid,key='cyber'):
        data=store.roadmap_detail(key,uid)
        view=discord.ui.LayoutView(timeout=300)
        items=[
            v2_text(f"-# CYLAB LEARNING · STUDIJNÍ CESTA\n## {safe_text(data['title'],120)}\n{safe_text(data['summary'],400)}"),
            v2_sep(),
        ]
        res_list=data['resources'][:6]
        if res_list:
            for idx,r in enumerate(res_list,1):
                line=(
                    f"`0{idx}`　**{safe_text(r['title'],95)}**\n"
                    f"-# {safe_text(r['provider'],45)} · {PRICING[r['pricing']]}{state_tag(r.get('progress_state'))}"
                )
                det=discord.ui.Button(label='Detail',style=discord.ButtonStyle.secondary)
                async def opened(ev,res=r):
                    if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
                    res=current_resource(res['id'])
                    if res is None:return await respond(ev,'Kurz již není zveřejněn.')
                    st_now=store.progress_map(uid).get(res['id'])
                    view.stop()
                    async def go_back(bev):
                        await bev.response.edit_message(view=render_roadmap(uid,key),allowed_mentions=none)
                    await ev.response.edit_message(view=ResourceLayout(uid,res,st_now,go_back),allowed_mentions=none)
                det.callback=opened
                items.append(v2_section(line,det))
        else:
            items.append(v2_text('Startovní katalog zdrojů zatím nebyl zaveden.'))

        extra=[]
        cp=data.get('challenge_progress')
        if cp:
            nxt=f"Další výzva: **#{cp['next']['id']} {safe_text(cp['next']['title'],80)}**" if cp.get('next') else ('Trasa výzev dokončena.' if cp['total'] else 'Výzvy v této trase zatím nejsou zveřejněny.')
            extra.append(f"**Praktické výzvy CYLAB ({cp['solved']}/{cp['total']})**\n{nxt}")
        if knowledge is not None:
            arts=knowledge.search(topic=data['knowledge_topic'],page=1)[:3]
            if arts:
                extra.append('**Články ve Znalostní bázi**\n'+'\n'.join(f"• **#{a['id']}** {safe_text(a['title'],90)}" for a in arts))
        if extra:
            items.append(v2_sep())
            items.append(v2_text('\n\n'.join(extra)))

        items.append(v2_sep())
        rsel=discord.ui.Select(placeholder='Přepnout studijní cestu…',options=[
            discord.SelectOption(label=rm['title'][:100],value=k,default=k==key) for k,rm in ROADMAPS.items()
        ])
        async def r_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            view.stop();await ev.response.edit_message(view=render_roadmap(uid,rsel.values[0]),allowed_mentions=none)
        rsel.callback=r_cb
        items.append(discord.ui.ActionRow(rsel))

        practice=discord.ui.Button(label='Praktické výzvy a trénink',style=discord.ButtonStyle.primary)
        async def open_practice(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            grp=bot.tree.get_command('vyzvy',guild=guild)
            if grp is None:return await respond(ev,'Výzvy nejsou dostupné.')
            await grp.get_command('pokrok').callback(ev)
        practice.callback=open_practice

        back=discord.ui.Button(label='Zpět do katalogu',style=discord.ButtonStyle.secondary)
        async def back_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            view.stop();await ev.response.edit_message(view=render_browse(uid),allowed_mentions=none)
        back.callback=back_cb

        items.append(discord.ui.ActionRow(practice,back))
        view.add_item(v2_container(*items,accent=SIGNAL_ORANGE))
        return view

    def render_mine(uid,state=None,page=1):
        s=store.progress_summary(uid)
        total=s[state] if state else sum(s.values())
        pages=max(1,(total+5)//6)
        page=max(1,min(page,pages))
        rows=store.member_items(uid,state=state,page=page,page_size=6)
        view=discord.ui.LayoutView(timeout=300)
        items=[
            v2_text(
                f"-# CYLAB LEARNING · VLASTNÍ EVIDENCE\n"
                f"## Můj studijní postup\n"
                f"Uloženo: **{s['saved']}** · Studuji: **{s['in_progress']}** · Dokončeno: **{s['completed']}**\n"
                f"-# {PROGRESS_STATES[state] if state else 'Všechny stavy'} · {total} položek · strana {page}/{pages}\n"
                f"-# Externí kurzy si eviduješ soukromě; CYLAB jejich dokončení nezávisle neověřuje."
            ),
            v2_sep(),
        ]
        if rows:
            for r in rows:
                line=f"**{safe_text(r['title'],110)}**\n-# {safe_text(r['provider'],45)} · {PROGRESS_STATES[r['progress_state']]}"
                det=discord.ui.Button(label='Detail',style=discord.ButtonStyle.secondary)
                async def opened(ev,res=r):
                    if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
                    res=current_resource(res['id'])
                    if res is None:return await respond(ev,'Kurz již není zveřejněn.')
                    st_now=store.progress_map(uid).get(res['id'])
                    view.stop()
                    async def go_back(bev):
                        await bev.response.edit_message(view=render_mine(uid,state,page),allowed_mentions=none)
                    await ev.response.edit_message(view=ResourceLayout(uid,res,st_now,go_back),allowed_mentions=none)
                det.callback=opened
                items.append(v2_section(line,det))
        else:
            items.append(v2_text('V tomto stavu nemáš žádné kurzy.' if state else 'Zatím bez uložených kurzů. Otevři katalog nebo vyber studijní cestu.'))
        items.append(v2_sep())
        status_sel=discord.ui.Select(placeholder='Filtrovat studijní postup…',options=[
            discord.SelectOption(label='Všechny stavy',value='_all',default=state is None),
            *[discord.SelectOption(label=label,value=key,default=state==key) for key,label in PROGRESS_STATES.items()],
        ])
        async def status_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            val=None if status_sel.values[0]=='_all' else status_sel.values[0]
            view.stop();await ev.response.edit_message(view=render_mine(uid,val),allowed_mentions=none)
        status_sel.callback=status_cb
        items.append(discord.ui.ActionRow(status_sel))
        nav=[]
        for label,target in (('Předchozí',page-1),('Další strana',page+1)):
            if not 1<=target<=pages:continue
            b=discord.ui.Button(label=label,style=discord.ButtonStyle.secondary)
            async def page_cb(ev,dest=target):
                if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
                view.stop();await ev.response.edit_message(view=render_mine(uid,state,dest),allowed_mentions=none)
            b.callback=page_cb;nav.append(b)
        if nav:items.append(discord.ui.ActionRow(*nav))
        back=discord.ui.Button(label='Otevřít katalog',style=discord.ButtonStyle.primary)
        async def b_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            view.stop();await ev.response.edit_message(view=render_browse(uid),allowed_mentions=none)
        back.callback=b_cb
        rm_b=discord.ui.Button(label='Studijní cesty',style=discord.ButtonStyle.secondary)
        async def rm_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            view.stop();await ev.response.edit_message(view=render_roadmap(uid,'cyber'),allowed_mentions=none)
        rm_b.callback=rm_cb
        items.append(discord.ui.ActionRow(back,rm_b))
        view.add_item(v2_container(*items,accent=GRAPHITE))
        return view

    def render_recommended(uid,role_names):
        recs,subjs=store.recommend_for_roles(uid,role_names,limit=5)
        view=discord.ui.LayoutView(timeout=300)
        area_txt=', '.join(SUBJECTS[s] for s in subjs[:3]) if subjs else 'Obecný základ'
        items=[
            v2_text(f"-# CYLAB LEARNING · PRO TEBE\n## Doporučené studium\n-# Vybráno podle tvých odborných rolí ({area_txt})."),
            v2_sep(),
        ]
        if recs:
            for r in recs:
                line=f"**{safe_text(r['title'],110)}**\n-# {safe_text(r['provider'],45)} · {DIFFICULTIES[r['difficulty']]} · {PRICING[r['pricing']]}"
                det=discord.ui.Button(label='Detail',style=discord.ButtonStyle.secondary)
                async def opened(ev,res=r):
                    if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
                    res=current_resource(res['id'])
                    if res is None:return await respond(ev,'Kurz již není zveřejněn.')
                    st_now=store.progress_map(uid).get(res['id'])
                    view.stop()
                    async def go_back(bev):
                        await bev.response.edit_message(view=render_recommended(uid,role_names),allowed_mentions=none)
                    await ev.response.edit_message(view=ResourceLayout(uid,res,st_now,go_back),allowed_mentions=none)
                det.callback=opened
                items.append(v2_section(line,det))
        else:
            items.append(v2_text('Zatím bez doporučení. Otevři celý katalog nebo si v `/role` zvol oblasti zájmu.'))
        items.append(v2_sep())
        all_b=discord.ui.Button(label='Celý katalog',style=discord.ButtonStyle.primary)
        async def all_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Katalog není dostupný.')
            view.stop();await ev.response.edit_message(view=render_browse(uid),allowed_mentions=none)
        all_b.callback=all_cb
        rm_b=discord.ui.Button(label='Studijní cesty',style=discord.ButtonStyle.secondary)
        async def rm_cb(ev):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Přehled není dostupný.')
            view.stop();await ev.response.edit_message(view=render_roadmap(uid,subjs[0] if subjs and subjs[0] in ROADMAPS else 'cyber'),allowed_mentions=none)
        rm_b.callback=rm_cb
        items.append(discord.ui.ActionRow(all_b,rm_b))
        view.add_item(v2_container(*items,accent=SIGNAL_ORANGE))
        return view

    async def open_learning(i,subject=None,free_only=False):
        if not eligible(i):return await respond(i,'CYLAB Learning je dostupný členům po dokončení vstupu.')
        await i.response.send_message(view=render_browse(i.user.id,subject=subject,free_only=free_only),ephemeral=True,allowed_mentions=none)

    async def open_recommended(i):
        if not eligible(i):return await respond(i,'Doporučení jsou dostupná členům po dokončení vstupu.')
        await i.response.send_message(view=render_recommended(i.user.id,member_role_names(i.user)),ephemeral=True,allowed_mentions=none)

    @group.command(name='katalog',description='Procházet ověřené kurzy, laboratoře a certifikační cesty')
    @app_commands.choices(obor=[app_commands.Choice(name=v,value=k) for k,v in SUBJECTS.items()],obtiznost=[app_commands.Choice(name=v,value=k) for k,v in DIFFICULTIES.items()])
    async def catalog_cmd(i:discord.Interaction,obor:app_commands.Choice[str]|None=None,obtiznost:app_commands.Choice[str]|None=None,jen_zdarma:bool=False,hledat:str=''):
        if not eligible(i):return await respond(i,'CYLAB Learning není dostupný.')
        await i.response.send_message(view=render_browse(i.user.id,obor.value if obor else None,obtiznost.value if obtiznost else None,jen_zdarma,False,hledat,1),ephemeral=True,allowed_mentions=none)

    @group.command(name='cesty',description='Kurátorské studijní cesty (kurzy, výzvy a znalosti)')
    @app_commands.choices(obor=[app_commands.Choice(name=v['title'][:100],value=k) for k,v in ROADMAPS.items()])
    async def roadmaps_cmd(i:discord.Interaction,obor:app_commands.Choice[str]|None=None):
        if not eligible(i):return await respond(i,'Studijní cesty nejsou dostupné.')
        await i.response.send_message(view=render_roadmap(i.user.id,obor.value if obor else 'cyber'),ephemeral=True,allowed_mentions=none)

    @group.command(name='doporuceni',description='Osobní doporučení kurzů podle tvých rolí na serveru')
    async def recommend_cmd(i:discord.Interaction):
        await open_recommended(i)

    @group.command(name='moje',description='Tvoje uložené kurzy a vlastní studijní postup')
    async def mine_cmd(i:discord.Interaction):
        if not eligible(i):return await respond(i,'Přehled není dostupný.')
        await i.response.send_message(view=render_mine(i.user.id),ephemeral=True,allowed_mentions=none)

    bot.tree.add_command(group,guild=guild)
    return {'group':group,'open':open_learning,'recommend':open_recommended,'roadmap':render_roadmap}
