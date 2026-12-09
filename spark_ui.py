"""CYLAB 3.1 — Structured Discord UI for Spark Intelligence (Components V2 & Embeds).

- No generic chatbot persona, no dedicated AI chat channel, no raw plaintext LLM blobs.
- Clearly separates deterministic authoritative metadata from generated "AI přehled" interpretation.
- Provides `/zeptat` (plus modal entry from `/cylab` & `/rozcestnik`) and an interactive owner-only
  Components V2 Spark Admin Centre (`/spark stav`, plus direct `/spark` subcommands).
"""
import discord
from discord import app_commands

from design import (
    DARK_ORANGE,
    GRAPHITE,
    SIGNAL_ORANGE,
    SLATE,
    safe_text,
    validate_embed,
    v2_container,
    v2_sep,
    v2_text,
)
from observatory import RADAR_CATEGORIES, SEVERITY_LABELS, SOURCES, TECH_LABELS
from spark import AI_LABEL, EditorialEnrichment, KnowledgeAnswer
from spark_proactive import (
    analyze_community_gaps,
    analyze_knowledge_maintenance,
    analyze_security_clusters,
    summarize_operational_health,
)

ACTION_LABELS = {
    'directory': 'Rozcestník',
    'learning': 'CYLAB Learning',
    'challenges': 'Praktické výzvy',
    'radar': 'Security Radar',
    'events': 'Kalendář akcí',
    'opportunities': 'Příležitosti',
    'ticket': 'Community Desk',
}


def format_enriched_observatory_embed(item, enrichment: EditorialEnrichment | None):
    """Compose an Observatory / Security Radar embed keeping source facts strictly separate from AI přehled."""
    label, service, _ = SOURCES[item['feed']]
    title = safe_text(item['title'], 200)
    meta = [f'**{label}**', f"<t:{item['published']}:D>"]
    if service == 'security':
        meta.append(RADAR_CATEGORIES.get(item.get('category'), 'Bezpečnostní informace'))
        if item.get('severity') not in (None, 'unknown'):
            meta.append(SEVERITY_LABELS.get(item['severity'], 'Neuvedeno zdrojem'))

    lines = [' · '.join(meta)]
    if service == 'security':
        techs = [TECH_LABELS[t] for t in (item.get('technologies') or '').split(',') if t in TECH_LABELS]
        if techs:
            lines.append('-# Oblasti: ' + ', '.join(techs))

    if enrichment is None:
        summary = safe_text(item.get('summary') or '', 600)
        if summary:
            lines.extend(('', summary))
    else:
        lines.extend((
            '',
            f'-# **{AI_LABEL}** · shrnutí generované ze zdrojového textu',
            safe_text(enrichment.summary_cs, 420),
            '',
            f'**Proč je to důležité**\n{safe_text(enrichment.why_it_matters, 320)}',
        ))
        if service == 'security' and enrichment.defensive_impact:
            lines.extend(('', f'**Obranný dopad**\n{safe_text(enrichment.defensive_impact, 320)}'))
        if service == 'security' and enrichment.recommended_steps:
            steps_txt = '\n'.join(f'• {safe_text(s, 180)}' for s in enrichment.recommended_steps[:4])
            lines.extend(('', f'**Doporučené obranné kroky**\n{steps_txt}'))
        if enrichment.related_resources:
            rel_lines = []
            for r in enrichment.related_resources[:3]:
                rtitle = safe_text(r.get('title', ''), 90)
                rurl = r.get('url') or ''
                rel_lines.append(f'• [{rtitle}]({rurl})' if rurl.startswith('https://') else f'• {rtitle}')
            lines.extend(('', '**Související zdroje CYLAB**\n' + '\n'.join(rel_lines)))
        notes = []
        if enrichment.source_limitations:
            notes.append(f'Omezení zdroje: {safe_text(enrichment.source_limitations, 180)}')
        if enrichment.is_stale_warning:
            notes.append('Poznámka: zdrojová zpráva je starší než 14 dní — ověř aktuální stav u dodavatele.')
        if enrichment.advisory_update_of:
            notes.append(f'Aktualizace dřívějšího záznamu #{enrichment.advisory_update_of}.')
        if enrichment.source_conflict_with:
            notes.append(f'Možný rozpor se záznamem #{enrichment.source_conflict_with} — vyžaduje redakční ověření.')
        if notes:
            lines.extend(('', '-# ' + ' · '.join(notes)))

    lines.extend(('', f"[Otevřít původní zdroj]({item['url']})"))
    e = discord.Embed(
        title=title,
        url=item['url'],
        description='\n'.join(lines)[:4096],
        color=DARK_ORANGE if service == 'security' else GRAPHITE,
    )
    if enrichment is not None:
        e.set_footer(text=f'CYLAB / {AI_LABEL} · Autoritativní údaje vždy ověř u původního zdroje')
    return validate_embed(e)


def format_editorial_enrichment_preview(enrichment: EditorialEnrichment, *, is_security: bool = False):
    """Structured Czech preview of cached AI přehled for editorial review & V2 reader detail."""
    parts = [
        f'-# **{AI_LABEL}** · podpůrný výtah ze zdroje (vyžaduje ověření u originálu)',
        safe_text(enrichment.summary_cs, 360),
        f'**Proč je to důležité:** {safe_text(enrichment.why_it_matters, 260)}',
    ]
    if is_security and enrichment.defensive_impact:
        parts.append(f'**Obranný dopad:** {safe_text(enrichment.defensive_impact, 260)}')
    if is_security and enrichment.recommended_steps:
        parts.append(
            '**Obranné kroky:**\n'
            + '\n'.join(f'• {safe_text(s, 150)}' for s in enrichment.recommended_steps[:3])
        )
    if enrichment.related_resources:
        rel = []
        for r in enrichment.related_resources[:3]:
            rt = safe_text(r.get('title', ''), 80)
            ru = r.get('url') or ''
            rel.append(f'• [{rt}]({ru})' if ru.startswith('https://') else f'• {rt}')
        parts.append('**Související zdroje CYLAB:**\n' + '\n'.join(rel))
    notes = []
    if enrichment.source_limitations:
        notes.append(f'Omezení zdroje: {safe_text(enrichment.source_limitations, 140)}')
    if enrichment.is_stale_warning:
        notes.append('Zdroj je starší než 14 dní.')
    if enrichment.advisory_update_of:
        notes.append(f'Aktualizuje záznam #{enrichment.advisory_update_of}.')
    if enrichment.source_conflict_with:
        notes.append(f'Možný rozpor se záznamem #{enrichment.source_conflict_with}.')
    if notes:
        parts.append('-# ' + ' · '.join(notes))
    return '\n\n'.join(parts)


def build_editorial_draft_suggestion(item, enrichment: EditorialEnrichment | None):
    """Build an editable human-reviewed draft seed from cached AI přehled without altering source facts."""
    if enrichment is None:
        return ''
    _, service, _ = SOURCES[item['feed']]
    lines = [
        f'[{AI_LABEL} — před schválením ověř u původního zdroje]',
        safe_text(enrichment.summary_cs, 600),
        '',
        'Proč je to důležité:',
        safe_text(enrichment.why_it_matters, 400),
    ]
    if service == 'security' and enrichment.defensive_impact:
        lines.extend(('', 'Obranný dopad:', safe_text(enrichment.defensive_impact, 400)))
    if service == 'security' and enrichment.recommended_steps:
        lines.extend(('', 'Doporučené obranné kroky:'))
        lines.extend(f'- {safe_text(s, 180)}' for s in enrichment.recommended_steps[:4])
    if enrichment.related_resources:
        lines.extend(('', 'Související publikované zdroje CYLAB:'))
        for r in enrichment.related_resources[:3]:
            rt = safe_text(r.get('title', ''), 90)
            ru = r.get('url') or ''
            lines.append(f'- {rt}: {ru}' if ru.startswith('https://') else f'- {rt}')
    if enrichment.source_limitations:
        lines.extend(('', f'Omezení zdroje: {safe_text(enrichment.source_limitations, 220)}'))
    return '\n'.join(lines)[:3500]


def build_qa_view(answer: KnowledgeAnswer, uid, actions=None, check_access=None, *, ask_again_cb=None,check_action=None):
    """Restrained Components V2 LayoutView for structured CYLAB public-knowledge answers."""
    actions = actions or {}
    view = discord.ui.LayoutView(timeout=300)

    header_sub = (
        f'{AI_LABEL} · vychází pouze z publikovaného obsahu CYLAB; ověř u zdrojů'
        if answer.ai_generated
        else f'Veřejný katalog CYLAB · {safe_text(answer.fallback_reason or "přímé vyhledání", 140)}'
    )
    items = [
        v2_text(f'-# CYLAB  /  ZNALOSTNÍ PŘEHLED\n## {safe_text(answer.title, 120)}\n-# {header_sub}'),
        v2_sep(),
        v2_text(safe_text(answer.answer_cs, 1100)),
    ]

    if answer.key_points:
        pts = '\n'.join(f'• {safe_text(p, 180)}' for p in answer.key_points[:4])
        items.append(v2_sep())
        items.append(v2_text(f'**Klíčové body**\n{pts}'))

    if answer.citations:
        cite_lines = []
        for c in answer.citations[:4]:
            ctitle = safe_text(c.get('title', ''), 100)
            curl = c.get('url') or ''
            cid = safe_text(c.get('id', ''), 40)
            if curl.startswith('https://'):
                cite_lines.append(f'• [{ctitle}]({curl}) (`{cid}`)')
            else:
                cite_lines.append(f'• {ctitle} (`{cid}`)')
        items.append(v2_sep())
        items.append(v2_text('**Ověřené zdroje CYLAB**\n' + '\n'.join(cite_lines)))

    nav_buttons = []
    for act_key in answer.suggested_actions[:3]:
        fn = actions.get(act_key)
        lbl = ACTION_LABELS.get(act_key)
        if not fn or not lbl:
            continue
        b = discord.ui.Button(label=lbl, style=discord.ButtonStyle.primary if not nav_buttons else discord.ButtonStyle.secondary)

        async def _go(ev, callback=fn, action=act_key):
            # Fresh authorization & visibility recheck before executing any allowlisted navigation action.
            if ev.user.id != uid or (check_access is not None and not check_access(ev)) or (check_action is not None and not check_action(ev,action)):
                return await ev.response.send_message('Tato akce není dostupná.', ephemeral=True)
            await callback(ev)

        b.callback = _go
        nav_buttons.append(b)
    if ask_again_cb is not None and len(nav_buttons) < 5:
        again = discord.ui.Button(label='Další dotaz', style=discord.ButtonStyle.secondary)

        async def _again(ev):
            if ev.user.id != uid or (check_access is not None and not check_access(ev)):
                return await ev.response.send_message('Tato akce není dostupná.', ephemeral=True)
            await ask_again_cb(ev)

        again.callback = _again
        nav_buttons.append(again)
    if nav_buttons:
        items.append(v2_sep())
        items.append(discord.ui.ActionRow(*nav_buttons))

    accent = SIGNAL_ORANGE if answer.ai_generated else SLATE
    view.add_item(v2_container(*items, accent=accent))
    return view


def _spark_status_blocks(cfg, latest_digest=None, notice=None):
    state_lbl = ('● Připraven k inferenci' if cfg['broker_healthy'] else '○ Zapnuto, API nedostupné') if cfg['enabled'] else '○ AI inference vypnuta'
    transport_label='DGX Spark · přímé API' if cfg.get('transport','direct')=='direct' else 'Volitelný broker'
    broker_lbl = f"{cfg['broker_state']} ({'ověřeno' if cfg['broker_healthy'] else 'neověřeno / blokováno'})"
    q = cfg['queue']
    idx = cfg.get('index') or {'total': 0, 'embedded': 0}
    pressure_txt = (
        f" · CYRIS fronta: {cfg.get('cyris_support_waiting', 0)}/{cfg.get('cyris_regular_waiting', 0)}"
        + (' (priorita aktivní)' if cfg.get('cyris_interactive_pressure') else '')
        if cfg['broker_healthy'] and cfg.get('transport')=='broker'
        else ''
    )
    modules_txt = (
        f"Redakce: **{'ZAP' if cfg['editorial_enabled'] else 'VYP'}** · "
        f"Dotazy (`/zeptat`): **{'ZAP' if cfg['qa_enabled'] else 'VYP'}** · "
        f"Pozadí: **{'ZAP' if cfg['background_enabled'] else 'VYP'}**"
    )
    blocks = [
        v2_text(f'-# CYLAB  /  SPARK INTELLIGENCE\n## Provozní stav Spark\n-# {state_lbl} · {transport_label}: {broker_lbl}'),
    ]
    if notice:
        blocks.extend((v2_sep(), v2_text(f'**Výsledek akce**\n{safe_text(notice, 260)}')))
    blocks.extend((
        v2_sep(),
        v2_text(
            f"**Přepínače (oba musí být zapnuté)**\nNasazení (`POLYGON_SPARK_ENABLED`): **{'ZAP' if cfg['env_enabled'] else 'VYP'}** · "
            f"Vlastník (`/spark rezim`): **{'ZAP' if cfg['db_enabled'] else 'VYP'}**\n"
            f"**Nastavení modulů (pouze při aktivní inferenci)**\n{modules_txt}\n"
            f"**Připojení k modelům**\n{safe_text(cfg.get('broker_detail') or 'Bez ověřeného stavu.', 200)}{pressure_txt}\n"
            f"**Modely & veřejný index**\nChat: `{cfg['chat_model']}` · Embedding: `{cfg['embedding_model']}`\n"
            f"Index: **{idx.get('total', 0)}** záznamů ({idx.get('embedded', 0)} s embeddingem)\n"
            f"**Rozpočet a fronta**\nDnešní volání: **{cfg['calls_today']} / {cfg['daily_budget']}** · "
            f"Fronta: čeká {q['pending']} · běží {q['running']} · hotovo {q['done']} · chyby {q['failed']}"
        ),
    ))
    if latest_digest:
        blocks.extend((
            v2_sep(),
            v2_text(
                f"**Poslední koncept přehledu ({latest_digest['period_key']})**\n"
                f"{safe_text(latest_digest['title'], 120)} · stav: `{latest_digest['status']}`"
            ),
        ))
    return blocks


def build_spark_status_view(cfg, latest_digest=None, *, notice=None):
    """Static/snapshot Components V2 Spark operational status card."""
    view = discord.ui.LayoutView(timeout=180)
    view.add_item(v2_container(
        *_spark_status_blocks(cfg, latest_digest, notice=notice),
        accent=SIGNAL_ORANGE if cfg['enabled'] else GRAPHITE,
    ))
    return view


def build_insights_view(insights_by_domain, uid, tab='knowledge', check_owner=None, *, back_cb=None):
    """Owner/admin Components V2 proactive intelligence viewer (Knowledge, Security, Community, Operations)."""
    tabs = (('knowledge', 'Znalosti'), ('security', 'Bezpečnost'), ('community', 'Komunita'), ('operations', 'Provoz'))
    if tab not in insights_by_domain:
        tab = 'knowledge'
    cur = insights_by_domain[tab]
    none = discord.AllowedMentions.none()
    view = discord.ui.LayoutView(timeout=240)
    findings_txt = '\n'.join(f'• {safe_text(x, 200)}' for x in cur['findings'][:6]) or 'Bez nálezů.'
    rec_txt = '\n'.join(f'• {safe_text(x, 200)}' for x in cur['recommendations'][:5]) or 'Bez doporučení.'

    btns = []
    for k, lbl in tabs:
        b = discord.ui.Button(label=lbl, style=discord.ButtonStyle.primary if k == tab else discord.ButtonStyle.secondary, disabled=(k == tab))

        async def _sw(ev, target=k):
            if ev.user.id != uid or (check_owner is not None and not check_owner(ev)):
                return await ev.response.send_message('Přehled není dostupný.', ephemeral=True)
            await ev.response.defer()
            nxt = build_insights_view(insights_by_domain, uid, tab=target, check_owner=check_owner, back_cb=back_cb)
            await ev.edit_original_response(view=nxt, allowed_mentions=none)
            view.stop()

        b.callback = _sw
        btns.append(b)
    if back_cb is not None:
        bk = discord.ui.Button(label='Zpět', style=discord.ButtonStyle.secondary)

        async def _bk(ev):
            if ev.user.id != uid or (check_owner is not None and not check_owner(ev)):
                return await ev.response.send_message('Přehled není dostupný.', ephemeral=True)
            view.stop()
            await back_cb(ev)

        bk.callback = _bk
        btns.append(bk)

    view.add_item(v2_container(
        v2_text(f"-# CYLAB  /  PROAKTIVNÍ ANALÝZA (POUZE ČTENÍ)\n## {safe_text(cur['title'], 120)}\n-# {safe_text(cur['summary_cs'], 240)}"),
        v2_sep(),
        v2_text(f'**Zjištění**\n{findings_txt}'),
        v2_sep(),
        v2_text(f'**Doporučené kroky**\n{rec_txt}'),
        v2_sep(),
        discord.ui.ActionRow(*btns),
        accent=DARK_ORANGE if tab == 'security' else SIGNAL_ORANGE if tab == 'knowledge' else GRAPHITE,
    ))
    return view


def build_weekly_digest_view(draft):
    """Components V2 layout for weekly/monthly editorial digest draft (concise + detailed variants)."""
    pts = '\n'.join(f'• {safe_text(h, 180)}' for h in draft.get('highlights', ()))
    prio = '\n'.join(f'• {safe_text(p, 160)}' for p in draft.get('priorities', ()))
    parts = [
        v2_text(f"-# CYLAB  /  {AI_LABEL} (KONCEPT — NEPUBLIKOVÁNO)\n## {safe_text(draft['title'], 120)}"),
        v2_sep(),
        v2_text(f"**Stručná varianta**\n{safe_text(draft.get('concise_cs') or draft['summary_cs'], 280)}"),
        v2_sep(),
        v2_text(f"**Podrobná varianta**\n{safe_text(draft['summary_cs'], 800)}\n\n{pts or 'Bez zvýrazněných položek.'}"),
    ]
    if prio:
        parts.extend((v2_sep(), v2_text(f'**Doporučené redakční priority**\n{prio}')))
    view = discord.ui.LayoutView(timeout=180)
    view.add_item(v2_container(*parts, accent=GRAPHITE))
    return view


def register(
    bot, guild, spark_service, observatory_store, respond, check_guild,
    actions=None, visible_channels_fn=None, *, sync_worker_fn=None, ops_context=None,
    owner_check_guild=None, allowed_actions_fn=None,
):
    """Register `/zeptat` (verified public knowledge Q&A) and owner-only `/spark` management commands."""
    none = discord.AllowedMentions.none()
    owner_guild_ok = owner_check_guild or check_guild

    def eligible(i):
        return check_guild(i) and not i.user.bot and not getattr(i.user, 'pending', False) and not i.user.is_timed_out()

    def is_owner(i):
        return owner_guild_ok(i) and not i.user.bot and not getattr(i.user,'pending',False) and not i.user.is_timed_out() and i.user.id == i.guild.owner_id

    def _collect_insights():
        ctx = ops_context or {}
        return {
            'knowledge': analyze_knowledge_maintenance(learning=spark_service.sources.get('learning'), knowledge=spark_service.sources.get('knowledge'), store=spark_service.store),
            'security': analyze_security_clusters(observatory_store=observatory_store, learning=spark_service.sources.get('learning'), store=spark_service.store),
            'community': analyze_community_gaps(intelligence=ctx.get('intelligence'), challenges=spark_service.sources.get('challenges'), events=spark_service.sources.get('events'), opportunities=spark_service.sources.get('opportunities'), store=spark_service.store),
            'operations': summarize_operational_health(health=ctx.get('health'), workers=ctx.get('workers'), spark_cfg=spark_service.effective_config(), store=spark_service.store),
        }

    def available_actions(i):
        if allowed_actions_fn is None:return set(actions or {})
        try:return set(allowed_actions_fn(i.guild,i.user))
        except Exception:return set()

    async def _run_qa(i, otazka):
        if not eligible(i):
            return await respond(i, 'Znalostní dotaz je dostupný ověřeným členům po dokončení vstupu.')
        if not i.response.is_done():
            await i.response.defer(ephemeral=True, thinking=True)
        vis_txt = ''
        if visible_channels_fn is not None:
            try:
                vis_txt = visible_channels_fn(i.guild, i.user)
            except Exception:
                vis_txt = ''
        allowed_acts = available_actions(i)
        try:
            ans = await spark_service.answer_question(
                i.user.id, otazka, visible_channels_text=vis_txt, allowed_actions=allowed_acts,
            )
        except ValueError as exc:
            return await i.followup.send(str(exc), ephemeral=True, allowed_mentions=none)
        if not eligible(i):return await respond(i,'Přístup se změnil.')
        view = build_qa_view(ans, i.user.id, actions=actions, check_access=eligible, ask_again_cb=open_ask_modal,check_action=lambda ev,act:act in available_actions(ev))
        await i.followup.send(view=view, ephemeral=True, allowed_mentions=none)

    class AskCylabModal(discord.ui.Modal, title='Zeptat se CYLAB'):
        otazka = discord.ui.TextInput(
            label='Dotaz nad veřejnými znalostmi a službami CYLAB',
            placeholder='Např.: Kde začít s Linuxem nebo jak funguje Community Desk?',
            style=discord.TextStyle.paragraph,
            min_length=3,
            max_length=400,
        )

        def __init__(self, uid):
            super().__init__(timeout=300)
            self.uid = uid

        async def on_submit(self, i):
            if i.user.id != self.uid or not eligible(i):
                return await respond(i, 'Znalostní dotaz není dostupný.')
            await _run_qa(i, str(self.otazka))

    async def open_ask_modal(i):
        if not eligible(i):
            return await respond(i, 'Znalostní dotaz je dostupný ověřeným členům po dokončení vstupu.')
        await i.response.send_modal(AskCylabModal(i.user.id))

    def build_spark_admin_view(uid, *, notice=None, confirm_enable=False):
        """Interactive owner-only Components V2 Spark Admin Centre."""
        cfg = spark_service.effective_config()
        latest_digest = spark_service.store.latest_digest()
        view = discord.ui.LayoutView(timeout=240)

        if confirm_enable:
            yes = discord.ui.Button(label='Potvrdit zapnutí Spark', style=discord.ButtonStyle.success)
            no = discord.ui.Button(label='Zrušit', style=discord.ButtonStyle.secondary)

            consumed=False
            async def _yes(ev):
                nonlocal consumed
                if ev.user.id != uid or not is_owner(ev):
                    return await respond(ev, 'Pouze vlastník serveru.')
                if consumed:return await respond(ev,'Toto potvrzení již bylo použito.')
                consumed=True
                await ev.response.defer()
                spark_service.store.update_settings(ev.user.id, enabled=True)
                if sync_worker_fn is not None:
                    await sync_worker_fn()
                await spark_service.refresh_broker_health(force=True)
                view.stop()
                msg = (
                    'Vlastnický přepínač Spark zapnut.'
                    if spark_service.effective_config()['env_enabled']
                    else 'Vlastnický přepínač uložen, ale nasazení má POLYGON_SPARK_ENABLED=0 (Spark zůstává vypnutý).'
                )
                await ev.edit_original_response(view=build_spark_admin_view(uid, notice=msg), allowed_mentions=none)

            async def _no(ev):
                nonlocal consumed
                if ev.user.id != uid or not is_owner(ev):
                    return await respond(ev, 'Pouze vlastník serveru.')
                if consumed:return await respond(ev,'Toto potvrzení již bylo použito.')
                consumed=True
                await ev.response.defer()
                await ev.edit_original_response(view=build_spark_admin_view(uid, notice='Zapnutí Spark zrušeno.'), allowed_mentions=none)
                view.stop()

            yes.callback = _yes
            no.callback = _no
            view.add_item(v2_container(
                v2_text(
                    '-# CYLAB  /  SPARK INTELLIGENCE  ·  POTVRZENÍ\n'
                    '## Zapnout Spark Intelligence?\n'
                    '-# Vyžaduje potvrzení vlastníka serveru.'
                ),
                v2_sep(),
                v2_text(
                    'Aktivuje vlastnický přepínač Spark a synchronizuje pracovní smyčku.\n'
                    'Pro reálnou inferenci musí být současně nastaveno `POLYGON_SPARK_ENABLED=1` '
                    'a dostupné API DGX Spark.'
                ),
                v2_sep(),
                discord.ui.ActionRow(yes, no),
                accent=SIGNAL_ORANGE,
            ))
            return view

        blocks = _spark_status_blocks(cfg, latest_digest, notice=notice)

        # Row 1: Primary operational actions
        ref_b = discord.ui.Button(label='Ověřit Spark', style=discord.ButtonStyle.secondary)
        tog_b = discord.ui.Button(
            label='Vypnout Spark' if cfg['db_enabled'] else 'Zapnout Spark',
            style=discord.ButtonStyle.danger if cfg['db_enabled'] else discord.ButtonStyle.success,
        )
        idx_b = discord.ui.Button(label='Synchronizovat index', style=discord.ButtonStyle.primary)
        ins_b = discord.ui.Button(label='Proaktivní analýza', style=discord.ButtonStyle.secondary)

        async def _ref(ev):
            if ev.user.id != uid or not is_owner(ev):
                return await respond(ev, 'Pouze vlastník serveru.')
            await ev.response.defer(ephemeral=True)
            res = await spark_service.refresh_broker_health(force=True)
            view.stop()
            await ev.edit_original_response(
                view=build_spark_admin_view(uid, notice=f"Stav Spark API: {res['state']} — {res['detail']}"),
                allowed_mentions=none,
            )

        async def _tog(ev):
            if ev.user.id != uid or not is_owner(ev):
                return await respond(ev, 'Pouze vlastník serveru.')
            await ev.response.defer()
            cur_db = spark_service.effective_config()['db_enabled']
            if cur_db:
                # Interaction already acknowledged before any state reads.
                spark_service.store.update_settings(ev.user.id, enabled=False)
                if sync_worker_fn is not None:
                    await sync_worker_fn()
                view.stop()
                await ev.edit_original_response(
                    view=build_spark_admin_view(uid, notice='Spark Intelligence vypnuto a worker zastaven.'),
                    allowed_mentions=none,
                )
            else:
                next_view=build_spark_admin_view(uid, confirm_enable=True)
                await ev.edit_original_response(view=next_view,allowed_mentions=none)
                view.stop()

        async def _idx(ev):
            if ev.user.id != uid or not is_owner(ev):
                return await respond(ev, 'Pouze vlastník serveru.')
            await ev.response.defer()
            stats = spark_service.sync_public_index()
            view.stop()
            await ev.edit_original_response(
                view=build_spark_admin_view(
                    uid,
                    notice=f"Veřejný index aktualizován: {stats['total']} záznamů (+{stats['added']}, ~{stats['updated']}, -{stats['removed']}).",
                ),
                allowed_mentions=none,
            )

        async def _ins(ev):
            if ev.user.id != uid or not is_owner(ev):
                return await respond(ev, 'Pouze vlastník serveru.')
            await ev.response.defer()
            view.stop()

            async def _back(bev):
                await bev.response.defer()
                await bev.edit_original_response(view=build_spark_admin_view(uid), allowed_mentions=none)

            await ev.edit_original_response(
                view=build_insights_view(_collect_insights(), uid, tab='knowledge', check_owner=is_owner, back_cb=_back),
                allowed_mentions=none,
            )

        ref_b.callback = _ref
        tog_b.callback = _tog
        idx_b.callback = _idx
        ins_b.callback = _ins

        # Row 2: Per-capability toggles
        mod_sel = discord.ui.Select(
            placeholder='Přepnout jednotlivý modul Spark…',
            options=[
                discord.SelectOption(
                    label=f"Redakční obohacení ({'ZAP → VYP' if cfg['editorial_enabled'] else 'VYP → ZAP'})",
                    value='editorial_enabled',
                    description='AI přehled pro Observatory a Security Radar',
                ),
                discord.SelectOption(
                    label=f"Znalostní dotazy /zeptat ({'ZAP → VYP' if cfg['qa_enabled'] else 'VYP → ZAP'})",
                    value='qa_enabled',
                    description='Odpovědi nad veřejným katalogem CYLAB',
                ),
                discord.SelectOption(
                    label=f"Úlohy na pozadí ({'ZAP → VYP' if cfg['background_enabled'] else 'VYP → ZAP'})",
                    value='background_enabled',
                    description='Automatické obohacení a postupné embeddingy',
                ),
            ],
        )

        async def _mod(ev):
            if ev.user.id != uid or not is_owner(ev):
                return await respond(ev, 'Pouze vlastník serveru.')
            key = mod_sel.values[0]
            if key not in ('editorial_enabled','qa_enabled','background_enabled'):return await respond(ev,'Neplatný modul.')
            await ev.response.defer()
            cur = spark_service.effective_config()[key]
            spark_service.store.update_settings(ev.user.id, **{key: not cur})
            if sync_worker_fn is not None:
                await sync_worker_fn()
            lbl = {'editorial_enabled': 'Redakční obohacení', 'qa_enabled': 'Znalostní dotazy', 'background_enabled': 'Úlohy na pozadí'}[key]
            view.stop()
            await ev.edit_original_response(
                view=build_spark_admin_view(uid, notice=f"{lbl}: {'ZAP' if not cur else 'VYP'}."),
                allowed_mentions=none,
            )

        mod_sel.callback = _mod

        blocks.extend((
            v2_sep(),
            discord.ui.ActionRow(ref_b, tog_b, idx_b, ins_b),
            discord.ui.ActionRow(mod_sel),
        ))
        view.add_item(v2_container(*blocks, accent=SIGNAL_ORANGE if cfg['enabled'] else GRAPHITE))
        return view

    async def open_spark_admin(i):
        if not is_owner(i):
            return await respond(i, 'Pouze vlastník serveru.')
        if not i.response.is_done():
            await i.response.defer(ephemeral=True, thinking=True)
        await spark_service.refresh_broker_health(force=True)
        view = build_spark_admin_view(i.user.id)
        await i.followup.send(view=view, ephemeral=True, allowed_mentions=none)

    @bot.tree.command(name='zeptat', description='Strukturovaný dotaz nad publikovanými znalostmi a službami CYLAB', guild=guild)
    @app_commands.describe(otazka='Tvůj dotaz k pravidlům, kurzům, výzvám, akcím nebo službám CYLAB')
    async def ask_cylab(i: discord.Interaction, otazka: str):
        await _run_qa(i, otazka)

    group = app_commands.Group(name='spark', description='Vlastník: správa Spark Intelligence (výchozí stav vypnuto)')

    @group.command(name='stav', description='Zobrazit provozní stav, dostupnost modelů DGX Spark a ovládání Spark')
    async def spark_status(i: discord.Interaction):
        await open_spark_admin(i)

    @group.command(name='rezim', description='Vlastník: zapnout nebo vypnout Spark Intelligence a synchronizovat worker')
    async def spark_mode(
        i: discord.Interaction,
        zapnuto: bool,
        potvrdit: bool = False,
        redakce: bool | None = None,
        dotazy: bool | None = None,
        pozadi: bool | None = None,
    ):
        if not is_owner(i):
            return await respond(i, 'Pouze vlastník serveru.')
        if not potvrdit:
            return await respond(
                i,
                f"Náhled změny Spark: **{'ZAPNOUT' if zapnuto else 'VYPNOUT'}**. "
                'Pro skutečné zapnutí musí být současně nastaveno `POLYGON_SPARK_ENABLED=1` a dostupné API DGX Spark. '
                'Pro uložení zopakuj příkaz s `potvrdit:True`.',
            )
        await i.response.defer(ephemeral=True,thinking=True)
        updates = {'enabled': zapnuto}
        if redakce is not None:
            updates['editorial_enabled'] = redakce
        if dotazy is not None:
            updates['qa_enabled'] = dotazy
        if pozadi is not None:
            updates['background_enabled'] = pozadi
        spark_service.store.update_settings(i.user.id, **updates)
        if sync_worker_fn is not None:
            await sync_worker_fn()
        view = build_spark_admin_view(i.user.id, notice=f"Nastavení Spark uloženo ({'ZAP' if zapnuto else 'VYP'}).")
        await i.followup.send(view=view, ephemeral=True, allowed_mentions=none)

    @group.command(name='index', description='Vlastník: aktualizovat lokální index publikovaného obsahu CYLAB')
    async def spark_index(i: discord.Interaction):
        if not is_owner(i):
            return await respond(i, 'Pouze vlastník serveru.')
        await i.response.defer(ephemeral=True,thinking=True)
        stats = spark_service.sync_public_index()
        await respond(
            i,
            f"Veřejný znalostní index CYLAB aktualizován: **{stats['total']}** záznamů "
            f"(+{stats['added']} nových, {stats['updated']} upravených, -{stats['removed']} odebraných).",
        )

    @group.command(name='obohaceni', description='Vlastník: zobrazit nebo vygenerovat AI přehled položky Observatory')
    async def spark_enrich(i: discord.Interaction, polozka_id: int, sluzba: str = 'security'):
        if not is_owner(i):
            return await respond(i, 'Pouze vlastník serveru.')
        if sluzba not in ('security', 'brief'):
            return await respond(i, 'Vyber službu `security` nebo `brief`.')
        await i.response.defer(ephemeral=True, thinking=True)
        recent = observatory_store.latest(sluzba, page=1, page_size=25)
        item = next((r for r in recent if int(r['id']) == int(polozka_id)), None)
        if item is None:
            return await i.followup.send('Položka nebyla v posledních záznamech Observatory nalezena.', ephemeral=True, allowed_mentions=none)
        try:
            enr = await spark_service.enrich_observatory_item(item, recent_items=recent)
        except Exception as exc:
            return await i.followup.send(f'AI přehled nebyl vytvořen: {safe_text(exc, 200)}', ephemeral=True, allowed_mentions=none)
        e = format_enriched_observatory_embed(item, enr)
        await i.followup.send(embed=e, ephemeral=True, allowed_mentions=none)

    @group.command(name='prehled', description='Vlastník: připravit stručný i podrobný koncept redakčního přehledu')
    async def spark_digest(i: discord.Interaction, sluzba: str = 'brief', obdobi: str = 'tyden'):
        if not is_owner(i):
            return await respond(i, 'Pouze vlastník serveru.')
        if sluzba not in ('security', 'brief'):
            return await respond(i, 'Vyber službu `security` nebo `brief`.')
        await i.response.defer(ephemeral=True, thinking=True)
        items = observatory_store.latest(sluzba, page=1, page_size=10)
        try:
            draft = await spark_service.prepare_editorial_digest(items, f'{sluzba}:{obdobi}')
        except Exception as exc:
            return await i.followup.send(f'Koncept přehledu nelze připravit: {safe_text(exc, 200)}', ephemeral=True, allowed_mentions=none)
        view = build_weekly_digest_view(draft)
        await i.followup.send(view=view, ephemeral=True, allowed_mentions=none)

    @group.command(name='prehledy', description='Vlastník: proaktivní přehled znalostí, bezpečnosti, komunity a provozu')
    async def spark_insights(i: discord.Interaction):
        if not is_owner(i):
            return await respond(i, 'Pouze vlastník serveru.')
        await i.response.defer(ephemeral=True,thinking=True)
        view = build_insights_view(_collect_insights(), i.user.id, tab='knowledge', check_owner=is_owner)
        await i.followup.send(view=view, ephemeral=True, allowed_mentions=none)

    group.open_ask_modal = open_ask_modal
    group.open_spark_admin = open_spark_admin
    bot.tree.add_command(group, guild=guild)
    return group
