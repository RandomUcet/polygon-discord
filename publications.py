"""CYLAB Public Publication & Editorial Design System.

Provides distinct, purpose-built Discord publication compositions aligned with
CYLAB Graphic Manual v1.0 (#E15C19 Signal Orange, #AB400D Dark Orange,
#313131 Graphite, #6B6B66 Slate) while preserving webhook identity,
deterministic delivery reconciliation and strict Discord payload limits.

Render versions for editorial delivery reconciliation:
- v1 (legacy): original CYLAB/POLYGON embed with 'Zdroj / další informace'
- v2 (previous): uniform embed with IDENTITIES[key] and 'Původní zdroj'/'Další informace'
- v3 (current): distinct per-service CYLAB editorial compositions
"""
from datetime import datetime, timezone
import re
from urllib.parse import urlsplit
import discord

from core import PUBLISH
from design import (
    DARK_ORANGE,
    GRAPHITE,
    SIGNAL_ORANGE,
    SLATE,
    safe_text,
    v2_container,
    v2_sep,
    v2_text,
    validate_embed,
)
from experience import EDITORIAL
from identity import IDENTITIES, PUBLISHER_NAMES

INSTAGRAM_URL = 'https://www.instagram.com/sposdk_cylab/'
RENDER_VERSION = 3

# Editorial rubric kickers and source field labels — each publication type has
# its own distinct voice, accent semantics and source framing.
EDITORIAL_STYLE = {
    'news': {
        'kicker': 'OFICIÁLNÍ OZNÁMENÍ · CYLAB',
        'source_label': 'Podrobnosti a dokumentace',
        'color': SIGNAL_ORANGE,
    },
    'brief': {
        'kicker': 'REDAKČNÍ PŘEHLED · TECHNOLOGIE',
        'source_label': 'Původní zdroj',
        'color': GRAPHITE,
    },
    'security': {
        'kicker': 'BEZPEČNOSTNÍ UPOZORNĚNÍ · OBRANNÝ KONTEXT',
        'source_label': 'Primární zdroj a doporučení',
        'color': DARK_ORANGE,
    },
    'journal': {
        'kicker': 'TECHNICKÝ ZÁZNAM · VÝZKUM A INFRASTRUKTURA',
        'source_label': 'Dokumentace / repozitář',
        'color': GRAPHITE,
    },
    'events': {
        'kicker': 'KOMUNITNÍ AKCE CYLAB · ZDARMA',
        'source_label': 'Registrace a informace',
        'color': SIGNAL_ORANGE,
    },
    'labaccess': {
        'kicker': 'OTEVŘENÁ LABORATOŘ · PROVOZ A PODMÍNKY',
        'source_label': 'Podmínky a dokumentace',
        'color': GRAPHITE,
    },
}

_CTRL_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')


def clean_prose(value, limit):
    """Strip unsafe control characters and trim overlong text without breaking author markdown."""
    text = _CTRL_RE.sub('', str(value or '')).replace('\r\n', '\n').replace('\r', '\n').strip()
    if len(text) <= limit:
        return text
    if limit <= 1:
        return text[:limit]
    return text[: limit - 1].rstrip() + '…'


def clean_headline(value, limit=256):
    """Single-line safe headline for Discord embed titles."""
    text = re.sub(r'\s+', ' ', _CTRL_RE.sub('', str(value or ''))).strip()
    text = discord.utils.escape_mentions(text)
    if not text:
        return 'Bez názvu'
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + '…'


def source_host(url):
    """Extract readable hostname from a verified HTTPS URL."""
    try:
        host = (urlsplit(str(url or '').strip()).hostname or '').lower()
    except ValueError:
        return ''
    if host.startswith('www.'):
        host = host[4:]
    return host


def format_source_link(url, label=None):
    """Format a verified HTTPS source as a clean clickable markdown reference."""
    raw = str(url or '').strip()
    if not raw:
        return ''
    host = source_host(raw)
    if label:
        text = safe_text(label, 90)
        if host and host not in text.lower():
            text = f'{text} ({host})'
    else:
        text = host or 'otevřít zdroj'
    # Escape brackets/parens inside markdown link labels defensively.
    text = text.replace('[', '(').replace(']', ')')
    return f'[{text}]({raw})'


def _czech_date(iso_date):
    """Format YYYY-MM-DD as Czech dd.mm.yyyy when valid, else return input."""
    raw = str(iso_date or '').strip()
    try:
        d = datetime.strptime(raw, '%Y-%m-%d')
        return d.strftime('%d.%m.%Y')
    except ValueError:
        return raw


def _bounded_description(prefix, body, suffix='', limit=4096):
    parts = [p for p in (prefix, suffix) if p]
    overhead = sum(len(p) for p in parts) + (2 * len(parts))
    avail = max(1, limit - overhead)
    body_clean = clean_prose(body, avail)
    chunks = []
    if prefix:
        chunks.append(prefix)
    if body_clean:
        chunks.append(body_clean)
    if suffix:
        chunks.append(suffix)
    return '\n\n'.join(chunks)[:limit]


# ---------------------------------------------------------------------------
# 1. Curated Editorial Publications (v3 current + v2/v1 historical renderers)
# ---------------------------------------------------------------------------

def render_article_embed(key, title, text, source='', *, timestamp=None):
    """Render a curated CYLAB editorial publication (v3) with service-specific hierarchy.

    Deterministic for any given (key, title, text, source) so editorial_delivery
    reconciliation can positively verify delivered messages.
    """
    if key not in EDITORIAL_STYLE:
        raise ValueError(f'Neznámá redakční služba: {key}')
    style = EDITORIAL_STYLE[key]
    headline = clean_headline(title, 256)
    src = str(source or '').strip()
    desc = _bounded_description(f"-# {style['kicker']}", text)
    e = discord.Embed(
        title=headline,
        description=desc,
        color=style['color'],
        timestamp=timestamp or discord.utils.utcnow(),
    )
    e.set_author(name=IDENTITIES[key])
    if src:
        link = format_source_link(src)
        if key == 'brief':
            val = f'{link} · redakční shrnutí CYLAB'
        elif key == 'security':
            val = f'{link}\n-# Ověř přesné verze, záplaty a dopad přímo v originálním oznámení.'
        else:
            val = link
        e.add_field(name=style['source_label'], value=val[:1024], inline=False)
    if key == 'events':
        e.add_field(
            name='Účast a kalendář',
            value=f'Přihlášení a aktuální kapacitu najdeš v **/akce prehled** · [Instagram @sposdk_cylab]({INSTAGRAM_URL})',
            inline=False,
        )
    return validate_embed(e)


def render_article_embed_v2(key, title, text, source='', *, timestamp=None):
    """Previous v2 uniform editorial embed — retained for historical receipt reconciliation."""
    _, color, _ = PUBLISH[key]
    e = discord.Embed(
        title=str(title),
        description=str(text),
        color=color,
        timestamp=timestamp or discord.utils.utcnow(),
    )
    e.set_author(name=IDENTITIES[key])
    if source:
        e.add_field(
            name='Původní zdroj' if key in ('brief', 'security') else 'Další informace',
            value=str(source),
            inline=False,
        )
    return e


def render_article_embed_v1(key, title, text, source='', *, timestamp=None):
    """Legacy v1 editorial embed — retained for historical receipt reconciliation."""
    from design import embed as base_embed

    _, color, _ = PUBLISH[key]
    legacy_names = {
        'news': 'Bulletin',
        'brief': 'Polygon Brief',
        'security': 'Security Radar',
        'journal': 'Lab Journal',
        'events': 'Polygon Events',
        'labaccess': 'Open Lab',
    }
    label = legacy_names.get(key, EDITORIAL[key][0])
    e = base_embed(str(title), str(text), color, label.upper())
    e.set_author(name='CYLAB / ' + label)
    e.timestamp = timestamp or discord.utils.utcnow()
    if source:
        e.add_field(name='Zdroj / další informace', value=str(source), inline=False)
    return e


def article_reconciliation_candidates(key, title, text, source=''):
    """Return ordered list of embed formats accepted during positive receipt reconciliation."""
    return [
        render_article_embed(key, title, text, source),
        render_article_embed_v2(key, title, text, source),
        render_article_embed_v1(key, title, text, source),
    ]


# ---------------------------------------------------------------------------
# 2. Observatory (Tech News) & Security Radar (Automated Publications)
# ---------------------------------------------------------------------------

def render_observatory_item(row, source_label):
    """Magazine-style technology news brief — clean single-column reader layout."""
    title = clean_headline(safe_text(row.get('title') or 'Technologická novinka', 200), 256)
    url = str(row.get('url') or '').strip()
    published = int(row.get('published') or 0)
    summary = safe_text(row.get('summary') or '', 700).strip()
    host = source_host(url) or safe_text(source_label, 60)

    kicker = f'-# Technologický výběr · <t:{published}:D>' if published else '-# Technologický výběr'
    link_line = f'[{safe_text(source_label, 80)} — otevřít celý článek ({host})]({url})' if url else safe_text(source_label, 80)
    body = summary or 'Původní článek neobsahuje krátký výtah — otevři originál níže.'
    desc = _bounded_description(kicker, body, link_line, limit=3800)

    e = discord.Embed(
        title=title,
        url=url or None,
        description=desc,
        color=GRAPHITE,
    )
    e.set_author(name=f'CYLAB | Observatory · {safe_text(source_label, 80)}')
    e.set_footer(text='Automatický výběr z ověřeného zdroje · úplný kontext v originálu')
    return validate_embed(e)


def render_security_radar_item(row, source_label, *, category_labels, severity_labels, tech_labels):
    """Structured defensive security advisory — factual, source-grounded, never fabricated."""
    title = clean_headline(safe_text(row.get('title') or 'Bezpečnostní oznámení', 200), 256)
    url = str(row.get('url') or '').strip()
    published = int(row.get('published') or 0)
    summary = safe_text(row.get('summary') or '', 650).strip()

    raw_cat = row.get('category')
    category = category_labels.get(raw_cat, 'Bezpečnostní informace')
    raw_sev = row.get('severity')
    severity = severity_labels.get(raw_sev, 'Neuvedeno zdrojem')
    if not raw_sev or raw_sev not in severity_labels:
        severity = 'Neuvedeno zdrojem'

    meta_line = f'-# {category} · {safe_text(source_label, 80)}'
    if published:
        meta_line += f' · <t:{published}:D>'
    quote_body = (
        '\n'.join('> ' + line for line in summary.splitlines()[:8])
        if summary
        else 'Originální oznámení neobsahuje textový výtah. Zkontroluj dopad a záplaty přímo u zdroje.'
    )
    desc = _bounded_description(meta_line, quote_body, limit=3200)

    e = discord.Embed(
        title=title,
        url=url or None,
        description=desc,
        color=DARK_ORANGE,
    )
    e.set_author(name='CYLAB | Security Radar')
    e.add_field(name='Kategorie', value=category[:1024], inline=True)
    e.add_field(name='Závažnost podle zdroje', value=severity[:1024], inline=True)
    techs = [tech_labels[t] for t in (row.get('technologies') or '').split(',') if t in tech_labels]
    if techs:
        e.add_field(name='Dotčené oblasti', value=', '.join(techs)[:1024], inline=False)
    src_val = (
        f'{format_source_link(url, source_label)} · <t:{published}:D>'
        if url and published
        else (format_source_link(url, source_label) if url else safe_text(source_label, 120))
    )
    e.add_field(name='Zdroj', value=src_val[:1024], inline=False)
    e.set_footer(text='Obranný přehled · ověř konkrétní verze a záplaty u vydavatele')
    return validate_embed(e)


def render_daily_digest(today, items, source_names):
    """Numbered editorial index for the daily Observatory digest."""
    if not items:
        return None
    header = '-# Denní automatický index vybraných technických článků z ověřených zdrojů.'
    entries = []
    for idx, r in enumerate(items, 1):
        src = safe_text(source_names.get(r['feed'], r['feed']), 60)
        title = safe_text(r.get('title') or 'Článek', 120)
        url = str(r.get('url') or '').strip()
        pub = int(r.get('published') or 0)
        date_part = f' · <t:{pub}:d>' if pub else ''
        entry = f'`{idx:02}`  **[{title}]({url})**\n-# {src}{date_part}' if url else f'`{idx:02}`  **{title}**\n-# {src}{date_part}'
        candidate = header + '\n\n' + '\n\n'.join(entries + [entry])
        if len(candidate) > 3850:
            break
        entries.append(entry)
    if not entries:
        return None
    e = discord.Embed(
        title=f'Technologický přehled · {_czech_date(today)}',
        description=header + '\n\n' + '\n\n'.join(entries),
        color=GRAPHITE,
    )
    e.set_author(name='CYLAB | Observatory · Denní přehled')
    e.set_footer(text=f'{today} UTC · Položky: {len(entries)} · automatický výběr')
    return validate_embed(e)


# ---------------------------------------------------------------------------
# 3. Community Events & Educational Opportunities Cards
# ---------------------------------------------------------------------------

def render_event_embed(row, *, kind_label, status_label, counts, own_registration, now=None):
    """Structured CYLAB Events card with clear timing, capacity and registration state."""
    ts_now = datetime.now(timezone.utc).timestamp() if now is None else now
    effective_status = (
        'Registrace uzavřena · probíhá / skončila'
        if row['status'] == 'open' and row['starts'] <= ts_now
        else status_label
    )
    body = safe_text(row.get('body') or '', 1800)
    desc = (
        f"-# {effective_status} · Zdarma\n"
        f"**Termín:** <t:{row['starts']}:F> – <t:{row['ends']}:t>\n\n"
        f"{body}"
    )
    e = discord.Embed(
        title=f"#{row['id']} · {clean_headline(safe_text(row.get('title') or '', 190), 200)}",
        description=desc[:4096],
        color=SIGNAL_ORANGE if row['status'] == 'open' else SLATE,
    )
    e.set_author(name=f'CYLAB | Events · {kind_label}')
    e.add_field(name='Místo a forma', value=safe_text(row.get('place') or 'Upřesní pořadatel', 300), inline=True)
    cap_txt = f"**{counts['confirmed']}/{row['capacity']}** obsazeno"
    if counts.get('waiting'):
        cap_txt += f" · čeká {counts['waiting']}"
    e.add_field(name='Kapacita', value=cap_txt, inline=True)
    reg_txt = (
        'Akce byla zrušena; registrace již neplatí.'
        if row['status'] == 'cancelled'
        else {
            'confirmed': '● Rezervované místo',
            'waiting': '▲ Na čekací listině',
            None: '○ Nepřihlášen/a',
        }[own_registration]
    )
    e.add_field(name='Tvoje registrace', value=reg_txt, inline=False)
    if row.get('note'):
        e.add_field(name='Poznámka pořadatele', value=safe_text(row['note'], 900), inline=False)
    e.set_footer(text=f"CYLAB  /  COMMUNITY EVENTS  •  Bezplatná komunitní akce")
    return validate_embed(e)


def render_opportunity_embed(row, *, kind_label, status_label=None, staff=False):
    """Editorial opportunity card (staff review and non-public detail)."""
    when = (
        'Průběžný / pravidelný program (ověř termín u pořadatele)'
        if row.get('ongoing')
        else f"<t:{row['starts']}:D> · uzávěrka <t:{row['deadline']}:D>"
    )
    host = source_host(row.get('url') or '')
    desc = (
        f"-# {kind_label} · {safe_text(row.get('organizer') or '', 120)}\n\n"
        f"{safe_text(row.get('body') or '', 1400)}"
    )
    e = discord.Embed(
        title=f"#{row['id']} · {clean_headline(safe_text(row.get('title') or '', 190), 200)}",
        url=row.get('url') or None,
        description=desc[:4096],
        color=SIGNAL_ORANGE if row.get('status') == 'published' else GRAPHITE,
    )
    e.set_author(name='CYLAB | Příležitosti')
    e.add_field(name='Místo / forma', value=safe_text(row.get('location') or 'Upřesní pořadatel', 140), inline=True)
    e.add_field(name='Cena / podmínky', value=safe_text(row.get('cost') or 'Neuvedeno; ověř u pořadatele', 100), inline=True)
    e.add_field(name='Pro koho', value=safe_text(row.get('eligibility') or 'Upřesní pořadatel', 160), inline=False)
    e.add_field(name='Termín a odkaz', value=f"{when}\n{format_source_link(row.get('url') or '', host or 'Oficiální stránka')}"[:1024], inline=False)
    if staff and status_label:
        e.add_field(name='Redakční stav', value=status_label, inline=True)
        if row.get('note'):
            e.add_field(name='Poznámka', value=safe_text(row['note'], 900), inline=False)
    e.set_footer(text='Registrace a podmínky se vždy řídí původním pořadatelem')
    return validate_embed(e)


# ---------------------------------------------------------------------------
# 4. Editorial Workflow Briefings & Components V2 Queue
# ---------------------------------------------------------------------------

PUBLISHER_MODE_LABELS = {
    'Evidováno': 'evidovaná vlastní identita (ověření při doručení)',
    'Vyžaduje ověření': '⚠ vydavatel čeká na ověření — doručení bude pozastaveno',
    'Zprávy bota': 'zpráva aplikace CYLAB (výchozí identita)',
}

STATUS_MARKS = {
    'pending': '○',
    'approved': '●',
    'sending': '▲',
    'published': '●',
    'rejected': '✕',
    'blocked': '▲',
    'withdrawn': '○',
}


def editorial_briefing(
    *,
    stage,
    service,
    channel_mention,
    publisher_status,
    title,
    body,
    source='',
    article=None,
    status_label=None,
    guild_id=None,
    reviewer_id=None,
    delay_minutes=None,
    approve=None,
):
    """Build a crisp, actionable Czech briefing header shown above the exact public preview embed.

    Answers every operator question before or after publication:
    what will be published, which publisher identity, where it goes,
    whether notifications are sent, completeness/approval state, and outcome.
    """
    identity = IDENTITIES[service]
    pub_mode = PUBLISHER_MODE_LABELS.get(publisher_status, publisher_status or 'zpráva aplikace CYLAB')
    src_state = (
        f'HTTPS odkaz ({source_host(source) or "odkaz"}); obsah ověřuje redaktor'
        if source
        else ('chybí povinný zdroj' if service in ('brief', 'security') else 'bez externího odkazu (volitelné)')
    )
    lines = [f'**{stage}**']
    lines.append(f'Vydavatel: **{identity}** — {pub_mode}')
    lines.append(f'Cílový kanál: {channel_mention} · Notifikace: **bez zmínek rolí ani @everyone**')
    lines.append(f'Úplnost: nadpis {len(title.strip())}/200 · text {len(body.strip())}/3500 · zdroj: {src_state}')

    if article is not None:
        st = article['status']
        st_lbl = status_label or st
        mark = STATUS_MARKS.get(st, '○')
        lines.append(f"Stav: {mark} **{st_lbl}** · koncept `#{article['id']}` · revize **{article['revision']}** · autor <@{article['author']}>")
        if article.get('reviewer'):
            lines.append(f"Posoudil/a: <@{article['reviewer']}>")
        if article.get('publish_at') and st in ('approved', 'sending'):
            lines.append(f"Plánovaná publikace: <t:{article['publish_at']}:F>")
        if article.get('message_id') and article.get('channel_id') and guild_id:
            lines.append(f"Publikovaná zpráva: https://discord.com/channels/{guild_id}/{article['channel_id']}/{article['message_id']}")
        if article.get('reason'):
            lines.append(f"Poznámka / důvod: {safe_text(article['reason'], 300)}")
        if st == 'blocked':
            lines.append(
                '▲ **Neověřené doručení — automatické opakování je vypnuto.** '
                'Vlastník musí nejprve zkontrolovat cílový kanál: '
                f"pokud zpráva existuje, zaeviduj ji přes `/redakcni-overit cislo:{article['id']} zprava:<ID>`; "
                f"pokud v kanálu není, uzavři blokaci přes `/redakcni-overit cislo:{article['id']} neodeslano:true potvrdit:true`."
            )
    if approve is True:
        timing = f'odklad +{delay_minutes} min od potvrzení' if delay_minutes else 'v nejbližším dostupném publikačním cyklu'
        lines.append(f'Rozhodnutí: **schválit k publikaci** ({timing}).')
        if reviewer_id and article and str(reviewer_id) != article['author']:
            lines.append('Nezávislá kontrola: autor a recenzent jsou rozdílní.')
    elif approve is False:
        lines.append('Rozhodnutí: **vrátit autorovi k přepracování** — článek nebude zveřejněn.')

    return '\n'.join(lines)[:1950]


def editorial_queue_layout(rows, *, own, status_labels, select_control=None):
    """Native Components V2 editorial queue for /redakcni-fronta and /moje-clanky."""
    view = discord.ui.LayoutView(timeout=300)
    kicker = 'CYLAB  /  REDAKCE  ·  MOJE ČLÁNKY' if own else 'CYLAB  /  REDAKCE  ·  FRONTA KE SCHVÁLENÍ'
    heading = 'Moje redakční koncepty' if own else 'Fronta k nezávislému schválení'
    blocked_n = sum(1 for r in rows if r['status'] == 'blocked')
    subtitle = (
        f'Zobrazeno konceptů: {len(rows)}' + (f' · ▲ blokováno: {blocked_n}' if blocked_n else '')
        if rows
        else 'V této frontě momentálně nic nečeká.'
    )

    items = [v2_text(f'-# {kicker}\n## {heading}\n-# {subtitle}'), v2_sep()]
    if rows:
        lines = []
        for r in rows[:15]:
            mark = STATUS_MARKS.get(r['status'], '○')
            svc = PUBLISHER_NAMES.get(r['service'], r['service'])
            st = status_labels.get(r['status'], r['status'])
            lines.append(
                f"{mark} **`#{r['id']}`** · {safe_text(r.get('title') or 'Bez názvu', 90)}\n"
                f"-# {svc} · revize {r['revision']} · {st}"
            )
        items.append(v2_text('\n\n'.join(lines)))
    else:
        empty_hint = (
            'Nový článek připravíš přes `/redakce` (s náhledem před předáním ke schválení).'
            if own
            else 'Žádné koncepty nečekají na posouzení. Nové podněty najdeš v `/observatory fronta` nebo připrav článek přes `/redakce`.'
        )
        items.append(v2_text(empty_hint))

    if select_control is not None:
        items.extend((v2_sep(), discord.ui.ActionRow(select_control)))

    accent = DARK_ORANGE if blocked_n else (GRAPHITE if own else SIGNAL_ORANGE)
    view.add_item(v2_container(*items, accent=accent))
    return view
