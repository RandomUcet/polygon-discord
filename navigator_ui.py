"""Compact private navigator, Control Centre hub and read-only operator permission diagnostics."""
import asyncio,discord,math,sqlite3
from pathlib import Path
from discord import app_commands
from navigator import SECTIONS,capabilities,missing_permissions
from design import command_links,validate_embed,footer,GOLD,TEAL,BLUE,RED,panel_lines,status_badge

def register(bot,guild,roles,channels,state,embed,respond,check_guild,observatory,actions=None):
    none=discord.AllowedMentions.none()
    actions=actions or {}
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
    def render(i,key):
        sections,team,visible,objects,active=snapshot(i)
        if key not in sections:key='start'
        s=SECTIONS[key]
        e=embed('Polygon | '+s.label,s.description,s.color,'NAVIGATOR')
        def field(name,value,links=''):
            e.add_field(name=name,value=command_links(value,getattr(bot,'command_ids',{}))+('\n'+links if links else ''),inline=False)
        if not bot.installed:field('Provozní stav','Bot zatím nedokončil inicializaci. Některé služby nebudou dostupné.')
        if i.user.is_timed_out():field('Omezení účtu','Některé interakce jsou při timeoutu nedostupné.')
        if key=='start':
            field('Začni tady','**/zacni** — průvodce prvními kroky.',link(objects,'rules','directory'))
            field('Tvůj profil','**/role** — dobrovolné zájmy a oznámení.\n**/profil** — přehled tvých rolí.')
            field('Můj pokrok','**/prehledy moje** — osobní souhrn.\n**/prehledy odznaky** — soukromá ocenění.')
            if 'general' in visible:field('Potkej ostatní','Představ se, sdílej projekty nebo se zapoj do diskuse.',link(objects,'general','intro','show'))
        elif key=='learn':
            if 'help' in visible:field('Poradna','Zeptej se komunity, pokud potřebuješ poradit.',link(objects,'help'))
            if 'archive' in visible:field('Znalostní katalog','**/znalosti hledat** — schválené materiály.\n**/znalosti pridat** — vlastní zdroj.\n**/znalosti upravit** — oprava vráceného návrhu.',link(objects,'archive'))
            if 'challenges' in visible:field('Challenge Engine','**/vyzvy prehled** · **/vyzvy trasy** — výzvy a studijní trasy.\n**/vyzvy moje** — soukromý pokrok.',link(objects,'challenges'))
        elif key=='lab':
            if visible&{'projects','development','journal'}:field('Tvoříme společně','Projekty, vývoj a poznatky z laboratoře.',link(objects,'projects','development','journal'))
            if 'labaccess' in visible:field('Open Lab','**/vyzvy lab** — strukturovaná žádost o laboratorní prostředí.\n**/ticket** — zvol Laboratoř a přístup.',link(objects,'labaccess'))
            if visible&{'cyris','cylab'}:field('Interní projekty','Viditelné projektové kanály podle tvého přístupu.',link(objects,'cyris','cylab'))
            field('Standalone provoz','Všechny služby Polygonu běží samostatně v Discordu bez externích závislostí.')
        elif key=='community':
            if visible&{'show','discussion','development','general'}:field('Starboard','**/oceneni prehled** — oceněné příspěvky.\n**/oceneni nominovat** nebo pravým klikem → Aplikace → *Nominovat do Starboardu*.\n**/oceneni moje** — souhlas autora.')
            if 'suggestions' in visible:field('Nápady','**/napady prehled** — návrhy a hlasování.\n**/napady pridat** · **/napady upravit** — vlastní podnět.',link(objects,'suggestions'))
            if 'events' in visible:field('Akce a příležitosti','**/akce prehled** · **/akce prilezitosti** — bezplatné akce.\n**/akce discord** — nativní události a podmínky pořadatele.\n**/akce moje** — registrace.\n**/akce upozorneni** — dobrovolné DM.',link(objects,'events'))
            if 'opportunities' in visible:field('Příležitosti','Školy, spolupráce a komunitní příležitosti.',link(objects,'opportunities'))
            field('Dynamic Voice','**/voice panel** · **/voice rezim** · **/voice pristup** · **/voice prevzit**.' if active else 'Zatím neaktivováno vlastníkem serveru.')
        elif key=='support':
            field('Community Desk','**/ticket** — pomoc, bezpečnost, spolupráce nebo laboratoř.\n**/desk moje** — přehled tvých vlastních ticketů.')
            field('V existujícím ticketu','**/ticket-info** — stav.\n**/desk historie** — historie.\n**/desk uzavrit** / **/desk otevrit** — změna stavu.')
            field('Moderátorská rozhodnutí','**/moderace moje** — vlastní případy.\n**/moderace odvolani** — požádej o nové posouzení.')
            field('Dostupnost','**/stav** — stav tohoto bota, nikoli pohotovost moderátorů.')
        elif key=='team':
            if 'moderation' in team:field('Moderace a podpora','**/prehledy moderace** — pracovní přehled.\n**/moderace fronta** · **/moderace historie** · **/moderace zasah** · **/moderace naprava**\n**/guard fronta** · **/guard falesny-poplach** · **/guard pravidla**\n**/ticket-fronta** · **/desk prehled** · **/desk moderace**')
            if 'knowledge' in team:field('Znalostní redakce','**/znalosti fronta**')
            if 'challenges' in team:field('Vzdělávací tým','**/vyzvy fronta** · **/vyzvy pripravit** · **/vyzvy lab**')
            if 'events' in team:field('Pořádání akcí','**/akce pripravit** · **/akce fronta**')
            if 'ideas' in team:field('Komunitní návrhy','**/napady fronta** · **/napady rozhodnout**')
            if 'editorial' in team:field('Redakce','**/redakce** · **/redakcni-fronta** · **/moje-clanky**')
            if 'observatory' in team:field('Observatory','**/observatory fronta** · **/observatory stav**')
            if 'control' in team and i.user.id!=i.guild.owner_id:field('Diagnostika','**/system centrum** · **/system kontrola** — provozní přehled pro správce.')
        elif key=='control':
            field('Centrum řízení','**/system centrum** — sjednocený operační panel.\n**/system kontrola** · **/system sluzby** · **/system panely-obnovit**')
            field('Bezpečnost a audit','**/system opravneni** · **/system audit** · **/system audit-overit** · **/system retence**\n**/guard pravidla** · **/guard nastavit** · **/guard omezeni**')
            field('Služby a přehledy','**/voice diagnostika** · **/desk prehled** · **/prehledy souhrn** · **/prehledy digest**')
        field('Orientace','Nabídka vychází z aktuálně dostupného stavu Discordu. Každá akce má vlastní kontrolu oprávnění.')
        return validate_embed(e),key,sections,team
    class Navigation(discord.ui.View):
        def __init__(self,uid,key,sections,team=()):
            super().__init__(timeout=300);self.uid=uid
            options=[discord.SelectOption(label=s.label,value=k,description=s.description[:100],emoji=s.icon,default=k==key) for k,s in SECTIONS.items() if k in sections]
            select=discord.ui.Select(placeholder='Přejít do jiné části Polygonu',options=options)
            async def chosen(i):
                if i.user.id!=self.uid or not eligible(i):return await respond(i,'Tento rozcestník není dostupný.')
                e,current,available,t=render(i,select.values[0])
                self.stop()
                await i.response.edit_message(embed=e,view=Navigation(self.uid,current,available,t),allowed_mentions=none)
            select.callback=chosen;self.add_item(select)
            refresh=discord.ui.Button(label='Obnovit',emoji='🔄',style=discord.ButtonStyle.secondary,row=1)
            async def reload(i):
                if i.user.id!=self.uid or not eligible(i):return await respond(i,'Tento rozcestník není dostupný.')
                e,current,available,t=render(i,key)
                self.stop()
                await i.response.edit_message(embed=e,view=Navigation(self.uid,current,available,t),allowed_mentions=none)
            refresh.callback=reload;self.add_item(refresh)
            def add_action(label,emoji,action_key,style=discord.ButtonStyle.primary):
                fn=actions.get(action_key)
                if not fn:return
                b=discord.ui.Button(label=label,emoji=emoji,style=style,row=1)
                async def cb(i):
                    if i.user.id!=self.uid or not eligible(i):return await respond(i,'Tento rozcestník není dostupný.')
                    await fn(i)
                b.callback=cb;self.add_item(b)
            if key=='start':
                add_action('Vybrat role','🎛️','roles')
                add_action('Můj profil','👤','profile',discord.ButtonStyle.secondary)
            elif key=='support':
                add_action('Moje tickety','🎫','tickets')
            elif key=='control' or (key=='team' and 'control' in team):
                add_action('Control Centre','🛠️','control')
    async def open_nav(i):
        if not eligible(i):return await respond(i,'Rozcestník je dostupný členům Polygonu po dokončení vstupu.')
        e,key,sections,team=render(i,'start')
        await i.response.send_message(embed=e,view=Navigation(i.user.id,key,sections,team),ephemeral=True,allowed_mentions=none)
    def admin(i):
        return eligible(i) and not i.user.is_timed_out() and (i.user.id==i.guild.owner_id or roles.get('Administrator') in {r.id for r in i.user.roles})
    group=app_commands.Group(name='system',description='Provozní kontrola Polygon Bota')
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
        e=embed('Polygon | Control Centre','Diagnostika globálních práv, nikoliv kompletní audit oprávnění kanálů a hierarchie rolí.',GOLD,'SYSTEM / PREFLIGHT')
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
    if e.footer.text!=footer('COMMUNITY SERVICES / 01'):return False
    if any(not getattr(row,'children',None) for row in message.components):return False
    children=[child for row in message.components for child in row.children]
    return len(children)<=1 and all(getattr(c,'custom_id',None)=='polygon:ticket:open:v1' for c in children)


CONTROL_TABS=(
    ('health','Provoz a konfigurace','Stav bota, panely a aktivní runtime moduly.'),
    ('security','Bezpečnost, audit a retence','Pravidla Guard, aktivace auditu a retenční politika.'),
    ('pending','Rozpracované operace','Neověřené a zablokované stavy s přímou obnovou.'),
    ('workers','Pracovní smyčky','Stav automatických smyček a restart zastavených.'),
    ('capacity','Kapacita a služby','Fronty, Dynamic Voice, archiv a velikost úložišť.'),
    ('integrations','Open Lab a integrace','Samostatné žádosti Open Lab a vypnuté externí adaptéry.'),
)

def register_control_centre(bot,guild,roles,data_dir,deps,embed,respond,check_guild,resync_panels):
    """Unified interactive Control Centre for owner and scoped Administrator operations."""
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
    def render_tab(tab,role_level,notice=None):
        cmds=getattr(bot,'command_ids',{})
        if tab=='health':
            e=embed('Control Centre | Provoz a konfigurace','Jednotný operační panel Polygon 3.0.',GOLD,'CONTROL CENTRE / HEALTH')
            if notice:e.add_field(name='Provedená akce',value=notice[:1000],inline=False)
            lat=f'{round(bot.latency*1000)} ms' if bot.is_ready() and math.isfinite(bot.latency) else 'Neověřeno'
            e.add_field(name='Připojení Discordu',value=status_badge('ok' if bot.is_ready() else 'err',lat))
            e.add_field(name='Inicializace',value=status_badge('ok' if bot.installed else 'warn','Dokončena' if bot.installed else 'Probíhá'))
            flags=deps['flags']()
            flag_lines=[f"{'🟢' if v else '⚪'} {k}" for k,v in flags.items()]
            e.add_field(name='Aktivní runtime funkce',value='\n'.join(flag_lines),inline=False)
            e.add_field(name='Spravované panely',value=panel_lines(bot.panel_results),inline=False)
            if role_level=='owner':
                e.add_field(name='Další nástroje vlastníka',value=command_links('**/system opravneni** — úplná projekce ACL bez Administrator.\n**/system kontrola** — kontrola globálních oprávnění.',cmds),inline=False)
            return validate_embed(e)
        if tab=='pending':
            e=embed('Control Centre | Rozpracované operace','Neověřené a zablokované stavy napříč úložišti s možností přímého vyřešení.',RED,'CONTROL CENTRE / RECOVERY')
            if notice:e.add_field(name='Provedená akce',value=notice[:1000],inline=False)
            try:
                ops=deps['intelligence'].operations_detail()
                wl=deps['desk'].workload()
                e.add_field(name='Community Desk',value=f"ACL: **{ops['desk']['acl']}** · Přesuny: **{ops['desk']['moves']}** · Odvolání souhlasu: **{ops['desk']['consent']}**"+('\n'+'\n'.join(f"<#{x['id']}> · {x['reason']}" for x in wl['pending_ops'][:5]) if wl['pending_ops'] else ''),inline=False)
                e.add_field(name='Moderace & Guard',value=f"Nejisté zásahy: **{ops['moderation']['uncertain']}** · Aktivní/nejistá omezení: **{ops['operations']['containment']}**",inline=False)
                vp=deps['voice'].pending_list()
                e.add_field(name='Dynamic Voice',value=f"Neověřené rezervace: **{ops['operations']['voice']}** · Rozpracované změny: **{len(vp)}**"+('\n'+'\n'.join(f"`{x['key']}` · {x['action']}" for x in vp[:5]) if vp else ''),inline=False)
                notice_unc=deps['notices'].counts().get('uncertain',0)
                digest_unc=deps['digests'].db.execute("SELECT COUNT(*) FROM digests WHERE state='uncertain'").fetchone()[0]
                e.add_field(name='Redakce, Audit & Doručování',value=f"Blokované články: **{ops['content']['blocked']}** · Neověřený audit: **{ops['operations']['audit_uncertain']}** · Neověřené DM akcí: **{notice_unc}** · Neověřené digesty: **{digest_unc}**",inline=False)
                e.add_field(name='Podrobná obnova',value=command_links('**/desk overit** · **/moderace overit** · **/voice overit-zmenu** · **/redakcni-overit** · **/system audit-overit**',cmds),inline=False)
            except (ValueError,sqlite3.Error):
                e.add_field(name='Chyba čtení',value='Část lokální evidence není dostupná.',inline=False)
            return validate_embed(e)
        if tab=='workers':
            from worker_health_ui import LABELS as W_LABELS,STATES as W_STATES
            e=embed('Control Centre | Pracovní smyčky','Stav devíti automatických pracovních smyček od posledního startu.',GOLD,'CONTROL CENTRE / WORKERS')
            if notice:e.add_field(name='Provedená akce',value=notice[:1000],inline=False)
            rep=deps['health'].report({k:w.is_running() for k,w in deps['workers'].items()})
            for key,r in rep.items():
                kind='ok' if r['state'] in ('completed','running') else 'off' if r['state']=='disabled' else 'warn' if r['state']=='pending' else 'err'
                line=status_badge(kind,W_STATES.get(r['state'],r['state']))
                if r['last_success']:line+=f" · úspěch <t:{r['last_success']}:R>"
                if r['consecutive_failures']:line+=f" · chyby: {r['consecutive_failures']} ({r.get('last_error') or 'chyba'})"
                e.add_field(name=W_LABELS.get(key,key),value=line,inline=False)
            return validate_embed(e)
        if tab=='capacity':
            from recovery import DATABASES
            from voice import CAPACITY as V_CAP
            e=embed('Control Centre | Kapacita a služby','Volitelné služby, limity front a velikost místních SQLite úložišť.',BLUE,'CONTROL CENTRE / CAPACITY')
            if notice:e.add_field(name='Provedená akce',value=notice[:1000],inline=False)
            st=deps.get('state')
            voice_on=bool(st and st.get('voice_category') and st.get('voice_entry'))
            arch_on=bool(st and st.get('cases_archive'))
            e.add_field(name='Služby serveru',value=(
                f"Dynamic Voice: {status_badge('ok' if voice_on else 'off','Aktivní' if voice_on else 'Neaktivováno')}\n"
                f"Archiv Community Desk: {status_badge('ok' if arch_on else 'off','Aktivní' if arch_on else 'Neaktivováno')}\n"
                f"Audit Centre: {status_badge('ok' if deps['audit'].active() else 'off','Aktivní' if deps['audit'].active() else 'Neaktivováno / pozastaveno')}"
            ),inline=False)
            gs=deps['guard_store'].summary()
            ac=deps['audit_store'].counts()
            e.add_field(name='Fronty a limity',value=(
                f"Guard otevřené incidenty: **{gs['counts']['open']} / {gs['open_limit']}** (nezapsáno: {gs['dropped']})\n"
                f"Audit čekající outbox: **{ac.get('pending',0)} / 3000** (zahozeno: {ac.get('dropped',0)})\n"
                f"Dynamic Voice místnosti: **{len(deps['voice'].all())} / {V_CAP}**\n"
                f"Community Desk limit kategorie: **40 kanálů / kategorie**"
            ),inline=False)
            sizes=[]
            root=Path(data_dir)
            for name in DATABASES:
                p=root/name
                if p.exists():sizes.append(f"`{name}`: {p.stat().st_size/1024:.1f} KiB")
                else:sizes.append(f"`{name}`: —")
            e.add_field(name='Lokální databáze',value='\n'.join(sizes),inline=False)
            return validate_embed(e)
        if tab=='security':
            from guard import RULES,REACTION_LABELS
            e=embed('Control Centre | Bezpečnost, audit a retence','Přímá správa pravidel Polygon Guard, auditního streamu a retence kopií.',RED,'CONTROL CENTRE / SECURITY')
            if notice:e.add_field(name='Provedená akce',value=notice[:1000],inline=False)
            rlines=[]
            for k,r in deps['guard_store'].rules().items():
                react=REACTION_LABELS.get(r.get('reaction','signal'),'Pouze signál')
                rlines.append(f"{'🟢' if r['enabled'] else '⚪'} **{RULES[k][0]}** — {r['threshold']}/{r['window']} s · {react}")
            e.add_field(name='Polygon Guard pravidla',value='\n'.join(rlines),inline=False)
            e.add_field(name='Audit Centre',value=status_badge('ok' if deps['audit'].active() else 'off','Aktivní' if deps['audit'].active() else 'Neaktivováno / pozastaveno'))
            pol=deps['retention'].policy()
            e.add_field(name='Retence auditních kopií',value=(f"Aktivní · běžné {pol['routine']} d / bezpečnostní {pol['security']} d" if pol['enabled'] else f"Vypnuto (výchozí konzervativní režim · {pol['routine']}/{pol['security']} d)"),inline=False)
            e.add_field(name='Další konfigurace',value=command_links('**/guard domeny** · **/guard vyjimka** · **/guard omezeni**',cmds),inline=False)
            return validate_embed(e)
        # integrations / open lab
        from gateway import LABELS as G_LABELS
        from gateway_ui import STATES as G_STATES
        from challenges import LAB_ENVS
        e=embed('Control Centre | Open Lab a integrace','Polygon 3.0 běží samostatně bez nutnosti externích integrací.',BLUE,'CONTROL CENTRE / OPEN LAB')
        if notice:e.add_field(name='Provedená akce',value=notice[:1000],inline=False)
        pending_labs=deps['challenges'].list_lab_requests(status='pending')
        if pending_labs:
            lab_lines='\n'.join(f"`#{x['id']}` · **{LAB_ENVS.get(x['env_type'],x['env_type'])}** ({x['duration_hours']} h) · <@{x['requester']}>" for x in pending_labs[:6])
        else:
            lab_lines='Žádné čekající žádosti.'
        e.add_field(name=f'Čekající žádosti Open Lab ({len(pending_labs)})',value=lab_lines+'\n'+command_links('**/vyzvy lab** — posouzení a správa žádostí',cmds),inline=False)
        gw_lines='\n'.join(f"⚪ **{G_LABELS[key]}**: {G_STATES.get(r.state,r.state)}" for key,r in deps['gateway'].report().items())
        e.add_field(name='Externí integrace (mimo samostatný rozsah)',value='CYRIS, CloudStack, CYLAB CTF i CzechCybertron zůstávají pro samostatné nasazení vypnuté.\n'+gw_lines,inline=False)
        return validate_embed(e)

    class ConfirmOp(discord.ui.View):
        def __init__(self,uid,tab,title,action_fn):
            super().__init__(timeout=90);self.uid=uid;self.tab=tab;self.action_fn=action_fn
            yes=discord.ui.Button(label=title[:80],style=discord.ButtonStyle.danger)
            no=discord.ui.Button(label='Zpět',style=discord.ButtonStyle.secondary)
            async def yes_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                lvl=await verify_operator(i,owner_only=True)
                if lvl!='owner':return await respond(i,'Vyžadováno oprávnění vlastníka serveru.')
                self.stop()
                try:msg=await self.action_fn(i)
                except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:
                    msg='Akce nebyla dokončena: '+(str(exc) if isinstance(exc,ValueError) else type(exc).__name__)
                await i.edit_original_response(embed=render_tab(self.tab,lvl,msg),view=ControlView(self.uid,self.tab,lvl),allowed_mentions=none)
            async def no_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                lvl=await verify_operator(i)
                if not lvl:return await respond(i,'Oprávnění již není dostupné.')
                self.stop()
                await i.edit_original_response(embed=render_tab(self.tab,lvl),view=ControlView(self.uid,self.tab,lvl),allowed_mentions=none)
            yes.callback=yes_cb;no.callback=no_cb;self.add_item(yes);self.add_item(no)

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
            await i.edit_original_response(embed=render_rule(self.rule_key,'Limity pravidla byly aktualizovány.'),view=GuardRuleView(self.uid,self.rule_key),allowed_mentions=none)

    def render_rule(rule_key,notice=None):
        from guard import RULES,REACTION_LABELS
        r=deps['guard_store'].rules()[rule_key]
        label,_,_,lo,hi,wlo,whi=RULES[rule_key]
        e=embed(f'Polygon Guard | {label}','Přímá konfigurace ochranného pravidla.',RED,'CONTROL CENTRE / GUARD')
        if notice:e.add_field(name='Stav změny',value=notice[:1000],inline=False)
        e.add_field(name='Stav',value=status_badge('ok' if r['enabled'] else 'off','Zapnuto' if r['enabled'] else 'Vypnuto'))
        e.add_field(name='Práh / okno',value=f"**{r['threshold']}** za **{r['window']} s** (rozsah {lo}–{hi} / {wlo}–{whi} s)")
        e.add_field(name='Reakce',value=REACTION_LABELS.get(r.get('reaction','signal'),'Pouze signál'))
        return validate_embed(e)

    class GuardRuleView(discord.ui.View):
        def __init__(self,uid,rule_key):
            super().__init__(timeout=180);self.uid=uid;self.rule_key=rule_key
            cur=deps['guard_store'].rules()[rule_key]
            tog=discord.ui.Button(label='Vypnout pravidlo' if cur['enabled'] else 'Zapnout pravidlo',style=discord.ButtonStyle.danger if cur['enabled'] else discord.ButtonStyle.success)
            async def tog_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                lvl=await verify_operator(i,owner_only=True)
                if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                latest=deps['guard_store'].rules()[self.rule_key]
                try:deps['guard_store'].configure(self.rule_key,not bool(latest['enabled']),latest['threshold'],latest['window'],i.user.id)
                except ValueError as exc:return await respond(i,str(exc))
                self.stop()
                await i.edit_original_response(embed=render_rule(self.rule_key,'Stav pravidla byl přepnut.'),view=GuardRuleView(self.uid,self.rule_key),allowed_mentions=none)
            tog.callback=tog_cb;self.add_item(tog)
            from guard import RULES
            _,_,_,lo,hi,wlo,whi=RULES[rule_key]
            if lo!=hi or wlo!=whi:
                lim=discord.ui.Button(label='Upravit limity',style=discord.ButtonStyle.primary)
                async def lim_cb(i):
                    if i.user.id!=self.uid or i.user.id!=i.guild.owner_id:return await respond(i,'Pouze vlastník serveru.')
                    await i.response.send_modal(GuardLimitsModal(self.uid,self.rule_key,deps['guard_store'].rules()[self.rule_key]))
                lim.callback=lim_cb;self.add_item(lim)
            if rule_key in ('flood','mentions','spam'):
                next_mode='signal' if cur.get('reaction')=='warning' else 'warning'
                rb=discord.ui.Button(label='Přepnout na Pouze signál' if next_mode=='signal' else 'Přepnout na Evidované varování',style=discord.ButtonStyle.secondary)
                async def rb_cb(i):
                    if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                    lvl=await verify_operator(i,owner_only=True)
                    if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                    try:deps['guard_store'].reaction(self.rule_key,next_mode,i.user.id)
                    except ValueError as exc:return await respond(i,str(exc))
                    self.stop()
                    await i.edit_original_response(embed=render_rule(self.rule_key,'Reakce pravidla byla změněna.'),view=GuardRuleView(self.uid,self.rule_key),allowed_mentions=none)
                rb.callback=rb_cb;self.add_item(rb)
            back=discord.ui.Button(label='Zpět do Control Centre',style=discord.ButtonStyle.secondary)
            async def back_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                lvl=await verify_operator(i)
                if not lvl:return await respond(i,'Oprávnění již není dostupné.')
                self.stop()
                await i.edit_original_response(embed=render_tab('security',lvl),view=ControlView(self.uid,'security',lvl),allowed_mentions=none)
            back.callback=back_cb;self.add_item(back)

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
            e=embed('Control Centre | Náhled retence','Před uložením zkontroluj dopad na evidované kopie auditu.',RED,'CONTROL CENTRE / RETENTION')
            e.add_field(name='Navržená politika',value=f"{'Zapnuto' if en else 'Vypnuto'} · běžné **{r} d** · bezpečnostní **{s} d**",inline=False)
            e.add_field(name='Kopie splňující věk',value=f"K smazání z Discordu: **{prev['remote']}** · Lokální expirované: **{prev['local']}** · Chráněné (hold): **{prev['held']}** · Neověřené: **{prev['uncertain']}**",inline=False)
            async def apply_ret(_):
                deps['retention'].configure(en,r,s)
                return f"Retence uložena ({'aktivní' if en else 'vypnuto'}, {r}/{s} d)."
            await i.edit_original_response(embed=validate_embed(e),view=ConfirmOp(self.uid,'security','Potvrdit uložení retence',apply_ret),allowed_mentions=none)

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
            await i.edit_original_response(embed=render_tab('pending',lvl,f'Blokovaný článek #{self.aid} byl uzavřen jako neodeslaný.'),view=ControlView(self.uid,'pending',lvl),allowed_mentions=none)

    class AuditResolveView(discord.ui.View):
        def __init__(self,uid,row_id):
            super().__init__(timeout=90);self.uid=uid;self.row_id=row_id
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
                    await i.edit_original_response(embed=render_tab('pending',lvl,f'Auditní záznam #{self.row_id} uzavřen ({lbl_out}).'),view=ControlView(self.uid,'pending',lvl),allowed_mentions=none)
                b.callback=cb;self.add_item(b)
            back=discord.ui.Button(label='Zpět',style=discord.ButtonStyle.secondary)
            async def back_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                lvl=await verify_operator(i)
                if not lvl:return await respond(i,'Oprávnění již není dostupné.')
                self.stop()
                await i.edit_original_response(embed=render_tab('pending',lvl),view=ControlView(self.uid,'pending',lvl),allowed_mentions=none)
            back.callback=back_cb;self.add_item(back)

    class ControlView(discord.ui.View):
        def __init__(self,uid,tab,role_level):
            super().__init__(timeout=300);self.uid=uid;self.tab=tab;self.role_level=role_level
            sel=discord.ui.Select(placeholder='Přepnout sekci Control Centre',options=[discord.SelectOption(label=lbl,value=k,description=desc[:100],default=k==tab) for k,lbl,desc in CONTROL_TABS])
            async def pick_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                lvl=await verify_operator(i)
                if not lvl:return await respond(i,'Oprávnění již není dostupné.')
                self.stop()
                await i.edit_original_response(embed=render_tab(sel.values[0],lvl),view=ControlView(self.uid,sel.values[0],lvl),allowed_mentions=none)
            sel.callback=pick_cb;self.add_item(sel)
            ref=discord.ui.Button(label='Obnovit',emoji='🔄',style=discord.ButtonStyle.secondary,row=1)
            async def ref_cb(i):
                if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                lvl=await verify_operator(i)
                if not lvl:return await respond(i,'Oprávnění již není dostupné.')
                self.stop()
                await i.edit_original_response(embed=render_tab(self.tab,lvl),view=ControlView(self.uid,self.tab,lvl),allowed_mentions=none)
            ref.callback=ref_cb;self.add_item(ref)
            if tab=='health':
                if role_level=='owner':
                    rp=discord.ui.Button(label='Obnovit panely',emoji='🧩',style=discord.ButtonStyle.primary,row=1)
                    async def rp_cb(i):
                        if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        self.stop()
                        e=embed('Control Centre | Obnova panelů','Znovu ověří všech pět spravovaných vstupních panelů bez restartu. Vlastní úpravy a cizí zprávy zůstanou zachovány.',TEAL,'CONTROL CENTRE / PANELS')
                        async def do_resync(ev):
                            res=await resync_panels(ev.guild)
                            return 'Panely znovu ověřeny:\n'+panel_lines(res)
                        await i.edit_original_response(embed=validate_embed(e),view=ConfirmOp(self.uid,'health','Potvrdit obnovu panelů',do_resync),allowed_mentions=none)
                    rp.callback=rp_cb;self.add_item(rp)
                    if deps.get('initialize_panels'):
                        ip=discord.ui.Button(label='Inicializovat panely',style=discord.ButtonStyle.success,row=2)
                        async def init_cb(i):
                            if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                            lvl=await verify_operator(i,owner_only=True)
                            if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                            self.stop()
                            e=embed('Inicializace komunitních panelů','Doplní nové ovládací zprávy a příspěvky do existujících kanálů. Původní zprávy, role a kanály nemaže.',TEAL,'CONTROL CENTRE / PANELS')
                            async def apply(ev):
                                res=await deps['initialize_panels'](ev.guild)
                                return panel_lines(res)
                            await i.edit_original_response(embed=validate_embed(e),view=ConfirmOp(self.uid,'health','Potvrdit inicializaci',apply),allowed_mentions=none)
                        ip.callback=init_cb;self.add_item(ip)
                qp=discord.ui.Button(label='Kontrola globálních práv',emoji='🛡️',style=discord.ButtonStyle.secondary,row=1)
                async def qp_cb(i):
                    if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                    lvl=await verify_operator(i)
                    if not lvl:return await respond(i,'Oprávnění již není dostupné.')
                    try:me=await asyncio.wait_for(i.guild.fetch_member(bot.user.id),timeout=10)
                    except (discord.HTTPException,asyncio.TimeoutError):return await respond(i,'Členství bota nelze ověřit.')
                    p=me.guild_permissions
                    lines=['Administrator: **Ano** (neodebírat bez /system opravneni)' if p.administrator else 'Administrator: **Ne** (minimální režim)']
                    for lbl,miss in missing_permissions(p).items():
                        lines.append(f"{'🟢' if not miss else '⚠️'} **{lbl}**: " + ('OK' if not miss else 'chybí ' + ', '.join(miss)))
                    self.stop()
                    await i.edit_original_response(embed=render_tab('health',lvl,'\n'.join(lines)),view=ControlView(self.uid,'health',lvl),allowed_mentions=none)
                qp.callback=qp_cb;self.add_item(qp)
            elif tab=='security' and role_level=='owner':
                active_audit=deps['audit'].active()
                ab=discord.ui.Button(label='Pozastavit Audit Centre' if active_audit else 'Aktivovat Audit Centre',style=discord.ButtonStyle.danger if active_audit else discord.ButtonStyle.success,row=1)
                async def ab_cb(i):
                    if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                    lvl=await verify_operator(i,owner_only=True)
                    if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                    self.stop()
                    if deps['audit'].active():
                        e=embed('Control Centre | Pozastavení auditu','Pozastaví doručování auditních streamů a vyprší čekající frontu. Existující kanály zůstanou zachovány.',RED,'CONTROL CENTRE / AUDIT')
                        async def do_pause(_):
                            deps['audit_store'].pause()
                            return 'Audit Centre bylo pozastaveno.'
                        await i.edit_original_response(embed=validate_embed(e),view=ConfirmOp(self.uid,'security','Potvrdit pozastavení auditu',do_pause),allowed_mentions=none)
                    else:
                        e=embed('Control Centre | Aktivace Audit Centre','Vytvoří nebo ověří soukromou auditní kategorii, kanály a botem vlastněné webhooky a spustí doručování nových událostí.',TEAL,'CONTROL CENTRE / AUDIT')
                        async def do_act(ev):
                            await deps['audit'].provision(ev.guild)
                            return 'Audit Centre je aktivní a ověřené.'
                        await i.edit_original_response(embed=validate_embed(e),view=ConfirmOp(self.uid,'security','Potvrdit aktivaci auditu',do_act),allowed_mentions=none)
                ab.callback=ab_cb;self.add_item(ab)
                retb=discord.ui.Button(label='Nastavit retenci',emoji='🗂️',style=discord.ButtonStyle.secondary,row=1)
                async def retb_cb(i):
                    if i.user.id!=self.uid or i.user.id!=i.guild.owner_id:return await respond(i,'Pouze vlastník serveru.')
                    await i.response.send_modal(RetentionModal(self.uid,deps['retention'].policy()))
                retb.callback=retb_cb;self.add_item(retb)
                from guard import RULES,REACTION_LABELS
                rsel=discord.ui.Select(placeholder='Upravit pravidlo Polygon Guard…',row=2,options=[
                    discord.SelectOption(
                        label=f"{'🟢' if r['enabled'] else '⚪'} {RULES[k][0]}"[:100],
                        value=k,
                        description=f"{r['threshold']}/{r['window']} s · {REACTION_LABELS.get(r.get('reaction','signal'),'Signál')}"[:100],
                    ) for k,r in deps['guard_store'].rules().items()
                ])
                async def rsel_cb(i):
                    if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                    lvl=await verify_operator(i,owner_only=True)
                    if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                    self.stop()
                    await i.edit_original_response(embed=render_rule(rsel.values[0]),view=GuardRuleView(self.uid,rsel.values[0]),allowed_mentions=none)
                rsel.callback=rsel_cb;self.add_item(rsel)
            elif tab=='workers' and role_level=='owner':
                rep=deps['health'].report({k:w.is_running() for k,w in deps['workers'].items()})
                stopped=[k for k,r in rep.items() if r['state']!='disabled' and not deps['workers'][k].is_running()]
                if stopped:
                    rst=discord.ui.Button(label=f'Spustit zastavené smyčky ({len(stopped)})',style=discord.ButtonStyle.primary,row=1)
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
                        await i.edit_original_response(embed=render_tab('workers',lvl,'Spuštěny smyčky: '+', '.join(started) if started else 'Všechny povolené smyčky již běží.'),view=ControlView(self.uid,'workers',lvl),allowed_mentions=none)
                    rst.callback=rst_cb;self.add_item(rst)
            elif tab=='pending' and role_level=='owner':
                unc=deps['audit_store'].uncertain_rows(15)
                if unc:
                    usel=discord.ui.Select(placeholder='Uzavřít neověřený auditní záznam…',row=2,options=[
                        discord.SelectOption(label=f"Audit #{x['id']} · {x['stream']}"[:100],value=str(x['id']),description=f"{x['event']} (objekt {x['object_id'] or '—'})"[:100]) for x in unc
                    ])
                    async def usel_cb(i):
                        if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        rid=int(usel.values[0])
                        self.stop()
                        e=embed(f'Control Centre | Audit #{rid}','Zkontroluj příslušný auditní kanál v Discordu a zvol skutečný stav doručení.',RED,'CONTROL CENTRE / AUDIT')
                        await i.edit_original_response(embed=validate_embed(e),view=AuditResolveView(self.uid,rid),allowed_mentions=none)
                    usel.callback=usel_cb;self.add_item(usel)
                blk=blocked_articles()
                if blk:
                    bsel=discord.ui.Select(placeholder='Uzavřít blokovaný článek jako neodeslaný…',row=3,options=[
                        discord.SelectOption(label=f"Článek #{x['id']} · {x['title'][:60]}"[:100],value=str(x['id']),description=(x['reason'] or x['service'])[:100]) for x in blk
                    ])
                    async def bsel_cb(i):
                        if i.user.id!=self.uid or i.user.id!=i.guild.owner_id:return await respond(i,'Pouze vlastník serveru.')
                        await i.response.send_modal(DiscardBlockedModal(self.uid,int(bsel.values[0])))
                    bsel.callback=bsel_cb;self.add_item(bsel)
            elif tab=='capacity' and role_level=='owner':
                st=deps.get('state')
                vs=deps.get('voice_service')
                if vs and st and not (st.get('voice_category') and st.get('voice_entry')):
                    vb=discord.ui.Button(label='Aktivovat Dynamic Voice',emoji='🎙️',style=discord.ButtonStyle.success,row=1)
                    async def vb_cb(i):
                        if i.user.id!=self.uid:return await respond(i,'Tento panel není dostupný.')
                        lvl=await verify_operator(i,owner_only=True)
                        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
                        self.stop()
                        e=embed('Control Centre | Aktivace Dynamic Voice','Vytvoří vyhrazenou kategorii Dynamic Voice a vstupní hlasový kanál.',TEAL,'CONTROL CENTRE / VOICE')
                        async def do_voice(ev):
                            cat,entry=await vs.install(ev.guild)
                            return f'Dynamic Voice aktivován ({cat.name} / {entry.mention}).'
                        await i.edit_original_response(embed=validate_embed(e),view=ConfirmOp(self.uid,'capacity','Potvrdit aktivaci Dynamic Voice',do_voice),allowed_mentions=none)
                    vb.callback=vb_cb;self.add_item(vb)

    async def open_centre(i,tab='health'):
        lvl=await verify_operator(i)
        if not lvl:return await respond(i,'Control Centre je dostupné vlastníkovi serveru a roli Administrator.')
        await i.followup.send(embed=render_tab(tab,lvl),view=ControlView(i.user.id,tab,lvl),ephemeral=True,allowed_mentions=none)

    @group.command(name='centrum',description='Jednotné Control Centre pro vlastníka a správce Polygonu')
    @app_commands.choices(sekce=[app_commands.Choice(name=lbl,value=k) for k,lbl,_ in CONTROL_TABS])
    async def control_centre(i:discord.Interaction,sekce:app_commands.Choice[str]|None=None):
        await open_centre(i,sekce.value if sekce else 'health')
    @group.command(name='panely-obnovit',description='Vlastník: znovu ověřit a připojit spravované vstupní panely bez restartu')
    async def repair_panels(i:discord.Interaction,potvrdit:bool=False):
        if not check_guild(i) or i.user.id!=i.guild.owner_id:return await respond(i,'Pouze vlastník serveru.')
        if not potvrdit:return await respond(i,'Znovu ověří všech pět spravovaných panelů. Vlastní úpravy a neznámé zprávy zachová. Potvrď potvrdit:true.')
        lvl=await verify_operator(i,owner_only=True)
        if lvl!='owner':return await respond(i,'Oprávnění vlastníka nelze ověřit.')
        results=await resync_panels(i.guild)
        e=embed('Control Centre | Obnova panelů','Výsledek opětovné kontroly pěti spravovaných panelů.',TEAL,'CONTROL CENTRE / PANELS')
        e.add_field(name='Výsledek',value=panel_lines(results),inline=False)
        await i.followup.send(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
    @group.command(name='inicializovat-panely',description='Vlastník: doplnit chybějící ovládací panely do stávajících kanálů')
    async def initialize_panels(i:discord.Interaction,potvrdit:bool=False):
        if not check_guild(i) or i.user.id!=i.guild.owner_id:return await respond(i,'Pouze vlastník serveru.')
        if not potvrdit:return await respond(i,'Vytvoří chybějící ovládání bez odstranění původních zpráv. Použij potvrdit:true.')
        lvl=await verify_operator(i,owner_only=True)
        if lvl!='owner':return await respond(i,'Oprávnění vlastníka nelze ověřit.')
        if not deps.get('initialize_panels'):return await respond(i,'Inicializace není dostupná.')
        res=await deps['initialize_panels'](i.guild)
        await i.followup.send(embed=render_tab('health',lvl,panel_lines(res)),view=ControlView(i.user.id,'health',lvl),ephemeral=True,allowed_mentions=none)

    @group.command(name='panel-pripojit',description='Vlastník: ověřit identitu panelu po přerušené inicializaci')
    @app_commands.choices(panel=[app_commands.Choice(name=k,value=k) for k in ('desk','welcome','ideas','events','challenges')])
    async def attach_panel(i:discord.Interaction,panel:app_commands.Choice[str],identifikator:str):
        lvl=await verify_operator(i,owner_only=True)
        if lvl!='owner':return await respond(i,'Pouze vlastník serveru.')
        if not deps.get('entry_panels'):return await respond(i,'Inicializace není dostupná.')
        try:
            from core import snowflake
            async with bot.lock:
                bot.panel_results[panel.value]=await deps['entry_panels'].attach(i.guild,panel.value,snowflake(identifikator))
        except (ValueError,discord.HTTPException,asyncio.TimeoutError) as exc:return await respond(i,'Panel nelze ověřit: '+type(exc).__name__)
        await respond(i,'Identita panelu byla ověřena a připojena.')
    return open_centre
