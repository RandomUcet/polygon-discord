"""CYLAB Observatory (tech news) & Security Radar UI + scheduled publisher."""
import asyncio,logging
import discord
from discord import app_commands
from observatory import (
    SOURCES,RADAR_CATEGORIES,SEVERITY_LABELS,TECH_LABELS,
    bounded_fetch,parse_feed_rich,
)
from design import (
    GRAPHITE,DARK_ORANGE,SIGNAL_ORANGE,
    safe_text,validate_embed,v2_container,v2_text,v2_sep,v2_section,
)
from publication_hooks import PublicationHooks
from spark_ui import (
    build_editorial_draft_suggestion,
    format_editorial_enrichment_preview,
    format_enriched_observatory_embed,
)

LOG=logging.getLogger('polygon.observatory')

def format_auto_embed(r):
    label,service,_=SOURCES[r['feed']]
    title=safe_text(r['title'],200)
    summary=safe_text(r.get('summary') or '',600)
    meta=[f"**{label}**",f"<t:{r['published']}:D>"]
    if service=='security':
        cat=RADAR_CATEGORIES.get(r.get('category'),'Bezpečnostní informace')
        sev=SEVERITY_LABELS.get(r.get('severity','unknown'),'Neuvedeno zdrojem')
        meta.append(cat)
        if r.get('severity') not in (None,'unknown'):meta.append(sev)
    lines=[' · '.join(meta)]
    if service=='security':
        techs=[TECH_LABELS[t] for t in (r.get('technologies') or '').split(',') if t in TECH_LABELS]
        if techs:lines.append('-# Oblasti: '+', '.join(techs))
    if summary:lines.extend(('',summary))
    lines.extend(('',f'[Otevřít původní zdroj]({r["url"]})'))
    e=discord.Embed(title=title,url=r['url'],description='\n'.join(lines),color=DARK_ORANGE if service=='security' else GRAPHITE)
    return validate_embed(e)

def link_view(url,label='Číst u zdroje'):
    v=discord.ui.View(timeout=None)
    v.add_item(discord.ui.Button(label=label,style=discord.ButtonStyle.link,url=url))
    return v

class ObservatoryService:
    def __init__(self,bot,guild,store,embed,respond,check_guild,target,enabled,channels=None,publishers=None,spark=None):
        self.bot,self.guild,self.store=bot,guild,store
        self.embed,self.respond,self.check_guild,self.target=embed,respond,check_guild,target
        self.enabled=enabled;self.channels=channels or {};self.lock=asyncio.Lock();self.publishers=publishers
        self.spark=spark
        self.none=discord.AllowedMentions.none()
        self.store.recover_sending()

    async def collect(self,force=False):
        cfg=self.store.config()
        if (not self.enabled and not force) or (cfg['paused'] and not force) or self.lock.locked():return {'fetched':0,'imported':0,'published':0}
        async with self.lock:
            feeds=self.store.enabled_feeds()
            imported=0;fetched=0;published=0
            for key in feeds:
                try:
                    data=await asyncio.to_thread(bounded_fetch,key)
                    rows=await asyncio.to_thread(parse_feed_rich,key,data)
                    n=self.store.ingest(key,rows)
                    fetched+=1;imported+=n
                    LOG.info('Observatory %s: %s new candidates',key,n)
                except Exception as exc:
                    self.store.failure(key)
                    LOG.warning('Observatory %s unavailable: %s',key,type(exc).__name__)
            g=self.bot.get_guild(self.guild.id) if hasattr(self.bot,'get_guild') else None
            if g is not None and not getattr(g,'unavailable',False):
                published=await self._publish_auto(g)
                await self._publish_daily_digest(g)
            return {'fetched':fetched,'imported':imported,'published':published}

    async def _publish_auto(self,g):
        cfg=self.store.config()
        sent=0
        for service in ('brief','security'):
            cid=int(cfg[service+'_channel']) if cfg.get(service+'_channel') else self.channels.get(service)
            if not cid:continue
            ch=g.get_channel(cid)
            if not isinstance(ch,discord.TextChannel) or ch.guild.id!=g.id:continue
            me=getattr(g,'me',None)
            if me is not None and not ch.permissions_for(me).send_messages:continue
            role_id=cfg.get('notify_'+service+'_role')
            content=f'<@&{role_id}>' if role_id else None
            allowed=discord.AllowedMentions(roles=[discord.Object(id=int(role_id))]) if role_id else self.none
            try:hook=await self.publishers.resolve(g,service,ch) if self.publishers else None
            except (ValueError,discord.HTTPException,asyncio.TimeoutError):
                LOG.warning('Publication identity unavailable: %s',service);continue
            for r in self.store.due_auto_publish(service):
                if not self.store.claim_auto(r['id']):continue
                try:
                    cached_enr=self.spark.get_cached_enrichment(r) if self.spark is not None else None
                    out_embed=format_enriched_observatory_embed(r,cached_enr) if cached_enr is not None else format_auto_embed(r)
                    m=await asyncio.wait_for(PublicationHooks.send(ch,hook,content=content,embed=out_embed,allowed_mentions=allowed),timeout=20)
                    self.store.finish_auto(r['id'],m.id)
                    sent+=1
                except Exception as exc:
                    LOG.warning('Auto-publish %s uncertain: %s',r['id'],type(exc).__name__)
                    self.store.finish_auto(r['id'],uncertain=True)
        return sent

    async def _publish_daily_digest(self,g):
        due=self.store.daily_digest_due()
        if not due:return
        today,items=due
        cfg=self.store.config()
        cid=int(cfg['brief_channel']) if cfg.get('brief_channel') else self.channels.get('brief')
        if not cid:return
        ch=g.get_channel(cid)
        if not isinstance(ch,discord.TextChannel) or ch.guild.id!=g.id:return
        me=getattr(g,'me',None)
        if me is not None and not ch.permissions_for(me).send_messages:return
        try:hook=await self.publishers.resolve(g,'brief',ch) if self.publishers else None
        except (ValueError,discord.HTTPException,asyncio.TimeoutError):
            LOG.warning('Daily digest publication identity unavailable');return
        lines=[]
        for idx,r in enumerate(items,1):
            line=f"`{idx:02}`  **[{safe_text(r['title'],120)}]({r['url']})**\n{SOURCES[r['feed']][0]} · <t:{r['published']}:d>"
            if len('\n\n'.join(lines+[line]))>3800:break
            lines.append(line)
        if not lines:return
        e=validate_embed(discord.Embed(title='Denní přehled · '+today,description='\n\n'.join(lines),color=GRAPHITE))
        # Reserve the date before the network call; do not duplicate an uncertain digest.
        self.store.update_config(last_daily_digest=today)
        try:await asyncio.wait_for(PublicationHooks.send(ch,hook,embed=e,allowed_mentions=self.none),timeout=20)
        except Exception as exc:LOG.warning('Daily digest delivery uncertain: %s',type(exc).__name__)

    def register(self):
        svc=self
        group=app_commands.Group(name='observatory',description='CYLAB Observatory: technologické novinky a správa zdrojů')
        def eligible(i):
            return svc.check_guild(i) and not i.user.bot and not i.user.pending and not i.user.is_timed_out()
        async def ack(i):
            if not i.response.is_done():await i.response.defer(ephemeral=True,thinking=True)
        async def allowed(i,service):
            return eligible(i) and await svc.target(i,service) is not None
        async def services(i):
            return [k for k in ('brief','security') if await allowed(i,k)]
        def safe(s):
            return safe_text(s,400)
        def item_card(r):
            e=svc.embed(f"Podnět #{r['id']}",safe(r['title']),GRAPHITE,'EDITORIAL / OBSERVATORY')
            e.add_field(name='Zdroj',value=SOURCES[r['feed']][0])
            e.add_field(name='Datum zdroje',value=f"<t:{r['published']}:D>")
            if r.get('summary'):e.add_field(name='Výtah ze zdroje',value=safe_text(r['summary'],600),inline=False)
            e.add_field(name='Otevřít originál',value=r['url'],inline=False)
            cached=svc.spark.get_cached_enrichment(r) if svc.spark is not None else None
            if cached is not None:
                _,svc_kind,_=SOURCES[r['feed']]
                e.add_field(
                    name='AI přehled (podklad k ověření)',
                    value=safe_text(format_editorial_enrichment_preview(cached,is_security=(svc_kind=='security')),1020),
                    inline=False,
                )
            e.add_field(name='Redakční kontrola',value='Ověř původní informace a relevanci pro CYLAB. Napiš vlastní české shrnutí; podnět není schválený článek.',inline=False)
            return validate_embed(e)

        class Draft(discord.ui.Modal,title='Vytvořit redakční koncept'):
            heading=discord.ui.TextInput(label='Vlastní český nadpis',max_length=200)
            body=discord.ui.TextInput(label='Vlastní shrnutí a význam pro komunitu',style=discord.TextStyle.paragraph,max_length=3500)
            def __init__(self,uid,cid,suggested_body=''):
                super().__init__(timeout=300);self.uid=uid;self.cid=cid
                if suggested_body:self.body.default=suggested_body[:3500]
            async def on_submit(self,i):
                if i.user.id!=self.uid or not eligible(i):return await svc.respond(i,'Formulář není dostupný.')
                await ack(i)
                try:
                    r=svc.store.get(self.cid)
                    if not await allowed(i,SOURCES[r['feed']][1]):raise ValueError('Oprávnění už není dostupné.')
                    aid=svc.store.convert(self.cid,i.user.id,self.heading.value,self.body.value)
                except ValueError as exc:return await svc.respond(i,str(exc))
                await svc.respond(i,f'Koncept #{aid} byl předán do /redakcni-fronta. Jiný redaktor musí článek schválit.')

        class Actions(discord.ui.View):
            def __init__(self,uid,cid):
                super().__init__(timeout=180);self.uid=uid;self.cid=cid
            @discord.ui.button(label='Připravit český koncept',style=discord.ButtonStyle.primary)
            async def draft(self,i,button):
                if i.user.id!=self.uid or not eligible(i):return await svc.respond(i,'Tento panel není dostupný.')
                suggested=''
                if svc.spark is not None:
                    try:
                        row=svc.store.get(self.cid)
                        suggested=build_editorial_draft_suggestion(row,svc.spark.get_cached_enrichment(row))
                    except ValueError:suggested=''
                await i.response.send_modal(Draft(self.uid,self.cid,suggested))

        @group.command(name='fronta',description='Nové veřejné zdroje k redakčnímu posouzení')
        async def queue(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):
            await ack(i)
            keys=await services(i)
            if not keys:return await svc.respond(i,'Redakční fronta není dostupná.')
            rows=svc.store.queue(keys,strana)
            e=svc.embed('CYLAB Observatory','Podněty z posledních 14 dnů. Vyber položku pro otevření zdroje a přípravu konceptu.',GRAPHITE,'EDITORIAL / OBSERVATORY')
            for r in rows:
                e.add_field(name=f"#{r['id']} · "+safe(r['title'])[:200],value=SOURCES[r['feed']][0]+f" · <t:{r['published']}:D>",inline=False)
            if not rows:e.add_field(name='Žádné nové podněty',value='Fronta je prázdná. Stav zdrojů najdeš přes /observatory stav.')
            v=discord.ui.View(timeout=300)
            if rows:
                uid=i.user.id
                pick=discord.ui.Select(placeholder='Otevřít podnět',options=[discord.SelectOption(label=f"#{r['id']} · {r['title']}"[:100],description=SOURCES[r['feed']][0],value=str(r['id'])) for r in rows])
                async def opened(j):
                    if j.user.id!=uid or not eligible(j):return await svc.respond(j,'Podnět není dostupný.')
                    await ack(j)
                    try:r=svc.store.get(int(pick.values[0]))
                    except ValueError:return await svc.respond(j,'Podnět není dostupný.')
                    if not await allowed(j,SOURCES[r['feed']][1]):return await svc.respond(j,'Podnět není dostupný.')
                    await j.followup.send(embed=item_card(r),view=Actions(j.user.id,r['id']) if r['status']=='pending' else None,ephemeral=True,allowed_mentions=svc.none)
                pick.callback=opened;v.add_item(pick)
            kw=dict(embed=validate_embed(e),ephemeral=True,allowed_mentions=svc.none)
            if v.children:kw['view']=v
            await i.followup.send(**kw)

        @group.command(name='detail',description='Otevřít podnět a připravit nezávisle schvalovaný článek')
        async def detail(i:discord.Interaction,cislo:int):
            await ack(i)
            if not eligible(i):return await svc.respond(i,'Podnět není dostupný.')
            try:r=svc.store.get(cislo)
            except ValueError:return await svc.respond(i,'Podnět není dostupný.')
            if not await allowed(i,SOURCES[r['feed']][1]):return await svc.respond(i,'Podnět není dostupný.')
            await i.followup.send(embed=item_card(r),view=Actions(i.user.id,cislo) if r['status']=='pending' else None,ephemeral=True,allowed_mentions=svc.none)

        @group.command(name='odlozit',description='Odložit nerelevantní podnět s důvodem')
        async def dismiss(i:discord.Interaction,cislo:int,duvod:str):
            await ack(i)
            if not eligible(i):return await svc.respond(i,'Podnět není dostupný.')
            try:
                r=svc.store.get(cislo)
                if not await allowed(i,SOURCES[r['feed']][1]):raise ValueError('Podnět není dostupný.')
                svc.store.dismiss(cislo,i.user.id,duvod)
            except ValueError as exc:return await svc.respond(i,str(exc))
            await svc.respond(i,'Podnět byl odložen.')

        @group.command(name='tyden',description='Redakční výběr podnětů z posledního dokončeného týdne')
        @app_commands.choices(zdroj=[app_commands.Choice(name=v[0],value=k) for k,v in list(SOURCES.items())[:25]])
        async def week(i:discord.Interaction,zdroj:app_commands.Choice[str],strana:app_commands.Range[int,1,10]=1):
            await ack(i)
            feed=zdroj.value
            if feed not in SOURCES or not await allowed(i,SOURCES[feed][1]):return await svc.respond(i,'Přehled není dostupný.')
            start,end=svc.store.digest_period()
            e=svc.embed('Observatory | Týdenní výběr',f'<t:{start}:D> – <t:{end-1}:D> · UTC\nVyber 1–5 čísel pro `/observatory digest`.',GRAPHITE,'EDITORIAL / DIGEST')
            for r in svc.store.digest_items(feed)[(strana-1)*10:strana*10]:
                e.add_field(name=f"#{r['id']} · "+safe(r['title'])[:200],value=f"<t:{r['published']}:D> · {r['url']}",inline=False)
            if not e.fields:e.add_field(name='Žádné položky',value='Zkontroluj stav zdroje a období.')
            await i.followup.send(embed=validate_embed(e),ephemeral=True,allowed_mentions=svc.none)

        @group.command(name='digest',description='Předat týdenní výběr s vlastní analýzou k nezávislému schválení')
        @app_commands.choices(zdroj=[app_commands.Choice(name=v[0],value=k) for k,v in list(SOURCES.items())[:25]])
        async def digest(i:discord.Interaction,zdroj:app_commands.Choice[str],cisla:str,kontext:str):
            await ack(i)
            feed=zdroj.value
            if not svc.enabled or feed not in SOURCES or not await allowed(i,SOURCES[feed][1]):return await svc.respond(i,'Přehled není dostupný; ověř aktivaci zdroje a oprávnění.')
            try:
                parts=cisla.replace(',',' ').split()
                if len(cisla)>100 or not 1<=len(parts)<=5 or any(not p.isascii() or not p.isdecimal() or len(p)>12 for p in parts):raise ValueError('Zadej 1–5 čísel podnětů.')
                aid=svc.store.digest_create(feed,i.user.id,[int(p) for p in parts],kontext)
            except ValueError as exc:return await svc.respond(i,str(exc))
            await svc.respond(i,f'Týdenní přehled #{aid} je v /redakcni-fronta. Jiný redaktor jej posoudí před zveřejněním.')

        @group.command(name='stav',description='Stav veřejných zdrojů Observatory a Security Radaru')
        async def health(i:discord.Interaction):
            await ack(i)
            keys=await services(i)
            if not keys:return await svc.respond(i,'Přehled není dostupný.')
            cfg=svc.store.config();fs=svc.store.feed_settings();hl=svc.store.health()
            e=svc.embed('Observatory & Security Radar | Stav',
                f"Sběr: {'pozastaveno' if cfg['paused'] else ('aktivní' if svc.enabled else 'čeká na aktivaci')} · Klidový režim: {cfg['quiet_start']:02d}:00–{cfg['quiet_end']:02d}:00 (Praha) · Denní limity: {cfg['brief_daily_limit']}/{cfg['security_daily_limit']}",
                GRAPHITE,'OPERATIONS / OBSERVATORY')
            lines=[]
            for k,(name,service,_) in SOURCES.items():
                if service not in keys:continue
                st=fs.get(k,{});r=hl.get(k)
                mark='●' if st.get('enabled') else '○'
                md='auto' if st.get('mode')=='auto' else 'kurátorsky'
                stat='nenačteno' if not r else ('chyba' if r['error'] else f"+{r['imported']} (<t:{r['checked']}:R>)")
                lines.append(f"{mark} **{name}** ({md}) — {stat}")
            for start in range(0,len(lines),10):
                e.add_field(name='Zdroje' if start==0 else 'Další zdroje',value='\n'.join(lines[start:start+10]),inline=False)
            await i.followup.send(embed=validate_embed(e),ephemeral=True,allowed_mentions=svc.none)

        # --- Member-facing Observatory & Security Radar reader (Components V2) ---
        def render_item_detail(uid,r,service,category,only_mine):
            label,svc_kind,_=SOURCES[r['feed']]
            view=discord.ui.LayoutView(timeout=300)
            kicker='CYLAB SECURITY RADAR' if svc_kind=='security' else 'CYLAB OBSERVATORY'
            meta=[f"**{label}**",f"<t:{r['published']}:F>"]
            if svc_kind=='security':
                meta.append(RADAR_CATEGORIES.get(r.get('category'),'Bezpečnostní informace'))
                if r.get('severity') not in (None,'unknown'):
                    meta.append(SEVERITY_LABELS.get(r['severity'],''))
            body_parts=[f"-# {kicker}\n## {safe_text(r['title'],180)}\n{' · '.join(p for p in meta if p)}"]
            if svc_kind=='security':
                techs=[TECH_LABELS[t] for t in (r.get('technologies') or '').split(',') if t in TECH_LABELS]
                if techs:body_parts.append(f"-# Dotčené oblasti: {', '.join(techs)}")
            if r.get('summary'):
                body_parts.append(safe_text(r['summary'],1400))
            cached=svc.spark.get_cached_enrichment(r) if svc.spark is not None else None
            ai_block=format_editorial_enrichment_preview(cached,is_security=(svc_kind=='security')) if cached is not None else ''
            open_btn=discord.ui.Button(label='Otevřít zdroj',style=discord.ButtonStyle.link,url=r['url'])
            bk=discord.ui.Button(label='Zpět na přehled',style=discord.ButtonStyle.secondary)
            async def bk_cb(bev):
                if bev.user.id!=uid:return await svc.respond(bev,'Přehled není dostupný.')
                view.stop()
                await bev.response.edit_message(view=render_reader(uid,service,category,only_mine),allowed_mentions=svc.none)
            bk.callback=bk_cb
            view.add_item(v2_container(
                v2_section('\n\n'.join(body_parts[:2]),open_btn),
                *([v2_sep(),v2_text(body_parts[2])] if len(body_parts)>2 else ()),
                *([v2_sep(),v2_text(ai_block)] if ai_block else ()),
                v2_sep(),
                discord.ui.ActionRow(bk),
                accent=DARK_ORANGE if svc_kind=='security' else GRAPHITE,
            ))
            return view

        def render_reader(uid,service='security',category=None,only_mine=False):
            techs=svc.store.radar_techs(uid) if (service=='security' and only_mine) else None
            rows=svc.store.latest(service,category=category,techs=techs,page=1,page_size=5)
            if service=='security':
                kicker='CYLAB SECURITY RADAR'
                heading='Bezpečnostní upozornění'
                sub='CSIRT.CZ, CISA, Cisco, MSRC, Debian a Ubuntu'
                if only_mine:sub+=' · Filtr: '+(', '.join(TECH_LABELS[t] for t in (techs or ())) or 'nevybrány oblasti')
                accent=DARK_ORANGE
            else:
                kicker='CYLAB OBSERVATORY'
                heading='Technologické novinky'
                sub='Root.cz, Lupa.cz, CZ.NIC, GitHub, Cloudflare a Kubernetes'
                accent=GRAPHITE

            view=discord.ui.LayoutView(timeout=300)
            items=[
                v2_text(f"-# {kicker}\n## {heading}\n-# {sub}"),
                v2_sep(),
            ]
            if rows:
                for r in rows:
                    pub=SOURCES[r['feed']][0]
                    tag=f" · {RADAR_CATEGORIES.get(r['category'],'')}" if service=='security' else ''
                    line=f"**{safe_text(r['title'],120)}**\n-# {pub}{tag} · <t:{r['published']}:D>"
                    link_b=discord.ui.Button(label='Zdroj',style=discord.ButtonStyle.link,url=r['url'])
                    items.append(v2_section(line,link_b))
            else:
                items.append(v2_text('Zatím bez načtených položek.\n-# Zdroje se stahují každých 30 minut po aktivaci v `/system centrum` → Observatory a Security Radar.'))

            items.append(v2_sep())
            if rows:
                sel=discord.ui.Select(placeholder='Zobrazit výtah a detail položky…',options=[
                    discord.SelectOption(label=safe_text(r['title'],95),description=SOURCES[r['feed']][0],value=str(r['id'])) for r in rows
                ])
                async def det_cb(ev):
                    if ev.user.id!=uid or not svc.check_guild(ev):return await svc.respond(ev,'Přehled není dostupný.')
                    r=svc.store.get(int(sel.values[0]))
                    view.stop()
                    await ev.response.edit_message(view=render_item_detail(uid,r,service,category,only_mine),allowed_mentions=svc.none)
                sel.callback=det_cb
                items.append(discord.ui.ActionRow(sel))

            ctrl_btns=[]
            sw=discord.ui.Button(label='Technologické novinky' if service=='security' else 'Security Radar',style=discord.ButtonStyle.primary)
            async def sw_cb(ev):
                if ev.user.id!=uid:return await svc.respond(ev,'Přehled není dostupný.')
                view.stop()
                await ev.response.edit_message(view=render_reader(uid,'brief' if service=='security' else 'security',None,False),allowed_mentions=svc.none)
            sw.callback=sw_cb;ctrl_btns.append(sw)

            if service=='security':
                fm=discord.ui.Button(label='Všechna upozornění' if only_mine else 'Moje technologie',style=discord.ButtonStyle.secondary)
                async def fm_cb(ev):
                    if ev.user.id!=uid:return await svc.respond(ev,'Přehled není dostupný.')
                    view.stop()
                    await ev.response.edit_message(view=render_reader(uid,'security',category,not only_mine),allowed_mentions=svc.none)
                fm.callback=fm_cb;ctrl_btns.append(fm)
            items.append(discord.ui.ActionRow(*ctrl_btns))

            if service=='security':
                cur_t=set(svc.store.radar_techs(uid))
                tsel=discord.ui.Select(placeholder='Sledované technologie v Radaru…',min_values=0,max_values=len(TECH_LABELS),options=[
                    discord.SelectOption(label=lbl,value=k,default=k in cur_t) for k,lbl in TECH_LABELS.items()
                ])
                async def ts_cb(ev):
                    if ev.user.id!=uid:return await svc.respond(ev,'Nastavení není dostupné.')
                    chosen=set(tsel.values)
                    for k in TECH_LABELS:svc.store.set_radar_tech(ev.user.id,k,k in chosen)
                    view.stop()
                    await ev.response.edit_message(view=render_reader(uid,'security',category,bool(chosen)),allowed_mentions=svc.none)
                tsel.callback=ts_cb
                items.append(discord.ui.ActionRow(tsel))

            view.add_item(v2_container(*items,accent=accent))
            return view

        async def open_reader(i,service='security'):
            if not svc.check_guild(i) or i.user.bot or i.user.pending:return await svc.respond(i,'Přehled není dostupný.')
            await i.response.send_message(view=render_reader(i.user.id,service),ephemeral=True,allowed_mentions=svc.none)

        @group.command(name='novinky',description='Nejnovější ověřené technologické novinky a Security Radar')
        @app_commands.choices(sekce=[app_commands.Choice(name='Technologické novinky',value='brief'),app_commands.Choice(name='Security Radar',value='security')])
        async def news_reader(i:discord.Interaction,sekce:app_commands.Choice[str]|None=None):
            await open_reader(i,sekce.value if sekce else 'brief')

        self.open_reader=open_reader
        svc.bot.tree.add_command(group,guild=svc.guild)
        return group
