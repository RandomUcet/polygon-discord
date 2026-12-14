"""Polished Discord Components V2 Community Directory for CYLAB 3.0.1.

- Explains the purpose of every retained primary public channel (17 channels + Community Desk).
- Uses real Discord <#id> channel mentions and strictly hides inaccessible or private/internal channels.
- Clearly separates Komunita, Vzdělávání, Laboratoř, Příležitosti a podpora.
- Preserves official CYLAB links (@sposdk_cylab, SPOŠ, CzechCybertron) and CYLAB visual identity.
"""
import discord
from discord import app_commands
from core import MODERATION_STAFF
from opportunities_access import opportunities_visible
from design import SIGNAL_ORANGE, GRAPHITE, DARK_ORANGE, safe_text, v2_container, v2_text, v2_sep, v2_section
from topology_migration import PRIVATE_KEYS, PRIVATE_RUNTIME_KEYS

OFFICIAL_LINKS = (
    '[Instagram · @sposdk_cylab](https://www.instagram.com/sposdk_cylab/) · '
    '[Web SPOŠ](https://sposdk.cz/) · '
    '[CzechCybertron](https://www.czechcybertron.cz/)'
)

# Canonical descriptions of every retained public channel (never includes PRIVATE_KEYS or archived channels).
DIRECTORY_SECTIONS = {
    'community': (
        'Komunita a vstup',
        'Vstupní orientace, pravidla, každodenní diskuse a hlasové místnosti.',
        SIGNAL_ORANGE,
        (
            ('welcome', 'Vstupní panel, první kroky a výběr dobrovolných zájmových rolí.'),
            ('rules', 'Pravidla komunity, bezpečnost laboratoře a právo na odvolání.'),
            ('directory', 'Tento přehled kanálů a rozcestník všech služeb CYLAB.'),
            ('news', 'Oficiální oznámení CYLAB a důležité provozní změny.'),
            ('general', 'Hlavní komunitní diskuse, představování a každodenní témata (návrhy přes /napady).'),
            ('help', 'Technická poradna — fórum pro konkrétní otázky (jeden problém na vlákno).'),
            ('suggestions', 'Komunitní návrhy na zlepšení CYLAB a hlasování členů.'),
            ('lobby', 'Hlavní hlasová místnost a vstupní bod pro Dynamic Voice.'),
        ),
    ),
    'education': (
        'Vzdělávání a zpravodajství',
        'Bezplatné kurzy, praktické úlohy, znalostní báze a ověřené zdroje.',
        GRAPHITE,
        (
            ('archive', 'Znalostní báze — české průvodce k Linuxu, sítím, bezpečnosti, Gitu a kariéře.'),
            ('challenges', 'Challenge Engine — praktické úlohy v izolovaném prostředí se zpětnou vazbou týmu.'),
            ('brief', 'CYLAB Observatory — ověřený technologický výběr z původních zdrojů.'),
            ('security', 'CYLAB Security Radar — bezpečnostní upozornění, dopad a obranná doporučení.'),
        ),
    ),
    'lab': (
        'Projekty a laboratoř',
        'Sdílený vývoj, ukázky tvorby, CzechCybertron a technický deník.',
        SIGNAL_ORANGE,
        (
            ('projects', 'Fórum projektů — hledání týmu, ukázky (Showcase), vývoj, Lab Journal a CzechCybertron.'),
            ('journal', 'Lab Journal — veřejný technický deník infrastruktury, experimentů a poučení.'),
            ('labaccess', 'Open Lab — pravidla a žádosti o izolované výukové prostředí CYLAB.'),
        ),
    ),
    'network': (
        'Příležitosti, akce a podpora',
        'Soutěže, studentské programy, bezplatné workshopy a soukromá podpora.',
        DARK_ORANGE,
        (
            ('opportunities', 'Ověřené soutěže, CTF, studentské programy, slevy a školní spolupráce.'),
            ('events', 'Kalendář bezplatných workshopů, přednášek a soukromá registrace.'),
            ('panel', 'Community Desk — soukromý ticket pro pomoc, bezpečnost, spolupráci a laboratoř.'),
        ),
    ),
}

TAB_LABELS = (
    ('overview', 'Přehled'),
    ('community', 'Komunita'),
    ('education', 'Vzdělávání'),
    ('lab', 'Laboratoř'),
    ('network', 'Podpora a akce'),
)


def _lab_is_open(lab_enabled):
    if lab_enabled is None:
        return True
    return bool(lab_enabled() if callable(lab_enabled) else lab_enabled)


def visible_public_channels(guild, member, channels_map, state_map, *, lab_enabled=True):
    """Return {key: channel} containing ONLY retained public channels the member can actually view.

    Strictly excludes PRIVATE_KEYS, PRIVATE_RUNTIME_KEYS, paused Open Lab (`labaccess` when
    `not lab_enabled`), and any channel without view_channel permission.
    """
    forbidden_ids = {
        channels_map[k] for k in PRIVATE_KEYS if k in channels_map
    } | {
        state_map[k] for k in PRIVATE_RUNTIME_KEYS if k in state_map
    }
    allowed_keys = {k for _, _, _, items in DIRECTORY_SECTIONS.values() for k, _ in items}
    if not _lab_is_open(lab_enabled):
        allowed_keys.discard('labaccess')
    result = {}
    for key in allowed_keys:
        cid = state_map.get('panel') if key == 'panel' else channels_map.get(key)
        if not cid or cid in forbidden_ids:
            continue
        ch = guild.get_channel(cid)
        ch_type = getattr(ch, 'type', None)
        if ch is None or ch_type not in (discord.ChannelType.text, discord.ChannelType.news, discord.ChannelType.forum, discord.ChannelType.voice):
            continue
        if getattr(getattr(ch, 'guild', None), 'id', None) != guild.id:
            continue
        if not ch.permissions_for(member).view_channel:
            continue
        result[key] = ch
    return result


def build_directory_view(guild, member, channels_map, state_map, actions=None, tab='overview', check_access=None, lab_enabled=True):
    """Build a Discord Components V2 LayoutView for the interactive CYLAB community directory."""
    actions = actions or {}
    uid = member.id
    none = discord.AllowedMentions.none()
    lab_open = _lab_is_open(lab_enabled)
    vis = visible_public_channels(guild, member, channels_map, state_map, lab_enabled=lab_open)

    opp_visible = opportunities_visible(guild, member, channels_map, vis)

    if tab != 'overview' and tab not in DIRECTORY_SECTIONS:
        tab = 'overview'

    view = discord.ui.LayoutView(timeout=300)

    def _allowed(ev):
        if ev.user.id != uid:
            return False
        if check_access is not None:
            return bool(check_access(ev))
        return ev.guild is not None and ev.guild.id == guild.id and not ev.user.bot and not ev.user.pending

    items = []
    if tab == 'overview':
        accent = SIGNAL_ORANGE
        items.append(v2_text(
            '-# CYLAB  /  ROZCESTNÍK\n'
            '## Mapa kanálů CYLAB\n'
            '-# Zobrazují se pouze veřejné kanály dostupné tvému účtu. Vyber sekci níže pro podrobný popis.'
        ))
        items.append(v2_sep())
        for sec_key, (sec_title, sec_sub, _, entries) in DIRECTORY_SECTIONS.items():
            mentions = [vis[k].mention for k, _ in entries if k in vis]
            if not mentions:
                continue
            block = f'**{sec_title}**\n' + ' · '.join(mentions) + f'\n-# {sec_sub}'
            action_btn = None
            if sec_key == 'education' and actions.get('learning'):
                action_btn = discord.ui.Button(label='Kurzy', style=discord.ButtonStyle.primary)
                async def _go_learn(ev, fn=actions['learning']):
                    if not _allowed(ev): return await ev.response.send_message('Rozcestník není dostupný.', ephemeral=True)
                    await fn(ev)
                action_btn.callback = _go_learn
            elif sec_key == 'lab' and actions.get('challenges'):
                action_btn = discord.ui.Button(label='Výzvy', style=discord.ButtonStyle.secondary)
                async def _go_ch(ev, fn=actions['challenges']):
                    if not _allowed(ev): return await ev.response.send_message('Rozcestník není dostupný.', ephemeral=True)
                    await fn(ev)
                action_btn.callback = _go_ch
            elif sec_key == 'network' and actions.get('opportunities') and opp_visible:
                action_btn = discord.ui.Button(label='Příležitosti', style=discord.ButtonStyle.secondary)
                async def _go_opp(ev, fn=actions['opportunities']):
                    if not _allowed(ev): return await ev.response.send_message('Rozcestník není dostupný.', ephemeral=True)
                    await fn(ev)
                action_btn.callback = _go_opp
            elif sec_key == 'community' and actions.get('navigator'):
                action_btn = discord.ui.Button(label='Můj CYLAB', style=discord.ButtonStyle.secondary)
                async def _go_nav(ev, fn=actions['navigator']):
                    if not _allowed(ev): return await ev.response.send_message('Rozcestník není dostupný.', ephemeral=True)
                    await fn(ev)
                action_btn.callback = _go_nav

            if action_btn is not None:
                items.append(v2_section(block, action_btn))
            else:
                items.append(v2_text(block))
        if len(items) == 2:
            items.append(v2_text('Aktuálně nemáš přístup k žádným veřejným kanálům. Dokonči vstup a pravidla nebo kontaktuj tým.'))
        items.append(v2_sep())
        if actions.get('ask'):
            ask_b = discord.ui.Button(label='Zeptat se CYLAB', style=discord.ButtonStyle.secondary)
            async def _go_ask(ev, fn=actions['ask']):
                if not _allowed(ev): return await ev.response.send_message('Rozcestník není dostupný.', ephemeral=True)
                await fn(ev)
            ask_b.callback = _go_ask
            items.append(v2_section(f'**Sleduj CYLAB**\n{OFFICIAL_LINKS}', ask_b))
        else:
            items.append(v2_text(f'**Sleduj CYLAB**\n{OFFICIAL_LINKS}'))
    else:
        sec_title, sec_sub, accent, entries = DIRECTORY_SECTIONS[tab]
        items.append(v2_text(f'-# CYLAB  /  ROZCESTNÍK\n## {sec_title}\n-# {sec_sub}'))
        items.append(v2_sep())
        lines = [f'{vis[k].mention} — {desc}' for k, desc in entries if k in vis]
        if lines:
            items.append(v2_text('\n\n'.join(lines)))
        else:
            items.append(v2_text('V této sekci nyní nemáš žádný dostupný veřejný kanál.'))
        if tab == 'network':
            items.append(v2_sep())
            items.append(v2_text(f'**Sleduj CYLAB**\n{OFFICIAL_LINKS}'))

        # Contextual direct action buttons for the selected section
        quick = []
        if tab == 'education':
            for lbl, key, sty in (('CYLAB Learning', 'learning', discord.ButtonStyle.primary), ('Security Radar', 'radar', discord.ButtonStyle.secondary), ('Zeptat se CYLAB', 'ask', discord.ButtonStyle.secondary)):
                if actions.get(key):
                    b = discord.ui.Button(label=lbl, style=sty)
                    async def _cb(ev, fn=actions[key]):
                        if not _allowed(ev): return await ev.response.send_message('Rozcestník není dostupný.', ephemeral=True)
                        await fn(ev)
                    b.callback = _cb; quick.append(b)
        elif tab == 'lab':
            lab_actions = [('Praktické výzvy', 'challenges', discord.ButtonStyle.primary)]
            if lab_open:
                lab_actions.append(('Žádost o Open Lab', 'lab', discord.ButtonStyle.secondary))
            for lbl, key, sty in lab_actions:
                if actions.get(key):
                    b = discord.ui.Button(label=lbl, style=sty)
                    async def _cb(ev, fn=actions[key]):
                        if not _allowed(ev): return await ev.response.send_message('Rozcestník není dostupný.', ephemeral=True)
                        await fn(ev)
                    b.callback = _cb; quick.append(b)
        elif tab == 'network':
            for lbl, key, sty in (('Příležitosti', 'opportunities', discord.ButtonStyle.primary), ('Otevřít ticket', 'ticket', discord.ButtonStyle.secondary)):
                if actions.get(key) and (key != 'opportunities' or opp_visible):
                    b = discord.ui.Button(label=lbl, style=sty)
                    async def _cb(ev, fn=actions[key]):
                        if not _allowed(ev): return await ev.response.send_message('Rozcestník není dostupný.', ephemeral=True)
                        await fn(ev)
                    b.callback = _cb; quick.append(b)
        if quick:
            items.append(v2_sep())
            items.append(discord.ui.ActionRow(*quick))

    items.append(v2_sep())
    tab_buttons = []
    for t_key, t_label in TAB_LABELS:
        b = discord.ui.Button(
            label=t_label,
            style=discord.ButtonStyle.primary if t_key == tab else discord.ButtonStyle.secondary,
            disabled=(t_key == tab),
        )
        async def _switch(ev, target_tab=t_key):
            if not _allowed(ev):
                return await ev.response.send_message('Rozcestník není dostupný.', ephemeral=True)
            view.stop()
            nxt = build_directory_view(ev.guild, ev.user, channels_map, state_map, actions, tab=target_tab, check_access=check_access, lab_enabled=lab_enabled)
            await ev.response.edit_message(view=nxt, allowed_mentions=none)
        b.callback = _switch
        tab_buttons.append(b)
    items.append(discord.ui.ActionRow(*tab_buttons))

    view.add_item(v2_container(*items, accent=accent))
    return view


def build_command_reference_view(guild, member, roles_map, actions=None, tab='member', check_access=None, lab_enabled=True):
    """Compact Components V2 command reference tailored strictly to member / moderator / owner role."""
    actions = actions or {}
    uid = member.id
    none = discord.AllowedMentions.none()
    role_ids = {r.id for r in getattr(member, 'roles', ())}
    is_owner = getattr(guild, 'owner_id', None) == uid
    mod_ids = {roles_map[k] for k in MODERATION_STAFF if k in roles_map}
    is_mod = is_owner or bool(role_ids & mod_ids)
    lab_open = _lab_is_open(lab_enabled)

    tabs = [('member', 'Člen')]
    if is_mod:
        tabs.append(('mod', 'Moderace'))
    if is_owner:
        tabs.append(('owner', 'Vlastník'))
    allowed_tabs = {k for k, _ in tabs}
    if tab not in allowed_tabs:
        tab = 'member'

    view = discord.ui.LayoutView(timeout=300)

    def _allowed(ev):
        if ev.user.id != uid:
            return False
        if check_access is not None:
            return bool(check_access(ev))
        return ev.guild is not None and ev.guild.id == guild.id and not ev.user.bot and not ev.user.pending

    items = []
    if tab == 'member':
        accent = SIGNAL_ORANGE
        items.append(v2_text(
            '-# CYLAB  /  NÁPOVĚDA\n'
            '## Přehled pro členy\n'
            '-# Většinu služeb ovládáš tlačítky v panelech bez nutnosti pamatovat si příkazy.'
        ))
        items.append(v2_sep())
        lab_line = '\n**/vyzvy lab** — žádost o izolované výukové prostředí Open Lab' if lab_open else ''
        items.append(v2_text(
            '**Orientace a profil**\n'
            '**/rozcestnik** — interaktivní mapa tobě dostupných kanálů\n'
            '**/cylab** — osobní přehled kurzů, výzev a aktualit\n'
            '**/zeptat** — strukturovaný dotaz nad veřejnými znalostmi CYLAB\n'
            '**/zacni** · **/role** · **/profil** — první kroky a dobrovolné zájmové role\n\n'
            '**Vzdělávání a praxe**\n'
            '**/uceni katalog** · **/uceni cesty** · **/uceni doporuceni** — kurzy a certifikace\n'
            '**/vyzvy trasy** · **/vyzvy pokrok** — praktické výzvy a trénink'
            + lab_line + '\n'
            '**/znalosti hledat** — české návody a průvodce\n\n'
            '**Komunita a podpora**\n'
            '**/observatory novinky** — technologické aktuality a Security Radar\n'
            '**/akce prehled** · **/akce prilezitosti** — workshopy, soutěže a CTF\n'
            '**/ticket** · **/desk moje** — soukromá pomoc, bezpečnost či spolupráce\n'
            '**/moderace moje** · **/moderace odvolani** — vlastní evidence a právo na odvolání'
        ))
    elif tab == 'mod':
        accent = DARK_ORANGE
        items.append(v2_text(
            '-# CYLAB  /  MODERACE\n'
            '## Moderace a provozní fronty\n'
            '-# Všechny zásahy vyžadují čerstvá oprávnění, důvod a potvrzení.'
        ))
        items.append(v2_sep())
        items.append(v2_text(
            '**Rychlé moderátorské zásahy**\n'
            '**/moderace centrum** — souhrn fronty případů a odvolání\n'
            '**/moderace warn** · **/moderace mute** · **/moderace kick** · **/moderace ban**\n'
            '**/moderace fronta** · **/moderace detail** · **/moderace historie**\n'
            'Kontextové menu na člena: **Moderace člena** *(pouze čtení)*\n\n'
            '**Ochrana a podpora**\n'
            '**/guard fronta** · **/guard pravidla** — incidenty a pravidla ochrany\n'
            '**/ticket-fronta** · **/desk prehled** — fronta Community Desku\n'
            '**/prehledy moderace** — pracovní přehled moderace a odvolání'
        ))
    else:
        accent = GRAPHITE
        items.append(v2_text(
            '-# CYLAB  /  SPRÁVA\n'
            '## Nástroje vlastníka a administrace\n'
            '-# Běžnou správu řeš v interaktivním Centru řízení místo desítek jednotlivých příkazů.'
        ))
        items.append(v2_sep())
        items.append(v2_text(
            '**Centrum řízení**\n'
            '**/system centrum** — jednotné nastavení služeb, panelů, katalogů a diagnostiky\n'
            '**/system kontrola** · **/system opravneni** · **/system audit**\n\n'
            '**Organizace a provozní režimy**\n'
            '**/jmenovat** — potvrzené přiřazení organizační role podle mapovaného ID\n'
            '**/vyzvy lab-rezim** — zapnutí nebo pozastavení žádostí Open Lab\n'
            '**/redakcni-fronta** · **/redakcni-overit** — schvalování a rekonciliace redakce\n'
            '**/guard pravidla** · **/system retence** · **/voice diagnostika**'
        ))

    if len(tabs) > 1:
        items.append(v2_sep())
        btns = []
        for t_key, t_lbl in tabs:
            b = discord.ui.Button(
                label=t_lbl,
                style=discord.ButtonStyle.primary if t_key == tab else discord.ButtonStyle.secondary,
                disabled=(t_key == tab),
            )
            async def _sw(ev, target_tab=t_key):
                if not _allowed(ev):
                    return await ev.response.send_message('Nápověda není dostupná.', ephemeral=True)
                view.stop()
                nxt = build_command_reference_view(ev.guild, ev.user, roles_map, actions, tab=target_tab, check_access=check_access, lab_enabled=lab_enabled)
                await ev.response.edit_message(view=nxt, allowed_mentions=none)
            b.callback = _sw
            btns.append(b)
        items.append(discord.ui.ActionRow(*btns))

    view.add_item(v2_container(*items, accent=accent))
    return view


def register_moderation_context_menu(bot, guild, roles_map, moderation_store, respond, check_guild):
    """Register strictly read-only user context menu delegating sanctions to ChatGPT's /moderace commands."""
    none = discord.AllowedMentions.none()
    staff_ids = {roles_map[k] for k in MODERATION_STAFF if k in roles_map}

    def can_review(i):
        if not check_guild(i) or i.user.bot or getattr(i.user, 'pending', False) or getattr(i.user, 'is_timed_out', lambda: False)():
            return False
        if i.user.id == i.guild.owner_id:
            return True
        return bool(staff_ids & {r.id for r in i.user.roles}) and i.user.guild_permissions.moderate_members

    async def verify_fresh(i):
        if not can_review(i):
            return False
        if not (hasattr(i.guild, 'fetch_member') and hasattr(i.guild, 'fetch_roles')):
            return True
        try:
            m = await i.guild.fetch_member(i.user.id)
            if m.id != i.user.id or m.bot or m.pending or m.is_timed_out():
                return False
            if m.id == i.guild.owner_id:
                return True
            raw = getattr(m, '_roles', None)
            if raw is None:
                return False
            rs = {r.id: r for r in await i.guild.fetch_roles()}
            if not ({i.guild.id} | set(raw)) <= rs.keys() or not (staff_ids & set(raw)):
                return False
            bits = rs[i.guild.id].permissions.value
            for rid in raw:
                bits |= rs[rid].permissions.value
            p = discord.Permissions(bits)
            return p.moderate_members or p.administrator
        except (discord.HTTPException, ValueError, TypeError, AttributeError):
            return False

    @bot.tree.context_menu(name='Moderace · přehled člena', guild=guild)
    async def member_mod_overview(i: discord.Interaction, member: discord.Member):
        if not await verify_fresh(i):
            return await respond(i, 'Tento přehled je dostupný pouze pověřeným moderátorům.')
        rows = moderation_store.history(member.id)[:5]
        view = discord.ui.LayoutView(timeout=180)
        if rows:
            lines = [
                f"**#{r['id']}** · {r['kind']} ({r['status']}) — {safe_text(r['reason'], 120)} · <t:{r['created']}:d>"
                for r in rows
            ]
            history_txt = '\n'.join(lines)
        else:
            history_txt = 'Bez evidovaných moderátorských záznamů.'
        view.add_item(v2_container(
            v2_text(f'-# CYLAB  /  MODERACE (POUZE ČTENÍ)\n## {safe_text(member.display_name, 80)}\n-# ID: `{member.id}` · Počet záznamů: {len(rows)}'),
            v2_sep(),
            v2_text(history_txt),
            v2_sep(),
            v2_text(
                '**Navazující akce (vždy s čerstvým ověřením a potvrzením):**\n'
                '`/moderace warn` · `/moderace mute` · `/moderace kick` · `/moderace ban` · `/moderace centrum`'
            ),
            accent=DARK_ORANGE,
        ))
        await i.response.send_message(view=view, ephemeral=True, allowed_mentions=none)

    return member_mod_overview


def register(bot, guild, channels_map, state_map, respond, check_guild, actions=None, *, lab_enabled=None, roles_map=None):
    """Register interactive Components V2 /rozcestnik command and return opener callbacks."""
    none = discord.AllowedMentions.none()

    def eligible(i):
        return check_guild(i) and not i.user.bot and not i.user.pending

    async def open_directory(i, tab='overview'):
        if not eligible(i):
            return await respond(i, 'Rozcestník je dostupný členům po dokončení vstupu.')
        view = build_directory_view(i.guild, i.user, channels_map, state_map, actions, tab=tab, check_access=eligible, lab_enabled=lab_enabled)
        await i.response.send_message(view=view, ephemeral=True, allowed_mentions=none)

    async def open_help(i, tab='member'):
        if not eligible(i):
            return await respond(i, 'Nápověda je dostupná členům po dokončení vstupu.')
        view = build_command_reference_view(i.guild, i.user, roles_map or {}, actions, tab=tab, check_access=eligible, lab_enabled=lab_enabled)
        await i.response.send_message(view=view, ephemeral=True, allowed_mentions=none)

    @bot.tree.command(name='rozcestnik', description='Interaktivní mapa kanálů a služeb CYLAB', guild=guild)
    async def directory_cmd(i: discord.Interaction):
        await open_directory(i, 'overview')

    open_directory.open_help = open_help
    return open_directory
