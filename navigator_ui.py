"""Member dashboard (/cylab), task-oriented Control Centre and operator diagnostics."""
import asyncio,discord,math,sqlite3,time
from pathlib import Path
from discord import app_commands
from navigator import SECTIONS,capabilities,missing_permissions
from opportunities_access import opportunities_visible,opportunities_key
from design import (
    command_links,validate_embed,footer,safe_text,
    SIGNAL_ORANGE,DARK_ORANGE,GRAPHITE,
    panel_lines,status_badge,v2_container,v2_text,v2_sep,
)

def dashboard_layout(e,select,buttons):
    """Native V2 dashboard: one navigation surface, structured content and actions."""
    view=discord.ui.LayoutView(timeout=300)
    title=e.title.removeprefix('CYLAB | ')
    items=[v2_text('-# CYLAB / OSOBNÍ PROSTOR\n## '+title+'\n'+(e.description or '')),
           discord.ui.ActionRow(select),v2_sep()]
    for field in e.fields:
        items.append(v2_text('**'+field.name+'**\n'+field.value))
    if buttons:
        items.extend([v2_sep(),discord.ui.ActionRow(*buttons)])
    view.add_item(v2_container(*items,accent=e.color.value if e.color else GRAPHITE))
    return view

def register(bot,guild,roles,channels,state,embed,respond,check_guild,observatory,actions=None,content=None):
    none=discord.AllowedMentions.none()
    actions=actions or {}
    content=content or {}
    role_by_id={rid:name for name,rid in roles.items()}

    def eligible(i):
        return check_guild(i) and not i.user.bot and not i.user.pending

    def snapshot(i):
        visible=set();writable=set();objects={}
        for k,cid in channels.items():
            c=i.guild.get_channel(cid)
            if not isinstance(c,(discord.TextChannel,discord.ForumChannel,discord.VoiceChannel)):continue
            if c.guild.id!=guild.id:continue
            p=c.permissions_for(i.user)
            if p.view_channel:
                visible.add(k);objects[k]=c
                if isinstance(c,discord.TextChannel) and p.send_messages and i.guild.me and c.permissions_for(i.guild.me).send_messages:writable.add(k)
        active=bool(state.get('voice_category') and state.get('voice_entry'))
        sections,team=capabilities({r.id for r in i.user.roles},i.user.id==i.guild.owner_id,roles,visible,writable,bot.installed,not i.user.is_timed_out(),active)
        return sections,team,visible,objects,active

    def link(objects,*keys):
        return ' · '.join(objects[k].mention for k in keys if k in objects)

    def member_roles(user):
        return [role_by_id[r.id] for r in getattr(user,'roles',()) if r.id in role_by_id]

    def render(i,key):
        sections,team,visible,objects,active=snapshot(i)
        if key not in sections:key='start'
        s=SECTIONS[key]
        e=embed('CYLAB | '+s.label,s.description,s.color,'NAVIGATOR')
        def field(name,value,links=''):
            e.add_field(name=name,value=command_links(value,getattr(bot,'command_ids',{}))+('\n'+links if links else ''),inline=False)
        if not bot.installed:field('Provozní stav','Služby se právě připravují. Zkus to prosím za chvíli.')
        if i.user.is_timed_out():field('Omezení účtu','Část interakcí je při časovém omezení nedostupná.')

        if key=='start':
            # Live personalized member dashboard: what is relevant right now + direct actions.
            learning=content.get('learning')
            if 'learn' in sections and learning is not None and learning.count_published()>0:
                recs,_=learning.recommend_for_roles(i.user.id,member_roles(i.user),limit=2)
                prog=learning.progress_summary(i.user.id)
                rec_lines=[f"• **{safe_text(r['title'],70)}** ({r['provider']})" for r in recs]
                rec_lines.append(f"Tvůj postup: {prog['saved']} uloženo · {prog['in_progress']} studuješ · {prog['completed']} hotovo")
                field('Doporučené studium pro tebe','\n'.join(rec_lines))
            challenges=content.get('challenges')
            if challenges is not None and 'challenges' in visible:
                nxt=None
                for p in challenges.path_progress(i.user.id):
                    if p.get('next'):
                        nxt=(p['title'],p['next']);break
                if nxt:
                    field('Další praktická výzva',f"**#{nxt[1]['id']} · {safe_text(nxt[1]['title'],90)}** ({nxt[0]})")
            # Live community highlights (upcoming event / opportunities / news)
            highlights=[]
            ev_store=content.get('events')
            if ev_store is not None and 'events' in visible:
                evs=ev_store.listing('public',i.user.id,1)
                if evs:highlights.append(f"Nejbližší akce: **{safe_text(evs[0]['title'],80)}** (<t:{evs[0]['starts']}:D>)")
            opp_store=content.get('opportunities')
            if opp_store is not None and opportunities_visible(i.guild,i.user,channels,objects):
                opps=opp_store.list('public',i.user.id,1)
                if opps:highlights.append(f"Příležitost: **{safe_text(opps[0]['title'],80)}**")
            obs_store=content.get('observatory')
            if obs_store is not None and 'security' in visible:
                sec=obs_store.latest('security',page=1,page_size=1)
                if sec:highlights.append(f"Security Radar: **{safe_text(sec[0]['title'],85)}**")
            if highlights:
                field('Aktuálně v CYLAB','\n'.join(highlights))
            field('První kroky a profil','**/rozcestnik** · **/napoveda** · **/zacni** · **/role** · **/profil**',link(objects,'rules','directory','general','projects'))
        elif key=='learn':
            learning=content.get('learning')
            n_learn=learning.count_published() if learning is not None else 0
            field('CYLAB Learning',f"{n_learn} ověřených kurzů, laboratoří a certifikačních cest.\n**/uceni katalog** · **/uceni cesty** · **/uceni moje**")
            if 'archive' in visible:
                field('Znalostní báze','**/znalosti hledat** — české návody a ověřené zdroje.\n**/znalosti pridat** — nabídni vlastní materiál.',link(objects,'archive'))
            if 'challenges' in visible:
                field('Praktické výzvy','**/vyzvy prehled** · **/vyzvy trasy** · **/vyzvy moje**',link(objects,'challenges'))
            if 'help' in visible:
                field('Poradna','Zeptej se komunity na konkrétní problém.',link(objects,'help'))
        elif key=='lab':
            if visible&{'projects','journal'}:
                field('Projekty a vývoj','Sdílené projekty, ukázky tvorby a technický deník.',link(objects,'projects','journal'))
            lab_fn=content.get('lab_enabled')
            lab_open=True if lab_fn is None else bool(lab_fn() if callable(lab_fn) else lab_fn)
            if 'labaccess' in visible and lab_open:
                field('Open Lab','**/vyzvy lab** — žádost o izolované výukové prostředí.\n**/ticket** — podpora a přístup do laboratoře.',link(objects,'labaccess'))
            if visible&{'cyris','cylab'}:
                field('Projektové kanály','Kanály dostupné podle tvého zapojení.',link(objects,'cyris','cylab'))
        elif key=='community':
            opp_visible=opportunities_visible(i.guild,i.user,channels,objects)
            commands=[]
            if 'events' in visible:commands.extend(('**/akce prehled**','**/akce discord**','**/akce upozorneni**'))
            if opp_visible:commands.append('**/akce prilezitosti**')
            if commands:
                keys=tuple(dict.fromkeys((['events'] if 'events' in visible else [])+([opportunities_key(channels)] if opp_visible else [])))
                field('Akce a příležitosti',' · '.join(commands),link(objects,*keys))
            field('Novinky a Security Radar','**/observatory novinky** — technologické aktuality a bezpečnostní přehledy.')
            if visible&{'suggestions','general'}:
                field('Nápady komunity','**/napady prehled** · **/napady pridat**',link(objects,'suggestions') if 'suggestions' in visible else None)
            if visible&{'show','discussion','development','general'}:
                field('Starboard','**/oceneni prehled** · **/oceneni moje** · kontextové menu *Nominovat do Starboardu*.')
            if active:
                field('Dynamic Voice','**/voice panel** · **/voice rezim** · **/voice pristup**')
        elif key=='support':
            field('Community Desk','**/ticket** — pomoc, bezpečnost, spolupráce nebo laboratoř.\n**/desk moje** — stav tvých vlastních ticketů.')
            field('Uvnitř ticketu','**/ticket-info** · **/desk historie** · **/desk uzavrit**')
            field('Moderace a odvolání','**/moderace moje** · **/moderace odvolani**')
        elif key=='team':
            if 'moderation' in team:field('Moderace a podpora','**/prehledy moderace** · **/moderace fronta** · **/guard fronta** · **/ticket-fronta** · **/desk prehled**')
            if 'knowledge' in team:field('Znalosti','**/znalosti fronta**')
            if 'challenges' in team:field('Vzdělávání a výzvy','**/vyzvy fronta** · **/vyzvy pripravit** · **/vyzvy lab**')
            if 'events' in team:field('Akce a příležitosti','**/akce fronta** · **/akce prilezitosti**')
            if 'ideas' in team:field('Nápady','**/napady fronta** · **/napady rozhodnout**')
            if 'editorial' in team:field('Redakce','**/redakce** · **/redakcni-fronta** · **/moje-clanky**')
            if 'observatory' in team:field('Observatory','**/observatory fronta** · **/observatory stav**')
            if 'control' in team and i.user.id!=i.guild.owner_id:field('Správa','**/system centrum** · **/system kontrola**')
        elif key=='control':
            field('Centrum řízení','**/system centrum** — průvodce nastavením, obsah, novinky, bezpečnost a diagnostika.')
            field('Katalogy a panely','**/system inicializovat-panely** · **/system panely-obnovit** · **/system opravneni**')
            field('Bezpečnost a audit','**/guard pravidla** · **/system audit** · **/system retence** · **/voice diagnostika**')
        return validate_embed(e),key,sections,team

    def navigation(i,e,key,sections,team):
        uid=i.user.id
        options=[discord.SelectOption(label=s.label,value=k,description=s.description[:100],default=k==key) for k,s in SECTIONS.items() if k in sections]
        select=discord.ui.Select(placeholder='Přejít do jiné části CYLAB',options=options)
        buttons=[]
        async def change(ev,target):
            if ev.user.id!=uid or not eligible(ev):return await respond(ev,'Tento rozcestník není dostupný.')
            card,current,available,t=render(ev,target)
            nxt=navigation(ev,card,current,available,t)
            await ev.response.edit_message(view=nxt,allowed_mentions=none)
            view.stop()
        async def chosen(ev):await change(ev,select.values[0])
        select.callback=chosen
        def add_action(label,action_key,required,style=discord.ButtonStyle.secondary):
            fn=actions.get(action_key)
            if not fn:return
            button=discord.ui.Button(label=label,style=style)
            async def cb(ev):
                if ev.user.id!=uid or not eligible(ev) or ev.user.is_timed_out():
                    return await respond(ev,'Tato akce není dostupná.')
                available,t,visible_now,objects_now,_=snapshot(ev)
                needed={'radar':'security'}.get(action_key)
                if required not in available or (needed and needed not in visible_now) or (action_key=='opportunities' and not opportunities_visible(ev.guild,ev.user,channels,objects_now)) or (action_key=='control' and 'control' not in t):
                    return await respond(ev,'Přístup k této službě se změnil.')
                await fn(ev)
            button.callback=cb;buttons.append(button)
        if key=='start':
            if 'learn' in sections:add_action('Studovat','learning','learn',discord.ButtonStyle.primary)
            add_action('Zeptat se CYLAB','ask','start')
            add_action('Můj profil','profile','start')
            add_action('Zájmy a odběry','roles','start')
        elif key=='learn':
            add_action('Otevřít katalog','learning','learn',discord.ButtonStyle.primary)
            add_action('Doporučení','recommend','learn')
        elif key=='community':
            _,_,visible_now,objects_now,_=snapshot(i)
            if opportunities_visible(i.guild,i.user,channels,objects_now):add_action('Příležitosti','opportunities','community',discord.ButtonStyle.primary)
            if 'security' in visible_now:add_action('Security Radar','radar','community')
        elif key=='support':
            add_action('Moje tickety','tickets','support',discord.ButtonStyle.primary)
        elif key=='control' or (key=='team' and 'control' in team):
            add_action('Control Centre','control',key,discord.ButtonStyle.primary)
        refresh=discord.ui.Button(label='Obnovit',style=discord.ButtonStyle.secondary)
        async def reload(ev):await change(ev,key)
        refresh.callback=reload;buttons.append(refresh)
        view=dashboard_layout(e,select,buttons)
        return view

    async def open_nav(i):
        if not eligible(i):return await respond(i,'Rozcestník je dostupný členům CYLAB po dokončení vstupu.')
        e,key,sections,team=render(i,'start')
        await i.response.send_message(view=navigation(i,e,key,sections,team),ephemeral=True,allowed_mentions=none)

    def admin(i):
        return eligible(i) and not i.user.is_timed_out() and (i.user.id==i.guild.owner_id or roles.get('Administrator') in {r.id for r in i.user.roles})

    group=app_commands.Group(name='system',description='Správa a provoz CYLAB')
    @group.command(name='kontrola',description='Neveřejný přehled globálních práv bota a konfigurace')
    async def diagnostics(i:discord.Interaction):
        if not admin(i):return await respond(i,'Diagnostika je dostupná správci.')
        await i.response.defer(ephemeral=True,thinking=True)
        try:
            member=await i.guild.fetch_member(i.user.id)
            me=await i.guild.fetch_member(bot.user.id)
        except discord.HTTPException:return await respond(i,'Aktuální členství nelze ověřit.')
        if member.bot or member.pending or member.is_timed_out() or (member.id!=i.guild.owner_id and roles.get('Administrator') not in {r.id for r in member.roles}):
            return await respond(i,'Oprávnění již není dostupné.')
        e=embed('CYLAB | Control Centre','Diagnostika globálních práv, nikoliv kompletní audit oprávnění kanálů a hierarchie rolí.',GRAPHITE,'SYSTEM / PREFLIGHT')
        p=me.guild_permissions
        if p.administrator:e.add_field(name='Administrator',value='Bot má Administrator. Výsledky níže nejsou důkazem provozu s minimálními oprávněními.',inline=False)
        for label,missing in missing_permissions(p).items():
            e.add_field(name=label,value='Globální bity dostupné' if not missing else 'Chybí: '+', '.join(missing),inline=False)
        e.add_field(name='Inicializace',value='Dokončena' if bot.installed else 'Nedokončena')
        e.add_field(name='Gateway',value=f'{round(bot.latency*1000)} ms' if bot.is_ready() and math.isfinite(bot.latency) else 'Neověřeno')
        e.add_field(name='Observatory',value='Povoleno konfigurací' if observatory() else 'Vypnuto konfigurací')
        e.add_field(name='Dynamic Voice',value='ID zapsána; živý stav vyžaduje kontrolu' if state.get('voice_entry') and state.get('voice_category') else 'Neaktivováno')
        e.add_field(name='Další postup',value='Před odebráním Administrator ověř skutečná ACL kanálů, hierarchii rolí a jednotlivé operace v odděleném testovacím serveru.',inline=False)
        await i.followup.send(embed=e,ephemeral=True,allowed_mentions=none)
    bot.tree.add_command(group,guild=guild)
    return open_nav


def safe_ticket_panel(message,bot_id):
    """Only known bot-authored embed/select panels; preserve unknown custom additions."""
    if message.author.id!=bot_id or message.webhook_id is not None or message.content or message.attachments:return False
    if len(message.embeds)!=1:return False
    e=message.embeds[0]
    if e.title!='Community Desk | Jak ti můžeme pomoci?':return False
    if e.footer.text not in (footer('COMMUNITY SERVICES / 01'),footer('COMMUNITY SERVICES / 01').replace('CYLAB  /  ','POLYGON  /  ',1)):return False
    if any(not getattr(row,'children',None) for row in message.components):return False
    children=[child for row in message.components for child in row.children]
    return len(children)<=1 and all(getattr(c,'custom_id',None)=='polygon:ticket:open:v1' for c in children)


CONTROL_TABS=(
    ('setup','Přehled a nastavení','Stav připravenosti, vstupní panely a rychlá kontrola práv.'),
    ('content','Obsah a identita','Startovní katalogy, vydavatelé, pravidla a vizuální identita.'),
    ('news','Observatory a Radar','Zdroje novinek, automatické publikace, limity a klidový režim.'),
    ('security','Bezpečnost a audit','Pravidla CYLAB Guard, Audit Centre a retence kopií.'),
    ('capacity','Služby a kapacita','Dynamic Voice, archiv ticketů, Open Lab a hlášení.'),
    ('workers','Diagnostika a obnova','Pracovní smyčky, neověřené operace a lokální úložiště.'),
)
TAB_ALIASES={'health':'setup','pending':'workers','integrations':'capacity'}

def _cc_container(kicker,title,subtitle,blocks,*,nav=None,rows=(),accent=GRAPHITE,notice=None):
    """Build one compact, native Components V2 container for CYLAB Control Centre."""
    head=f'-# CYLAB  /  CONTROL CENTRE  ·  {kicker}\n## {title}'
    if subtitle:head+='\n-# '+subtitle
    items=[v2_text(head)]
    if nav is not None:items.append(discord.ui.ActionRow(nav))
    if notice:items.extend([v2_sep(),v2_text('**Výsledek akce**\n'+notice[:1200])])
    if blocks:
        items.append(v2_sep())
        for idx,blk in enumerate(blocks):
            if idx:items.append(v2_sep())
            items.append(v2_text(blk[:3800]))
    if rows:
        items.append(v2_sep())
        items.extend(rows)
    return v2_container(*items,accent=accent)

def register_control_centre(bot,guild,roles,data_dir,deps,embed,respond,check_guild,resync_panels):
    """Compact native Components V2 Control Centre for owner and scoped Administrator."""
    group=bot.tree.get_command('system',guild=guild)
    if group is None:raise RuntimeError('System group unavailable')
    none=discord.AllowedMentions.none()
    admin_role=roles.get('Administrator')

    async def verify_operator(i,owner_only=False):
        if not check_guild(i) or i.user.bot or i.user.pending or i.user.is_timed_out():return None
        if owner_only and i.user.id!=i.guild.owner_id:return None
        if not i.response.is_done():await i.response.defer(ephemeral=True,thinking=True)
        try:
            fresh=await asyncio.wait_for(bot.fetch_guild(i.guild.id),timeout=10)
            m=await asyncio.wait_for(i.guild.fetch_member(i.user.id),timeout=10)
            if fresh.id!=guild.id or fresh.owner_id!=i.guild.owner_id or m.id!=i.user.id or m.bot or m.pending or m.is_timed_out():return None
            if m.id==fresh.owner_id:return 'owner'
            if owner_only:return None
            rs={r.id:r for r in await asyncio.wait_for(i.guild.fetch_roles(),timeout=10)}
            raw=getattr(m,'_roles',None)
            if raw is None or not ({guild.id}|set(raw))<=rs.keys() or admin_role not in raw:return None
            return 'admin'
        except (discord.HTTPException,asyncio.TimeoutError,ValueError,TypeError):return None

    def blocked_articles():
        art=deps.get('articles')
        if not art:return []
        try:return [dict(r) for r in art.db.execute("SELECT id,service,title,reason FROM articles WHERE status='blocked' ORDER BY id ASC LIMIT 15")]
        except sqlite3.Error:return []

    def norm_tab(tab):
        return TAB_ALIASES.get(tab,tab if any(k==tab for k,_,_ in CONTROL_TABS) else 'setup')

    def tab_payload(tab,role_level):
        tab=norm_tab(tab)
        cmds=getattr(bot,'command_ids',{})
        scope='Vlastník' if role_level=='owner' else 'Správce · jen čtení'

        if tab=='setup':
            learning=deps.get('learning');knowledge=deps.get('knowledge');opps=deps.get('opportunities')
            obs=deps.get('observatory');st=deps.get('state')
            n_learn=learning.count_published() if learning else 0
            n_know=knowledge.db.execute("SELECT COUNT(*) FROM knowledge WHERE status='published'").fetchone()[0] if knowledge else 0
            n_opp=opps.db.execute("SELECT COUNT(*) FROM opportunities WHERE status='published' AND (ongoing=1 OR deadline>?)",(int(time.time()),)).fetchone()[0] if opps else 0
            n_ch=deps['challenges'].db.execute("SELECT COUNT(*) FROM challenges WHERE status='open'").fetchone()[0]
            n_feeds=len(obs.store.enabled_feeds()) if obs else 0
            voice_on=bool(st and st.get('voice_category') and st.get('voice_entry'))
            audit_on=deps['audit'].active()
            readiness=(
                f"**Stav obsahu a služeb**\n"
                f"{'●' if n_learn>=30 else '○'} Learning: **{n_learn}** · "
                f"{'●' if n_know>=10 else '○'} Znalosti: **{n_know}** · "
                f"{'●' if n_opp>=5 else '○'} Příležitosti: **{n_opp}** · "
                f"{'●' if n_ch>0 else '○'} Výzvy: **{n_ch}**\n"
                f"{'●' if n_feeds>2 else '○'} Observatory/Radar: **{n_feeds}** zdrojů · "
                f"{'●' if audit_on else '○'} Audit: **{'aktivní' if audit_on else 'vypnuto'}** · "
                f"{'●' if voice_on else '○'} Voice: **{'aktivní' if voice_on else 'vypnuto'}**"
            )
            blocks=[readiness,'**Vstupní panely v kanálech**\n'+panel_lines(bot.panel_results)]
            if role_level=='owner':
                blocks.append('-# Postup: doplň panely níže → v **Obsah a identita** zaveď katalogy → v **Observatory a Radar** zapni zdroje.')
            return ('NASTAVENÍ','Přehled a nastavení',f'Připravenost serveru CYLAB · {scope}',blocks,SIGNAL_ORANGE)

        if tab=='content':
            learning=deps.get('learning');knowledge=deps.get('knowledge');opps=deps.get('opportunities')
            n_learn=learning.count_published() if learning else 0
            n_know=knowledge.db.execute("SELECT COUNT(*) FROM knowledge WHERE status='published'").fetchone()[0] if knowledge else 0
            n_opp=opps.db.execute("SELECT COUNT(*) FROM opportunities WHERE status='published' AND (ongoing=1 OR deadline>?)",(int(time.time()),)).fetchone()[0] if opps else 0
            n_ch=deps['challenges'].db.execute("SELECT COUNT(*) FROM challenges WHERE status='open'").fetchone()[0] if deps.get('challenges') else 0
            catalogs=(
                '**Katalogy (idempotentní zavedení bez přepisu)**\n'
                f'Learning: **{n_learn}** (sada 34) · Znalosti: **{n_know}** (sada 12)\n'
                f'Příležitosti: **{n_opp}** (sada 10) · Výzvy: **{n_ch}** otevřených (sada 20)'
            )
            blocks=[catalogs]
            if deps.get('publishers'):
                from publication_hooks import IDENTITIES
                pub=deps['publishers']
                blocks.append('**Vydavatelé**\n'+'\n'.join(f'{name} — {pub.status(key)}' for key,name in IDENTITIES.items()))
            bkp=Path(data_dir)/'brand-migration-backup.json'
            blocks.append(
                '**Vizuální identita (CYLAB)**\n'
                +('Barvy rolí a štítky fór se zálohou pro vrácení · poslední záloha existuje.' if bkp.is_file() else 'Barvy rolí a štítky fór se zálohou pro vrácení · dosud neprovedeno.')
            )
            return ('OBSAH','Obsah a identita',f'Katalogy, vydavatelé a vzhled · {scope}',blocks,SIGNAL_ORANGE)

        if tab=='news':
            from observatory import SOURCES
            obs=deps.get('observatory')
            if obs is None:
                return ('ZDROJE','Observatory a Radar',f'Konfigurace zdrojů · {scope}',['Služba Observatory není připojena.'],GRAPHITE)
            cfg=obs.store.config();fs=obs.store.feed_settings()
            en_brief=[k for k,v in SOURCES.items() if v[1]=='brief' and fs.get(k,{}).get('enabled')]
            en_sec=[k for k,v in SOURCES.items() if v[1]=='security' and fs.get(k,{}).get('enabled')]
            auto_n=sum(1 for r in fs.values() if r.get('enabled') and r.get('mode')=='auto')
            state_lbl='Pozastaveno' if cfg['paused'] else ('Aktivní' if obs.enabled else 'Ruční / připraveno')
            ping_lbl='Zapnuto' if (cfg.get('notify_brief_role') or cfg.get('notify_security_role')) else 'Vypnuto'
            summary=(
                '**Provozní nastavení**\n'
                f"Sběr: **{state_lbl}** · Zdroje: **{len(en_brief)}** Observatory / **{len(en_sec)}** Radar (auto: **{auto_n}**)\n"
                f"Klidový režim (Praha): **{cfg['quiet_start']:02d}:00–{cfg['quiet_end']:02d}:00** · Limity: **{cfg['brief_daily_limit']}/{cfg['security_daily_limit']}** denně\n"
                f"Denní přehled: **{'Zapnuto' if cfg['digest_daily'] else 'Vypnuto'}** · Ping rolí: **{ping_lbl}**"
            )
            blocks=[summary]
            src_lines=[]
            if en_brief:src_lines.append('**Observatory:** '+', '.join(f"{SOURCES[k][0]} ({'auto' if fs[k]['mode']=='auto' else 'kurát.'})" for k in en_brief))
            if en_sec:src_lines.append('**Security Radar:** '+', '.join(f"{SOURCES[k][0]} ({'auto' if fs[k]['mode']=='auto' else 'kurát.'})" for k in en_sec))
            if src_lines:blocks.append('\n'.join(src_lines))
            return ('ZDROJE','Observatory a Radar',f'Zdroje novinek a klidový režim · {scope}',blocks,GRAPHITE)

        if tab=='security':
            from guard import RULES,REACTION_LABELS
            rlines=[]
            for k,r in deps['guard_store'].rules().items():
                react=REACTION_LABELS.get(r.get('reaction','signal'),'Pouze signál')
                rlines.append(f"{'●' if r['enabled'] else '○'} **{RULES[k][0]}** — {r['threshold']}/{r['window']} s · {react}")
            pol=deps['retention'].policy()
            audit_on=deps['audit'].active()
            audit_ret=(
                '**Audit Centre a retence**\n'
                f"Audit Centre: {status_badge('ok' if audit_on else 'off','' if audit_on else 'Neaktivováno / pozastaveno')}\n"
                f"Retence kopií: **{'Aktivní' if pol['enabled'] else 'Vypnuto'}** · běžné **{pol['routine']} d** / bezpečnostní **{pol['security']} d**\n"
                '-# '+command_links('**/guard domeny** · **/guard vyjimka** · **/guard omezeni** · **/system opravneni**',cmds)
            )
            return ('BEZPEČNOST','Bezpečnost a audit',f'CYLAB Guard, Audit Centre a retence · {scope}',['**CYLAB Guard pravidla**\n'+'\n'.join(rlines),audit_ret],SIGNAL_ORANGE)

        if tab=='capacity':
            from voice import CAPACITY as V_CAP
            from challenges import LAB_ENVS
            st=deps.get('state')
            voice_on=bool(st and st.get('voice_category') and st.get('voice_entry'))
            arch_on=bool(st and st.get('cases_archive'))
            v_count=len(deps['voice'].all())
            services=(
                '**Služby serveru**\n'
                f"Dynamic Voice: {status_badge('ok' if voice_on else 'off',f'{v_count}/{V_CAP} místností' if voice_on else 'Neaktivováno')}\n"
                f"Archiv Community Desk: {status_badge('ok' if arch_on else 'off','' if arch_on else 'Neaktivováno')}\n"
                f"Audit Centre: {status_badge('ok' if deps['audit'].active() else 'off','' if deps['audit'].active() else 'Neaktivováno')}"
            )
            pending_labs=deps['challenges'].list_lab_requests(status='pending')
            lab_lines='\n'.join(f"`#{x['id']}` · **{LAB_ENVS.get(x['env_type'],x['env_type'])}** ({x['duration_hours']} h) · <@{x['requester']}>" for x in pending_labs[:5]) if pending_labs else 'Žádné čekající žádosti.'
            lab_block=f"**Čekající žádosti Open Lab ({len(pending_labs)})**\n{lab_lines}\n-# "+command_links('**/vyzvy lab** — posouzení žádostí',cmds)
            blocks=[services,lab_block]
            opps=deps.get('opportunities')
            if opps is not None:
                reps=opps.open_reports(5)
                if reps:
                    blocks.append(f"**Nahlášené příležitosti ({len(reps)})**\n"+'\n'.join(f"• **#{r['opportunity_id']}** ({safe_text(r['opp_title'],60)}): {safe_text(r['reason'],100)}" for r in reps))
            return ('SLUŽBY','Služby a kapacita',f'Hlasové místnosti, archiv a žádosti · {scope}',blocks,GRAPHITE)

        # workers / advanced diagnostics
        from worker_health_ui import LABELS as W_LABELS,STATES as W_STATES
        from recovery import DATABASES
        rep=deps['health'].report({k:w.is_running() for k,w in deps['workers'].items()})
        wlines=[]
        for key,r in rep.items():
            kind='ok' if r['state'] in ('completed','running') else 'off' if r['state']=='disabled' else 'warn' if r['state']=='pending' else 'err'
            line=f"{W_LABELS.get(key,key)}: {status_badge(kind,W_STATES.get(r['state'],r['state']))}"
            if r['consecutive_failures']:line+=f" · chyby: {r['consecutive_failures']}"
            wlines.append(line)
        blocks=['**Automatické smyčky**\n'+'\n'.join(wlines)]
        try:
            ops=deps['intelligence'].operations_detail()
            vp=deps['voice'].pending_list()
            notice_unc=deps['notices'].counts().get('uncertain',0)
            digest_unc=deps['digests'].db.execute("SELECT COUNT(*) FROM digests WHERE state='uncertain'").fetchone()[0]
            blocks.append(
                '**Neověřené operace**\n'
                f"Desk ACL / přesuny / souhlas: **{ops['desk']['acl']} / {ops['desk']['moves']} / {ops['desk']['consent']}**\n"
                f"Moderace / omezení: **{ops['moderation']['uncertain']} / {ops['operations']['containment']}** · Voice změny: **{len(vp)}**\n"
                f"Blokované články: **{ops['content']['blocked']}** · Audit: **{ops['operations']['audit_uncertain']}** · DM / Digesty: **{notice_unc} / {digest_unc}**"
            )
        except (ValueError,sqlite3.Error):pass
        root=Path(data_dir)
        sizes=[f"`{name}` {p.stat().st_size/1024:.0f} KiB" for name in DATABASES if (p:=root/name).exists()]
        if sizes:blocks.append('**Lokální úložiště**\n'+' · '.join(sizes))
        if deps.get('spark'):
            scfg=deps['spark'].effective_config()
            idx=scfg.get('index') or {}
            blocks.append(
                '**Spark Intelligence**\n'
                f"Stav: {status_badge('ok' if scfg['enabled'] else 'off',scfg['broker_state'])} · "
                f"Index: **{idx.get('embedded',0)}/{idx.get('total',0)}** · Rozpočet: **{scfg['calls_today']}/{scfg['daily_budget']}**"
            )
        return ('DIAGNOSTIKA','Diagnostika a obnova',f'Smyčky, rozpracované operace a úložiště · {scope}',blocks,GRAPHITE)

    class ConfirmOp(discord.ui.LayoutView):
        def __init__(self,uid,tab,kicker,heading,body,action_label,action_fn,accent=SIGNAL_ORANGE):
            super().__init__(timeout=90);self.uid=uid;self.tab=tab;self.action_fn=action_fn;self.used=False
            yes=discord.ui.Button(label=action_label[:80],style=discord.ButtonStyle.danger)
            no=discord.ui.Button(label='Zpět',style=discord.ButtonStyle.secondary)
            async def yes_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                lvl=await verify_operator(i,owner_only=True)
                if lvl!='owner':return await respond(i,'Vyžadováno oprávnění vlastníka serveru.')
                if self.used:return await respond(i,'Toto potvrzení již bylo použito.')
                self.used=True
                self.stop()
                try:msg=await self.action_fn(i)
                except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:
                    msg='Akce nebyla dokončena: '+(str(exc) if isinstance(exc,ValueError) else type(exc).__name__)
                await i.edit_original_response(view=ControlView(self.uid,self.tab,lvl,notice=msg),attachments=[],allowed_mentions=none)
            async def no_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                lvl=await verify_operator(i)
                if not lvl:return await respond(i,'Oprávnění již není dostupné.')
                if self.used:return await respond(i,'Toto potvrzení již bylo použito.')
                self.used=True
                self.stop()
                await i.edit_original_response(view=ControlView(self.uid,self.tab,lvl),attachments=[],allowed_mentions=none)
            yes.callback=yes_cb;no.callback=no_cb
            self.add_item(_cc_container(kicker,heading,'Vyžaduje potvrzení vlastníka serveru.',[body],rows=[discord.ui.ActionRow(yes,no)],accent=accent))

    class GuardLimitsModal(discord.ui.Modal):
        def __init__(self,uid,rule_key,cur):
            from guard import RULES
            super().__init__(title=f'Limity: {RULES[rule_key][0]}'[:45])
            self.uid=uid;self.rule_key=rule_key;self.cur=cur
            _,_,_,lo,hi,wlo,whi=RULES[rule_key]
            self.threshold=discord.ui.TextInput(label=f'Práh ({lo}–{hi})',default=str(cur['threshold']),max_length=5)
            self.window=discord.ui.TextInput(label=f'Časové okno v sekundách ({wlo}–{whi})',default=str(cur['window']),max_length=5)
            self.add_item(self.threshold);self.add_item(self.window)
        async def on_submit(self,i):
            if i.user.id!=self.uid:return await respond(i,'Tento formulář není dostupný.')
            lvl=await verify_operator(i,owner_only=True)
            if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
            try:
                n=int(str(self.threshold).strip());w=int(str(self.window).strip())
                deps['guard_store'].configure(self.rule_key,bool(self.cur['enabled']),n,w,i.user.id)
            except (ValueError,sqlite3.Error) as exc:return await respond(i,str(exc))
            await i.edit_original_response(view=GuardRuleView(self.uid,self.rule_key,'Limity pravidla byly aktualizovány.'),allowed_mentions=none)

    class GuardRuleView(discord.ui.LayoutView):
        def __init__(self,uid,rule_key,notice=None):
            from guard import RULES,REACTION_LABELS
            super().__init__(timeout=180);self.uid=uid;self.rule_key=rule_key
            cur=deps['guard_store'].rules()[rule_key]
            label,_,_,lo,hi,wlo,whi=RULES[rule_key]
            detail=(
                f"Stav: {status_badge('ok' if cur['enabled'] else 'off')}\n"
                f"Práh / okno: **{cur['threshold']}** za **{cur['window']} s** (rozsah {lo}–{hi} / {wlo}–{whi} s)\n"
                f"Reakce: **{REACTION_LABELS.get(cur.get('reaction','signal'),'Pouze signál')}**"
            )
            btns=[]
            tog=discord.ui.Button(label='Vypnout pravidlo' if cur['enabled'] else 'Zapnout pravidlo',style=discord.ButtonStyle.danger if cur['enabled'] else discord.ButtonStyle.success)
            async def tog_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                lvl=await verify_operator(i,owner_only=True)
                if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                latest=deps['guard_store'].rules()[self.rule_key]
                try:deps['guard_store'].configure(self.rule_key,not bool(latest['enabled']),latest['threshold'],latest['window'],i.user.id)
                except ValueError as exc:return await respond(i,str(exc))
                self.stop()
                await i.edit_original_response(view=GuardRuleView(self.uid,self.rule_key,'Stav pravidla byl přepnut.'),allowed_mentions=none)
            tog.callback=tog_cb;btns.append(tog)
            if lo!=hi or wlo!=whi:
                lim=discord.ui.Button(label='Upravit limity',style=discord.ButtonStyle.primary)
                async def lim_cb(i):
                    if i.user.id!=self.uid or i.user.id!=i.guild.owner_id:return await respond(i,'Pouze vlastník serveru.')
                    await i.response.send_modal(GuardLimitsModal(self.uid,self.rule_key,deps['guard_store'].rules()[self.rule_key]))
                lim.callback=lim_cb;btns.append(lim)
            if rule_key in ('flood','mentions','spam'):
                next_mode='signal' if cur.get('reaction')=='warning' else 'warning'
                rb=discord.ui.Button(label='Pouze signál' if next_mode=='signal' else 'Evidované varování',style=discord.ButtonStyle.secondary)
                async def rb_cb(i):
                    if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                    lvl=await verify_operator(i,owner_only=True)
                    if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                    try:deps['guard_store'].reaction(self.rule_key,next_mode,i.user.id)
                    except ValueError as exc:return await respond(i,str(exc))
                    self.stop()
                    await i.edit_original_response(view=GuardRuleView(self.uid,self.rule_key,'Reakce pravidla byla změněna.'),allowed_mentions=none)
                rb.callback=rb_cb;btns.append(rb)
            back=discord.ui.Button(label='Zpět',style=discord.ButtonStyle.secondary)
            async def back_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                lvl=await verify_operator(i)
                if not lvl:return await respond(i,'Oprávnění již není dostupné.')
                self.stop()
                await i.edit_original_response(view=ControlView(self.uid,'security',lvl),allowed_mentions=none)
            back.callback=back_cb;btns.append(back)
            self.add_item(_cc_container('GUARD',f'CYLAB Guard · {label}','Přímá konfigurace ochranného pravidla.',[detail],rows=[discord.ui.ActionRow(*btns)],accent=SIGNAL_ORANGE,notice=notice))

    class NewsLimitsModal(discord.ui.Modal,title='Observatory a Radar — limity'):
        def __init__(self,uid,cfg):
            super().__init__();self.uid=uid
            self.quiet=discord.ui.TextInput(label='Klidový režim Praha (od-do, např. 22-7)',default=f"{cfg['quiet_start']}-{cfg['quiet_end']}",max_length=10)
            self.limits=discord.ui.TextInput(label='Denní limity novinky/radar (např. 6/6)',default=f"{cfg['brief_daily_limit']}/{cfg['security_daily_limit']}",max_length=10)
            self.daily=discord.ui.TextInput(label='Denní technologický přehled? (ano/ne)',default='ano' if cfg['digest_daily'] else 'ne',max_length=3)
            self.add_item(self.quiet);self.add_item(self.limits);self.add_item(self.daily)
        async def on_submit(self,i):
            if i.user.id!=self.uid:return await respond(i,'Formulář není dostupný.')
            lvl=await verify_operator(i,owner_only=True)
            if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
            try:
                qs,qe=map(int,str(self.quiet).strip().split('-',1))
                bl,sl=map(int,str(self.limits).strip().split('/',1))
                d_raw=str(self.daily).strip().lower()
                if d_raw not in ('ano','ne'):raise ValueError('Zadej ano nebo ne.')
                deps['observatory'].store.update_config(quiet_start=qs,quiet_end=qe,brief_daily_limit=bl,security_daily_limit=sl,digest_daily=(d_raw=='ano'))
            except ValueError as exc:return await respond(i,str(exc))
            await i.edit_original_response(view=ControlView(self.uid,'news',lvl,notice='Nastavení limitů a klidového režimu bylo uloženo.'),allowed_mentions=none)

    class FeedConfigView(discord.ui.LayoutView):
        def __init__(self,uid,feed_key,notice=None):
            from observatory import SOURCES
            super().__init__(timeout=180);self.uid=uid;self.feed_key=feed_key
            cur=deps['observatory'].store.feed_settings()[feed_key]
            name,service,url=SOURCES[feed_key]
            detail=(
                f"Stav: **{'Zapnuto' if cur['enabled'] else 'Vypnuto'}**\n"
                f"Režim: **{'Automatické ověřené odkazy' if cur['mode']=='auto' else 'Kurátorská fronta (schválení redakcí)'}**\n"
                f"Cíl: **{'Security Radar' if service=='security' else 'CYLAB Observatory (Brief)'}**"
            )
            tog=discord.ui.Button(label='Vypnout zdroj' if cur['enabled'] else 'Zapnout zdroj',style=discord.ButtonStyle.danger if cur['enabled'] else discord.ButtonStyle.success)
            async def tog_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                lvl=await verify_operator(i,owner_only=True)
                if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                deps['observatory'].store.set_feed(self.feed_key,enabled=not bool(cur['enabled']))
                self.stop()
                await i.edit_original_response(view=FeedConfigView(self.uid,self.feed_key,'Stav zdroje byl aktualizován.'),allowed_mentions=none)
            tog.callback=tog_cb
            next_mode='curated' if cur['mode']=='auto' else 'auto'
            mb=discord.ui.Button(label='Režim: Kurátorský' if next_mode=='curated' else 'Režim: Automatické publikování',style=discord.ButtonStyle.primary)
            async def mode_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                lvl=await verify_operator(i,owner_only=True)
                if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                deps['observatory'].store.set_feed(self.feed_key,mode=next_mode)
                self.stop()
                await i.edit_original_response(view=FeedConfigView(self.uid,self.feed_key,'Režim publikace byl změněn.'),allowed_mentions=none)
            mb.callback=mode_cb
            back=discord.ui.Button(label='Zpět',style=discord.ButtonStyle.secondary)
            async def back_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                lvl=await verify_operator(i)
                if not lvl:return await respond(i,'Oprávnění již není dostupné.')
                self.stop()
                await i.edit_original_response(view=ControlView(self.uid,'news',lvl),allowed_mentions=none)
            back.callback=back_cb
            self.add_item(_cc_container('ZDROJ',name,url,[detail],rows=[discord.ui.ActionRow(tog,mb,back)],accent=GRAPHITE,notice=notice))

    class RetentionModal(discord.ui.Modal,title='Retence auditních kopií'):
        def __init__(self,uid,pol):
            super().__init__();self.uid=uid
            self.routine=discord.ui.TextInput(label='Běžné streamy (7–365 dnů)',default=str(pol['routine']),max_length=3)
            self.security=discord.ui.TextInput(label='Bezpečnostní streamy (7–365 dnů)',default=str(pol['security']),max_length=3)
            self.enable=discord.ui.TextInput(label='Zapnout automatické čištění? (ano/ne)',default='ano' if pol['enabled'] else 'ne',max_length=3)
            self.add_item(self.routine);self.add_item(self.security);self.add_item(self.enable)
        async def on_submit(self,i):
            if i.user.id!=self.uid:return await respond(i,'Tento formulář není dostupný.')
            lvl=await verify_operator(i,owner_only=True)
            if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
            try:
                r=int(str(self.routine).strip());s=int(str(self.security).strip())
                en_raw=str(self.enable).strip().lower()
                if en_raw not in ('ano','ne'):raise ValueError('Zadej ano nebo ne.')
                en=en_raw=='ano'
                prev=deps['retention'].preview(r,s)
            except ValueError as exc:return await respond(i,str(exc))
            body=(
                f"**Navržená politika:** {'Zapnuto' if en else 'Vypnuto'} · běžné **{r} d** · bezpečnostní **{s} d**\n"
                f"**Dopad:** k smazání z Discordu **{prev['remote']}** · lokální expirované **{prev['local']}** · chráněné (hold) **{prev['held']}** · neověřené **{prev['uncertain']}**"
            )
            async def apply_ret(_):
                deps['retention'].configure(en,r,s)
                return f"Retence uložena ({'aktivní' if en else 'vypnuto'}, {r}/{s} d)."
            await i.edit_original_response(view=ConfirmOp(self.uid,'security','RETENCE','Náhled retence auditních kopií',body,'Potvrdit uložení retence',apply_ret,accent=SIGNAL_ORANGE),allowed_mentions=none)

    class DiscardBlockedModal(discord.ui.Modal,title='Uzavřít blokovaný článek'):
        def __init__(self,uid,aid):
            super().__init__();self.uid=uid;self.aid=aid
            self.reason=discord.ui.TextInput(label='Potvrzení kontroly cílového kanálu',style=discord.TextStyle.paragraph,min_length=5,max_length=400,placeholder='Potvrzuji, že článek nebyl v cílovém kanálu zveřejněn.')
            self.add_item(self.reason)
        async def on_submit(self,i):
            if i.user.id!=self.uid:return await respond(i,'Tento formulář není dostupný.')
            lvl=await verify_operator(i,owner_only=True)
            if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
            try:deps['articles'].discard_blocked(self.aid,i.user.id,str(self.reason))
            except (ValueError,KeyError,sqlite3.Error) as exc:return await respond(i,str(exc))
            await i.edit_original_response(view=ControlView(self.uid,'workers',lvl,notice=f'Blokovaný článek #{self.aid} byl uzavřen jako neodeslaný.'),allowed_mentions=none)

    class AuditResolveView(discord.ui.LayoutView):
        def __init__(self,uid,row_id):
            super().__init__(timeout=90);self.uid=uid;self.row_id=row_id
            btns=[]
            for label,outcome,style in (('Označit doručeno','sent',discord.ButtonStyle.success),('Označit vypršelo','expired',discord.ButtonStyle.danger)):
                b=discord.ui.Button(label=label,style=style)
                async def cb(i,out=outcome):
                    if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                    lvl=await verify_operator(i,owner_only=True)
                    if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                    try:deps['audit_store'].resolve_uncertain(self.row_id,i.user.id,out)
                    except ValueError as exc:return await respond(i,str(exc))
                    self.stop()
                    lbl_out='doručeno' if out=='sent' else 'vypršelo'
                    await i.edit_original_response(view=ControlView(self.uid,'workers',lvl,notice=f'Auditní záznam #{self.row_id} uzavřen ({lbl_out}).'),allowed_mentions=none)
                b.callback=cb;btns.append(b)
            back=discord.ui.Button(label='Zpět',style=discord.ButtonStyle.secondary)
            async def back_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                lvl=await verify_operator(i)
                if not lvl:return await respond(i,'Oprávnění již není dostupné.')
                self.stop()
                await i.edit_original_response(view=ControlView(self.uid,'workers',lvl),allowed_mentions=none)
            back.callback=back_cb;btns.append(back)
            self.add_item(_cc_container('AUDIT',f'Audit #{row_id}','Ruční uzavření neověřeného záznamu.',['Zkontroluj příslušný auditní kanál v Discordu a zvol skutečný stav doručení.'],rows=[discord.ui.ActionRow(*btns)],accent=SIGNAL_ORANGE))

    class ControlView(discord.ui.LayoutView):
        def __init__(self,uid,tab,role_level,notice=None):
            tab=norm_tab(tab)
            super().__init__(timeout=300);self.uid=uid;self.tab=tab;self.role_level=role_level
            sel=discord.ui.Select(placeholder='Přepnout sekci Control Centre',options=[discord.SelectOption(label=lbl,value=k,description=desc[:100],default=k==tab) for k,lbl,desc in CONTROL_TABS])
            async def pick_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                lvl=await verify_operator(i)
                if not lvl:return await respond(i,'Oprávnění již není dostupné.')
                self.stop()
                await i.edit_original_response(view=ControlView(self.uid,sel.values[0],lvl),allowed_mentions=none)
            sel.callback=pick_cb

            ref=discord.ui.Button(label='Obnovit',style=discord.ButtonStyle.secondary)
            async def ref_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                lvl=await verify_operator(i)
                if not lvl:return await respond(i,'Oprávnění již není dostupné.')
                self.stop()
                await i.edit_original_response(view=ControlView(self.uid,self.tab,lvl),allowed_mentions=none)
            ref.callback=ref_cb

            row1=[ref]
            extra_rows=[]

            if tab=='setup':
                if role_level=='owner':
                    if deps.get('initialize_panels'):
                        ip=discord.ui.Button(label='Inicializovat panely',style=discord.ButtonStyle.success)
                        async def init_cb(i):
                            if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                            lvl=await verify_operator(i,owner_only=True)
                            if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                            self.stop()
                            async def apply(ev):
                                await deps['initialize_panels'](ev.guild)
                                return 'Inicializace dokončena. Stav jednotlivých panelů je uveden níže.'
                            await i.edit_original_response(view=ConfirmOp(self.uid,'setup','PANELY','Inicializace komunitních panelů','Doplní chybějící ovládání a aktualizuje nezměněné panely předchozí verze. Vlastní zprávy, role a kanály zachová.','Potvrdit inicializaci',apply,accent=GRAPHITE),allowed_mentions=none)
                        ip.callback=init_cb;row1.append(ip)
                    rp=discord.ui.Button(label='Obnovit panely',style=discord.ButtonStyle.primary)
                    async def rp_cb(i):
                        if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        self.stop()
                        async def do_resync(ev):
                            await resync_panels(ev.guild)
                            return 'Panely znovu ověřeny. Výsledky jsou uvedeny níže.'
                        await i.edit_original_response(view=ConfirmOp(self.uid,'setup','PANELY','Obnova panelů','Znovu ověří spravované vstupní panely bez restartu. Vlastní úpravy zůstanou zachovány.','Potvrdit obnovu panelů',do_resync,accent=GRAPHITE),allowed_mentions=none)
                    rp.callback=rp_cb;row1.append(rp)
                qp=discord.ui.Button(label='Kontrola práv',style=discord.ButtonStyle.secondary)
                async def qp_cb(i):
                    if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                    lvl=await verify_operator(i)
                    if not lvl:return await respond(i,'Oprávnění již není dostupné.')
                    try:me=await asyncio.wait_for(i.guild.fetch_member(bot.user.id),timeout=10)
                    except (discord.HTTPException,asyncio.TimeoutError):return await respond(i,'Členství bota nelze ověřit.')
                    p=me.guild_permissions
                    lines=['Administrator: **Ano** (před odebráním spusť `/system opravneni`)' if p.administrator else 'Administrator: **Ne** (minimální režim)']
                    for lbl,miss in missing_permissions(p).items():
                        lines.append(f"{'●' if not miss else '▲'} **{lbl}**: "+('OK' if not miss else 'chybí '+', '.join(miss)))
                    self.stop()
                    await i.edit_original_response(view=ControlView(self.uid,'setup',lvl,notice='\n'.join(lines)),allowed_mentions=none)
                qp.callback=qp_cb;row1.append(qp)

            elif tab=='content' and role_level=='owner':
                if deps.get('learning'):
                    lb=discord.ui.Button(label='Kurzy (34)',style=discord.ButtonStyle.primary)
                    async def lb_cb(i):
                        if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        from learning_catalog import install as inst_l,ITEMS as L_ITEMS
                        self.stop()
                        async def do_l(ev):
                            n=inst_l(deps['learning'],bot.user.id,ev.user.id)
                            return f'Zavedeno {n} nových vzdělávacích zdrojů.' if n else 'Všechny startovní zdroje již v katalogu existují.'
                        await i.edit_original_response(view=ConfirmOp(self.uid,'content','OBSAH','Zavedení CYLAB Learning',f'Idempotentně zavede {len(L_ITEMS)} ověřených kurzů (Cisco NetAcad, TryHackMe, HTB, PortSwigger, Microsoft, AWS, Linux Foundation, CS50, NÚKIB aj.). Existující položky nepřepíše.','Potvrdit zavedení kurzů',do_l),allowed_mentions=none)
                    lb.callback=lb_cb;row1.append(lb)
                if deps.get('knowledge'):
                    kb=discord.ui.Button(label='Znalosti (12)',style=discord.ButtonStyle.primary)
                    async def kb_cb(i):
                        if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        from knowledge_catalog import install as inst_k,ARTICLES as K_ITEMS
                        self.stop()
                        async def do_k(ev):
                            n=inst_k(deps['knowledge'],bot.user.id,ev.user.id)
                            return f'Zavedeno {n} nových článků do Znalostní báze.' if n else 'Všechny startovní články již existují.'
                        await i.edit_original_response(view=ConfirmOp(self.uid,'content','OBSAH','Zavedení Znalostní báze',f'Idempotentně zavede {len(K_ITEMS)} původních českých článků (kyberbezpečnost, domácí lab, certifikace, sítě, Linux, Git, MFA, CVD, forenzika, CTF, kariéra, open source). Existující záznamy zachová.','Potvrdit zavedení článků',do_k),allowed_mentions=none)
                    kb.callback=kb_cb;row1.append(kb)
                if deps.get('opportunities'):
                    ob=discord.ui.Button(label='Příležitosti (10)',style=discord.ButtonStyle.primary)
                    async def ob_cb(i):
                        if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        from opportunities_catalog import install as inst_o,ITEMS as O_ITEMS
                        self.stop()
                        async def do_o(ev):
                            n=inst_o(deps['opportunities'],bot.user.id,ev.user.id)
                            return f'Zavedeno {n} nových příležitostí.' if n else 'Všechny startovní příležitosti již existují.'
                        await i.edit_original_response(view=ConfirmOp(self.uid,'content','OBSAH','Zavedení Příležitostí',f'Idempotentně zavede {len(O_ITEMS)} ověřených soutěží, studentských programů a open-source příležitostí. Existující záznamy zachová.','Potvrdit zavedení příležitostí',do_o),allowed_mentions=none)
                    ob.callback=ob_cb;row1.append(ob)
                if deps.get('challenges'):
                    cb=discord.ui.Button(label='Výzvy (20)',style=discord.ButtonStyle.primary)
                    async def cb_open(i):
                        if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        from challenge_catalog import install,preview,PACK,CASE_PACK
                        import io
                        self.stop()
                        async def do_ch(ev):
                            count=install(deps['challenges'],bot.user.id,ev.user.id,PACK)
                            count+=install(deps['challenges'],bot.user.id,ev.user.id,CASE_PACK)
                            return f'Zavedeno {count} výzev. Pro samostatné příspěvky ve fóru použij /vyzvy forum pro každý balíček.'
                        await i.edit_original_response(view=ConfirmOp(self.uid,'content','OBSAH','Praktické výzvy','Základní výzvy a případové studie ve čtyřech trasách. Zkontroluj přiložené zadání a kritéria. Existující výsledky se nemění.','Potvrdit zavedení výzev',do_ch),attachments=[discord.File(io.BytesIO((preview(PACK)+'\n\n'+preview(CASE_PACK)).encode('utf-8')),filename='polygon-vyzvy.txt')],allowed_mentions=none)
                    cb.callback=cb_open;row1.append(cb)

                row2=[]
                if deps.get('publishers'):
                    wb=discord.ui.Button(label='Vlastní vydavatelé',style=discord.ButtonStyle.secondary)
                    async def wb_open(i):
                        if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        self.stop()
                        from publication_hooks import IDENTITIES
                        p=deps['publishers']
                        body='Samostatné webhooky pro redakční služby. Potvrzením vytvoříš chybějící vydavatele, přejmenuješ ověřené staré identity na CYLAB a aktualizuješ dostupné ikony. Cizí webhooky se nepřebírají.\n\n'+'\n'.join(f'{name} · {p.status(key)}' for key,name in IDENTITIES.items())
                        async def do_hooks(ev):
                            rows_out=[]
                            for key,name in IDENTITIES.items():
                                if await verify_operator(ev,owner_only=True)!='owner':break
                                try:
                                    res=await p.provision(ev.guild,key)
                                    if res=='Ověřeno' and await verify_operator(ev,owner_only=True)=='owner':
                                        res+=' · '+await p.refresh_avatar(ev.guild,key)
                                except (ValueError,discord.HTTPException,asyncio.TimeoutError,OSError) as exc:res='Neověřeno ('+type(exc).__name__+')'
                                rows_out.append(name+' — '+res)
                            return '\n'.join(rows_out)
                        await i.edit_original_response(view=ConfirmOp(self.uid,'content','VYDAVATELÉ','Publikační identity',body,'Potvrdit aktualizaci vydavatelů',do_hooks),allowed_mentions=none)
                    wb.callback=wb_open;row2.append(wb)
                if deps.get('rules_preview') and deps.get('rules_publish'):
                    rb=discord.ui.Button(label='Pravidla komunity',style=discord.ButtonStyle.secondary)
                    async def rb_open(i):
                        if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        self.stop()
                        re_emb=deps['rules_preview']()
                        body=(re_emb.description or '')[:3200]+'\n\n**Schválení vlastníkem**\nZkontroluj celé znění. Zveřejní nový spravovaný panel v kanálu pravidel; staré zprávy nesmaže.'
                        async def do_rules(ev):
                            result=await deps['rules_publish'](ev.guild)
                            return panel_lines({'rules':result},keys=('rules',))
                        await i.edit_original_response(view=ConfirmOp(self.uid,'content','PRAVIDLA',re_emb.title or 'Pravidla komunity',body,'Schválit a zveřejnit pravidla',do_rules),allowed_mentions=none)
                    rb.callback=rb_open;row2.append(rb)
                if deps.get('channels'):
                    bm=discord.ui.Button(label='Vizuální identita',style=discord.ButtonStyle.secondary)
                    async def bm_cb(i):
                        if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        from brand_migration import preview as bm_preview,apply as bm_apply
                        plan=await bm_preview(i.guild,bot.user.id,roles,deps['channels'])
                        lines=[]
                        if plan['roles']:lines.append('Role k úpravě barvy: '+', '.join(x['name'] for x in plan['roles']))
                        if plan['forum_tags']:lines.append('Doplnění štítků fór: '+', '.join(f"{x['name']} (+{len(x['add'])})" for x in plan['forum_tags']))
                        if plan['skipped_roles']:lines.append('Přeskočeno: '+', '.join(plan['skipped_roles']))
                        if not lines:lines.append('Barvy rolí i štítky fór již odpovídají vizuální identitě.')
                        self.stop()
                        body='\n'.join(lines)+'\n\nID rolí, oprávnění ani kanály se nemění. Před úpravou se uloží záloha pro vrácení.'
                        if plan['roles'] or plan['forum_tags']:
                            async def do_bm(ev):
                                res=await bm_apply(ev.guild,bot.user.id,roles,deps['channels'],Path(data_dir)/'brand-migration-backup.json')
                                return f"Upraveno rolí: {res['applied_roles']} · fór: {res['applied_tags']}. Záloha uložena."
                            await i.edit_original_response(view=ConfirmOp(self.uid,'content','IDENTITA','Vizuální migrace (CYLAB)',body,'Použít vizuální identitu',do_bm),allowed_mentions=none)
                        else:
                            await i.edit_original_response(view=ControlView(self.uid,'content',lvl,notice='\n'.join(lines)),allowed_mentions=none)
                    bm.callback=bm_cb;row2.append(bm)
                    nb=discord.ui.Button(label='Přejmenovat na CYLAB',style=discord.ButtonStyle.secondary)
                    async def nb_cb(i):
                        if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        from brand_migration import preview_names,apply_names
                        plan=await preview_names(i.guild,bot.user.id,roles,deps['channels'],deps['state'])
                        if not plan:return await respond(i,'Žádné známé staré názvy nevyžadují změnu.')
                        self.stop()
                        body='\n'.join(f"{x['before'] or '(bez přezdívky)'} → {x['after']}" for x in plan)+'\n\nZachová ID, role, přiřazení a oprávnění. Vlastní názvy nemění.'
                        async def do_names(ev):
                            rows_out=await apply_names(ev.guild,bot.user.id,roles,deps['channels'],deps['state'],plan,Path(data_dir))
                            return '\n'.join(rows_out)
                        await i.edit_original_response(view=ConfirmOp(self.uid,'content','IDENTITA','Přejmenování na CYLAB',body,'Potvrdit přejmenování',do_names),allowed_mentions=none)
                    nb.callback=nb_cb;row2.append(nb)
                    bkp=Path(data_dir)/'brand-migration-backup.json'
                    if bkp.is_file():
                        rbb=discord.ui.Button(label='Vrátit barvy',style=discord.ButtonStyle.danger)
                        async def rbb_cb(i):
                            if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                            lvl=await verify_operator(i,owner_only=True)
                            if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                            from brand_migration import rollback as bm_rollback
                            self.stop()
                            async def do_rb(ev):
                                res=await bm_rollback(ev.guild,bkp)
                                return f"Obnoveno barev rolí: {res['restored_roles']}."
                            await i.edit_original_response(view=ConfirmOp(self.uid,'content','IDENTITA','Vrácení vizuální migrace','Obnoví původní barvy rolí z poslední zálohy.','Potvrdit vrácení barev',do_rb),allowed_mentions=none)
                        rbb.callback=rbb_cb;row2.append(rbb)
                if row2:extra_rows.append(discord.ui.ActionRow(*row2))

            elif tab=='news' and role_level=='owner' and deps.get('observatory'):
                obs=deps['observatory'];cfg=obs.store.config();fs=obs.store.feed_settings()
                from observatory import SOURCES
                pb=discord.ui.Button(label='Obnovit sběr' if cfg['paused'] else 'Pozastavit sběr',style=discord.ButtonStyle.success if cfg['paused'] else discord.ButtonStyle.danger)
                async def pb_cb(i):
                    if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                    lvl=await verify_operator(i,owner_only=True)
                    if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                    obs.store.update_config(paused=not bool(cfg['paused']))
                    self.stop()
                    await i.edit_original_response(view=ControlView(self.uid,'news',lvl,notice='Stav sběru aktualizován.'),allowed_mentions=none)
                pb.callback=pb_cb;row1.append(pb)

                pre=discord.ui.Button(label='Doporučené zdroje',style=discord.ButtonStyle.primary)
                async def pre_cb(i):
                    if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                    lvl=await verify_operator(i,owner_only=True)
                    if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                    self.stop()
                    async def do_pre(_):
                        n=obs.store.apply_recommended_preset(auto_publish=True)
                        obs.enabled=True
                        w=deps['workers'].get('observatory')
                        if w and not w.is_running():w.start()
                        return f'Aktivováno {n} doporučených zdrojů a denní přehled.'
                    await i.edit_original_response(view=ConfirmOp(self.uid,'news','ZDROJE','Aktivace doporučených zdrojů','Zapne 15 ověřených zdrojů (Root.cz, Lupa.cz, CZ.NIC, GitHub, Cloudflare, Kubernetes, Fedora, CISA KEV, CSIRT.CZ, CISA Advisories, Cisco PSIRT, MSRC, Debian, Ubuntu) v limitech a klidovém režimu (Praha).','Aktivovat doporučené zdroje',do_pre),allowed_mentions=none)
                pre.callback=pre_cb;row1.append(pre)

                now_b=discord.ui.Button(label='Načíst nyní',style=discord.ButtonStyle.secondary)
                async def now_cb(i):
                    if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                    lvl=await verify_operator(i,owner_only=True)
                    if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                    res=await obs.collect(force=True)
                    self.stop()
                    await i.edit_original_response(view=ControlView(self.uid,'news',lvl,notice=f"Načteno zdrojů: {res['fetched']} · nových položek: {res['imported']} · publikováno: {res['published']}."),allowed_mentions=none)
                now_b.callback=now_cb;row1.append(now_b)

                lim_b=discord.ui.Button(label='Limity a klidový režim',style=discord.ButtonStyle.secondary)
                async def lim_cb(i):
                    if i.user.id!=self.uid or i.user.id!=i.guild.owner_id:return await respond(i,'Pouze vlastník serveru.')
                    await i.response.send_modal(NewsLimitsModal(self.uid,obs.store.config()))
                lim_b.callback=lim_cb;row1.append(lim_b)

                fsel=discord.ui.Select(placeholder='Nastavit konkrétní zdroj Observatory / Radaru…',options=[
                    discord.SelectOption(
                        label=f"{'●' if fs.get(k,{}).get('enabled') else '○'} {name}"[:100],
                        value=k,
                        description=f"{'Security Radar' if svc=='security' else 'Observatory'} · {'auto' if fs.get(k,{}).get('mode')=='auto' else 'kurátorsky'}"[:100],
                    ) for k,(name,svc,_) in list(SOURCES.items())[:25]
                ])
                async def fsel_cb(i):
                    if i.user.id!=self.uid:return await respond(i,'Panel není dostupný.')
                    lvl=await verify_operator(i,owner_only=True)
                    if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                    self.stop()
                    await i.edit_original_response(view=FeedConfigView(self.uid,fsel.values[0]),allowed_mentions=none)
                fsel.callback=fsel_cb;extra_rows.append(discord.ui.ActionRow(fsel))

            elif tab=='security' and role_level=='owner':
                active_audit=deps['audit'].active()
                ab=discord.ui.Button(label='Pozastavit Audit Centre' if active_audit else 'Aktivovat Audit Centre',style=discord.ButtonStyle.danger if active_audit else discord.ButtonStyle.success)
                async def ab_cb(i):
                    if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                    lvl=await verify_operator(i,owner_only=True)
                    if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                    self.stop()
                    if deps['audit'].active():
                        async def do_pause(_):
                            deps['audit_store'].pause()
                            return 'Audit Centre bylo pozastaveno.'
                        await i.edit_original_response(view=ConfirmOp(self.uid,'security','AUDIT','Pozastavení Audit Centre','Pozastaví doručování auditních streamů a vyprší čekající frontu. Existující kanály zůstanou zachovány.','Potvrdit pozastavení auditu',do_pause),allowed_mentions=none)
                    else:
                        async def do_act(ev):
                            await deps['audit'].provision(ev.guild)
                            return 'Audit Centre je aktivní a ověřené.'
                        await i.edit_original_response(view=ConfirmOp(self.uid,'security','AUDIT','Aktivace Audit Centre','Vytvoří nebo ověří soukromou auditní kategorii, kanály a botem vlastněné webhooky a spustí doručování nových událostí.','Potvrdit aktivaci auditu',do_act,accent=GRAPHITE),allowed_mentions=none)
                ab.callback=ab_cb;row1.append(ab)
                retb=discord.ui.Button(label='Nastavit retenci',style=discord.ButtonStyle.secondary)
                async def retb_cb(i):
                    if i.user.id!=self.uid or i.user.id!=i.guild.owner_id:return await respond(i,'Pouze vlastník serveru.')
                    await i.response.send_modal(RetentionModal(self.uid,deps['retention'].policy()))
                retb.callback=retb_cb;row1.append(retb)
                from guard import RULES,REACTION_LABELS
                rsel=discord.ui.Select(placeholder='Upravit pravidlo CYLAB Guard…',options=[
                    discord.SelectOption(
                        label=f"{'●' if r['enabled'] else '○'} {RULES[k][0]}"[:100],
                        value=k,
                        description=f"{r['threshold']}/{r['window']} s · {REACTION_LABELS.get(r.get('reaction','signal'),'Signál')}"[:100],
                    ) for k,r in deps['guard_store'].rules().items()
                ])
                async def rsel_cb(i):
                    if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                    lvl=await verify_operator(i,owner_only=True)
                    if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                    self.stop()
                    await i.edit_original_response(view=GuardRuleView(self.uid,rsel.values[0]),allowed_mentions=none)
                rsel.callback=rsel_cb;extra_rows.append(discord.ui.ActionRow(rsel))

            elif tab=='capacity' and role_level=='owner':
                st=deps.get('state');vs=deps.get('voice_service')
                if vs and st and not (st.get('voice_category') and st.get('voice_entry')):
                    vb=discord.ui.Button(label='Aktivovat Dynamic Voice',style=discord.ButtonStyle.success)
                    async def vb_cb(i):
                        if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        self.stop()
                        async def do_voice(ev):
                            cat,entry=await vs.install(ev.guild)
                            return f'Dynamic Voice aktivován ({cat.name} / {entry.mention}).'
                        await i.edit_original_response(view=ConfirmOp(self.uid,'capacity','VOICE','Aktivace Dynamic Voice','Vytvoří vyhrazenou kategorii Dynamic Voice a vstupní hlasový kanál.','Potvrdit aktivaci Dynamic Voice',do_voice,accent=GRAPHITE),allowed_mentions=none)
                    vb.callback=vb_cb;row1.append(vb)

            elif tab=='workers' and role_level=='owner':
                rep=deps['health'].report({k:w.is_running() for k,w in deps['workers'].items()})
                stopped=[k for k,r in rep.items() if r['state']!='disabled' and not deps['workers'][k].is_running()]
                if stopped:
                    rst=discord.ui.Button(label=f'Spustit zastavené smyčky ({len(stopped)})',style=discord.ButtonStyle.primary)
                    async def rst_cb(i):
                        if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        started=[]
                        for k in stopped:
                            w=deps['workers'][k]
                            if not w.is_running():
                                w.start();started.append(k)
                        self.stop()
                        await i.edit_original_response(view=ControlView(self.uid,'workers',lvl,notice='Spuštěny smyčky: '+', '.join(started) if started else 'Všechny povolené smyčky již běží.'),allowed_mentions=none)
                    rst.callback=rst_cb;row1.append(rst)
                if deps.get('open_spark_admin'):
                    spb=discord.ui.Button(label='Spark Intelligence',style=discord.ButtonStyle.secondary)
                    async def spb_cb(i):
                        if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        await deps['open_spark_admin'](i)
                    spb.callback=spb_cb;row1.append(spb)
                unc=deps['audit_store'].uncertain_rows(15)
                if unc:
                    usel=discord.ui.Select(placeholder='Uzavřít neověřený auditní záznam…',options=[
                        discord.SelectOption(label=f"Audit #{x['id']} · {x['stream']}"[:100],value=str(x['id']),description=f"{x['event']} (objekt {x['object_id'] or '—'})"[:100]) for x in unc
                    ])
                    async def usel_cb(i):
                        if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        self.stop()
                        await i.edit_original_response(view=AuditResolveView(self.uid,int(usel.values[0])),allowed_mentions=none)
                    usel.callback=usel_cb;extra_rows.append(discord.ui.ActionRow(usel))
                blk=blocked_articles()
                if blk:
                    bsel=discord.ui.Select(placeholder='Uzavřít blokovaný článek jako neodeslaný…',options=[
                        discord.SelectOption(label=f"Článek #{x['id']} · {x['title'][:60]}"[:100],value=str(x['id']),description=(x['reason'] or x['service'])[:100]) for x in blk
                    ])
                    async def bsel_cb(i):
                        if i.user.id!=self.uid or i.user.id!=i.guild.owner_id:return await respond(i,'Pouze vlastník serveru.')
                        await i.response.send_modal(DiscardBlockedModal(self.uid,int(bsel.values[0])))
                    bsel.callback=bsel_cb;extra_rows.append(discord.ui.ActionRow(bsel))

            kicker,title,subtitle,blocks,accent=tab_payload(tab,role_level)
            action_rows=[discord.ui.ActionRow(*row1),*extra_rows]
            self.add_item(_cc_container(kicker,title,subtitle,blocks,nav=sel,rows=action_rows,accent=accent,notice=notice))

    async def open_centre(i,tab='setup'):
        lvl=await verify_operator(i)
        if not lvl:return await respond(i,'Control Centre je dostupné vlastníkovi serveru a roli Administrator.')
        t=norm_tab(tab)
        await i.followup.send(view=ControlView(i.user.id,t,lvl),ephemeral=True,allowed_mentions=none)

    @group.command(name='centrum',description='Jednotné Control Centre pro vlastníka a správce CYLAB')
    @app_commands.choices(sekce=[app_commands.Choice(name=lbl,value=k) for k,lbl,_ in CONTROL_TABS])
    async def control_centre(i:discord.Interaction,sekce:app_commands.Choice[str]|None=None):
        await open_centre(i,sekce.value if sekce else 'setup')

    @group.command(name='panely-obnovit',description='Vlastník: znovu ověřit a připojit spravované vstupní panely bez restartu')
    async def repair_panels(i:discord.Interaction,potvrdit:bool=False):
        if not check_guild(i) or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():return await respond(i,'Pouze vlastník serveru.')
        if not potvrdit:return await respond(i,'Znovu ověří spravované vstupní panely. Vlastní úpravy a neznámé zprávy zachová. Potvrď potvrdit:true.')
        lvl=await verify_operator(i,owner_only=True)
        if lvl!='owner':return await respond(i,'Oprávnění vlastníka nelze ověřit.')
        results=await resync_panels(i.guild)
        v=discord.ui.LayoutView(timeout=180)
        v.add_item(_cc_container('PANELY','Obnova panelů','Výsledek opětovné kontroly spravovaných panelů.',[panel_lines(results)],accent=GRAPHITE))
        await i.followup.send(view=v,ephemeral=True,allowed_mentions=none)

    @group.command(name='inicializovat-panely',description='Vlastník: doplnit chybějící ovládací panely do stávajících kanálů')
    async def initialize_panels(i:discord.Interaction,potvrdit:bool=False):
        if not check_guild(i) or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():return await respond(i,'Pouze vlastník serveru.')
        if not potvrdit:return await respond(i,'Vytvoří chybějící ovládání bez odstranění původních zpráv. Použij potvrdit:true.')
        lvl=await verify_operator(i,owner_only=True)
        if lvl!='owner':return await respond(i,'Oprávnění vlastníka nelze ověřit.')
        if not deps.get('initialize_panels'):return await respond(i,'Inicializace není dostupná.')
        await deps['initialize_panels'](i.guild)
        await i.followup.send(view=ControlView(i.user.id,'setup',lvl,notice='Inicializace dokončena. Výsledky jsou uvedeny níže.'),ephemeral=True,allowed_mentions=none)

    @group.command(name='panel-pripojit',description='Vlastník: ověřit identitu panelu po přerušené inicializaci')
    @app_commands.choices(panel=[app_commands.Choice(name=k,value=k) for k in ('desk','welcome','ideas','events','challenges','knowledge','opportunities','labaccess','rules','directory')])
    async def attach_panel(i:discord.Interaction,panel:app_commands.Choice[str],identifikator:str):
        lvl=await verify_operator(i,owner_only=True)
        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
        if not deps.get('entry_panels'):return await respond(i,'Inicializace není dostupná.')
        if panel.value=='desk':return await respond(i,'Community Desk používá hlavní evidenci ticket panelu. Použij Obnovit panely v Control Centre nebo ověř uložené ID v diagnostice.')
        try:
            from core import snowflake
            async with bot.lock:
                bot.panel_results[panel.value]=await deps['entry_panels'].attach(i.guild,panel.value,snowflake(identifikator))
        except (ValueError,discord.HTTPException,asyncio.TimeoutError) as exc:return await respond(i,'Panel nelze ověřit: '+type(exc).__name__)
        await respond(i,'Identita panelu byla ověřena a připojena.')

    @group.command(name='vydavatel-pripojit',description='Vlastník: ověřit webhook po přerušené inicializaci')
    @app_commands.choices(sluzba=[app_commands.Choice(name=k,value=k) for k in ('news','brief','security','journal','events','labaccess')])
    async def attach_publisher(i:discord.Interaction,sluzba:app_commands.Choice[str],identifikator:str):
        if await verify_operator(i,owner_only=True)!='owner':return await respond(i,'Pouze vlastník serveru.')
        if not deps.get('publishers'):return await respond(i,'Vydavatelé nejsou dostupní.')
        try:await deps['publishers'].attach(i.guild,sluzba.value,identifikator)
        except (ValueError,discord.HTTPException,asyncio.TimeoutError):return await respond(i,'Webhook nelze bezpečně ověřit.')
        await respond(i,'Identita vydavatele ověřena.')
    return open_centre
