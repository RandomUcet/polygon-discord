"""Compact private navigator, Control Centre hub and read-only operator permission diagnostics."""
import asyncio,discord,math,sqlite3
from pathlib import Path
from discord import app_commands
from navigator import SECTIONS,capabilities,missing_permissions
from design import command_links,validate_embed,footer,GOLD,TEAL,BLUE,RED,panel_lines,panels_complete,status_badge

def register(bot,guild,roles,channels,state,embed,respond,check_guild,observatory):
    none=discord.AllowedMentions.none()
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
            field('Infrastruktura','Provozní přehled je neveřejný. Dostupnost integrací ověřuje vlastník serveru.')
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
            field('Bezpečnost a integrace','**/system opravneni** · **/system infrastruktura** · **/system automatizace**\n**/guard pravidla** · **/guard nastavit** · **/guard omezeni**')
            field('Audit a retence','**/system audit** · **/system audit-overit** · **/system retence**\n**/voice diagnostika** · **/desk prehled**')
            field('Community Intelligence','**/prehledy souhrn** · **/prehledy provoz** · **/prehledy digest**')
        field('Orientace','Nabídka vychází z aktuálně dostupného stavu Discordu. Každá akce má vlastní kontrolu oprávnění.')
        return validate_embed(e),key,sections
    class Navigation(discord.ui.View):
        def __init__(self,uid,key,sections):
            super().__init__(timeout=300);self.uid=uid
            options=[discord.SelectOption(label=s.label,value=k,description=s.description[:100],emoji=s.icon,default=k==key) for k,s in SECTIONS.items() if k in sections]
            select=discord.ui.Select(placeholder='Přejít do jiné části Polygonu',options=options)
            async def chosen(i):
                if i.user.id!=self.uid or not eligible(i):return await respond(i,'Tento rozcestník není dostupný.')
                e,current,available=render(i,select.values[0])
                self.stop()
                await i.response.edit_message(embed=e,view=Navigation(self.uid,current,available),allowed_mentions=none)
            select.callback=chosen;self.add_item(select)
            refresh=discord.ui.Button(label='Obnovit',emoji='🔄',style=discord.ButtonStyle.secondary,row=1)
            async def reload(i):
                if i.user.id!=self.uid or not eligible(i):return await respond(i,'Tento rozcestník není dostupný.')
                e,current,available=render(i,key)
                self.stop()
                await i.response.edit_message(embed=e,view=Navigation(self.uid,current,available),allowed_mentions=none)
            refresh.callback=reload;self.add_item(refresh)
    async def open_nav(i):
        if not eligible(i):return await respond(i,'Rozcestník je dostupný členům Polygonu po dokončení vstupu.')
        e,key,sections=render(i,'start')
        await i.response.send_message(embed=e,view=Navigation(i.user.id,key,sections),ephemeral=True,allowed_mentions=none)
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
    ('pending','Rozpracované operace','Neověřené a zablokované stavy napříč 8 databázemi.'),
    ('workers','Pracovní smyčky','Stav automatických smyček a posledních chyb.'),
    ('capacity','Kapacita a úložiště','Využití front, místností a velikosti SQLite úložišť.'),
    ('security','Bezpečnost, audit a retence','Pravidla Guard, stav auditu a retenční politiky.'),
    ('integrations','Integrace a Open Lab','Infrastructure Gateway a externí integrační rozhraní.'),
)

def register_control_centre(bot,guild,roles,data_dir,deps,embed,respond,check_guild,resync_panels):
    """Unified interactive Control Centre for owner and scoped Administrator diagnostics."""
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
    def render_tab(tab,role_level):
        cmds=getattr(bot,'command_ids',{})
        if tab=='health':
            e=embed('Control Centre | Provoz a konfigurace','Jednotný operační přehled Polygon 3.0.',GOLD,'CONTROL CENTRE / HEALTH')
            lat=f'{round(bot.latency*1000)} ms' if bot.is_ready() and math.isfinite(bot.latency) else 'Neověřeno'
            e.add_field(name='Připojení Discordu',value=status_badge('ok' if bot.is_ready() else 'err',lat))
            e.add_field(name='Inicializace',value=status_badge('ok' if bot.installed else 'warn','Dokončena' if bot.installed else 'Probíhá'))
            flags=deps['flags']()
            flag_lines=[f"{'🟢' if v else '⚪'} {k}" for k,v in flags.items()]
            e.add_field(name='Aktivní runtime funkce',value='\n'.join(flag_lines),inline=False)
            e.add_field(name='Spravované panely',value=panel_lines(bot.panel_results),inline=False)
            if role_level=='owner':
                e.add_field(name='Akce vlastníka',value=command_links('**/system panely-obnovit** · **/system opravneni** · **/system kontrola**',cmds),inline=False)
            return validate_embed(e)
        if tab=='pending':
            e=embed('Control Centre | Rozpracované operace','Sjednocený přehled neověřených a blokovaných stavů napříč všemi úložišti.',RED,'CONTROL CENTRE / RECOVERY')
            try:
                ops=deps['intelligence'].operations_detail()
                wl=deps['desk'].workload()
                e.add_field(name='Community Desk',value=f"ACL: **{ops['desk']['acl']}** · Přesuny: **{ops['desk']['moves']}** · Odvolání souhlasu: **{ops['desk']['consent']}**"+('\n'+'\n'.join(f"<#{x['id']}> · {x['reason']}" for x in wl['pending_ops'][:5]) if wl['pending_ops'] else ''),inline=False)
                e.add_field(name='Moderace & Guard',value=f"Nejisté zásahy: **{ops['moderation']['uncertain']}** · Aktivní/nejistá omezení: **{ops['operations']['containment']}**",inline=False)
                vp=deps['voice'].pending_list()
                e.add_field(name='Dynamic Voice',value=f"Neověřené rezervace: **{ops['operations']['voice']}** · Rozpracované změny: **{len(vp)}**"+('\n'+'\n'.join(f"`{x['key']}` · {x['action']}" for x in vp[:5]) if vp else ''),inline=False)
                unc_audit=deps['audit_store'].uncertain_rows(5)
                notice_unc=deps['notices'].counts().get('uncertain',0)
                digest_unc=deps['digests'].db.execute("SELECT COUNT(*) FROM digests WHERE state='uncertain'").fetchone()[0]
                e.add_field(name='Redakce, Audit & Doručování',value=f"Blokované články: **{ops['content']['blocked']}** · Neověřený audit: **{ops['operations']['audit_uncertain']}** · Neověřené DM akcí: **{notice_unc}** · Neověřené digesty: **{digest_unc}**",inline=False)
                e.add_field(name='Obnova',value=command_links('**/desk overit** · **/moderace overit** · **/voice overit-zmenu** · **/redakcni-overit** · **/system audit-overit**',cmds),inline=False)
            except (ValueError,sqlite3.Error):
                e.add_field(name='Chyba čtení',value='Část lokální evidence není dostupná.',inline=False)
            return validate_embed(e)
        if tab=='workers':
            from worker_health_ui import LABELS as W_LABELS,STATES as W_STATES
            e=embed('Control Centre | Pracovní smyčky','Stav devíti automatických pracovních smyček od posledního startu.',GOLD,'CONTROL CENTRE / WORKERS')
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
            e=embed('Control Centre | Kapacita a úložiště','Aktuální obsazenost front a velikost místních SQLite databází.',BLUE,'CONTROL CENTRE / CAPACITY')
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
            e=embed('Control Centre | Bezpečnost, audit a retence','Konfigurace Polygon Guard, auditního streamu a ochrany záznamů.',RED,'CONTROL CENTRE / SECURITY')
            rlines=[]
            for k,r in deps['guard_store'].rules().items():
                react=REACTION_LABELS.get(r.get('reaction','signal'),'Pouze signál')
                rlines.append(f"{'🟢' if r['enabled'] else '⚪'} **{RULES[k][0]}** — {r['threshold']}/{r['window']} s · {react}")
            e.add_field(name='Polygon Guard pravidla',value='\n'.join(rlines),inline=False)
            e.add_field(name='Audit Centre',value=status_badge('ok' if deps['audit'].active() else 'off','Aktivní' if deps['audit'].active() else 'Neaktivováno / pozastaveno'))
            pol=deps['retention'].policy()
            e.add_field(name='Retence auditních kopií',value=(f"Aktivní · běžné {pol['routine_days']} d / bezpečnostní {pol['security_days']} d" if pol['enabled'] else 'Vypnuto (výchozí konzervativní režim)'),inline=False)
            e.add_field(name='Správa',value=command_links('**/guard pravidla** · **/system audit** · **/system retence**',cmds),inline=False)
            return validate_embed(e)
        # integrations
        from gateway import LABELS as G_LABELS,ADAPTER_BOUNDARIES
        from gateway_ui import STATES as G_STATES
        e=embed('Control Centre | Integrace a Open Lab','Read-only stav externích rozhraní a laboratorních žádostí.',BLUE,'CONTROL CENTRE / INTEGRATIONS')
        for key,r in deps['gateway'].report().items():
            e.add_field(name=G_LABELS[key],value=G_STATES.get(r.state,r.state)+(f' · kontrola <t:{r.checked}:R>' if r.checked else ''),inline=False)
        e.add_field(name='Vypnuté integrační hranice',value='\n'.join(f"⚪ **{b['name']}** — {b['detail']}" for b in ADAPTER_BOUNDARIES.values()),inline=False)
        pending_labs=len(deps['challenges'].list_lab_requests(status='pending'))
        e.add_field(name='Open Lab žádosti',value=f'Čekající na posouzení: **{pending_labs}** · '+command_links('**/vyzvy lab**',cmds),inline=False)
        return validate_embed(e)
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
    @group.command(name='centrum',description='Jednotné Control Centre pro vlastníka a správce Polygonu')
    @app_commands.choices(sekce=[app_commands.Choice(name=lbl,value=k) for k,lbl,_ in CONTROL_TABS])
    async def control_centre(i:discord.Interaction,sekce:app_commands.Choice[str]|None=None):
        lvl=await verify_operator(i)
        if not lvl:return await respond(i,'Control Centre je dostupné vlastníkovi serveru a roli Administrator.')
        tab=sekce.value if sekce else 'health'
        await i.followup.send(embed=render_tab(tab,lvl),view=ControlView(i.user.id,tab,lvl),ephemeral=True,allowed_mentions=none)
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
    return group
