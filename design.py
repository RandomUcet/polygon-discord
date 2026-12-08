"""Shared Polygon / CYLAB visual identity system (CYLAB Graphic Manual v1.0, 09.2026).

Colors follow the approved specification in assets/brand/CYLAB_barvy_a_pismo.json:
- Signal Orange (#E15C19): accent, active branch, featured action.
- Dark Orange (#AB400D): accessible orange accent, Security Radar, warnings.
- Graphite (#313131): institutional neutral surface and primary dark-mode tone.
- Secondary Slate (#6B6B66): secondary metadata, archive, neutral reference.
- Line Gray (#DCDCD6): subtle divider tone.

Existing managed message footers are preserved for safe in-place reconciliation.
"""
from pathlib import Path
import re
import discord

# Official CYLAB / Polygon brand palette (sRGB, Graphic Manual v1.0)
SIGNAL_ORANGE=0xE15C19
DARK_ORANGE=0xAB400D
GRAPHITE=0x313131
SLATE=0x6B6B66
LINE_GRAY=0xDCDCD6

# Semantic aliases (preserve existing module imports while unifying every embed)
GOLD=SIGNAL_ORANGE
TEAL=GRAPHITE
BLUE=GRAPHITE
VIOLET=SIGNAL_ORANGE
RED=DARK_ORANGE
PALETTE=frozenset((SIGNAL_ORANGE,DARK_ORANGE,GRAPHITE,SLATE,LINE_GRAY))

TONES={
    'accent':SIGNAL_ORANGE,
    'security':DARK_ORANGE,
    'alert':DARK_ORANGE,
    'neutral':GRAPHITE,
    'muted':SLATE,
}

BRAND_DIR=Path(__file__).resolve().parent/'assets'/'brand'
BRAND_FILES={
    'symbol':'CYLAB_symbol-Y_barevne.png',
    'avatar':'CYLAB_avatar_1080.png',
    'wordmark':'CYLAB_napis_inverzni.png',
    'full':'CYLAB_plna-sestava_inverzni.png',
}
SERVICE_ICONS={
    'safety':'services/safety.png',
    'desk':'services/desk.png',
    'directorate':'services/directorate.png',
    'news':'services/directorate.png',
    'learning':'services/learning.png',
    'observatory':'services/observatory.png',
    'brief':'services/observatory.png',
    'security':'services/security.png',
    'labaccess':'services/labaccess.png',
    'journal':'services/journal.png',
    'events':'services/events.png',
    'opportunities':'services/opportunities.png',
}
BANNERS={
    'welcome':'banners/welcome.png',
    'rules':'banners/rules.png',
    'directory':'banners/directory.png',
    'desk':'banners/desk.png',
    'learning':'banners/learning.png',
    'challenges':'banners/challenges.png',
    'knowledge':'banners/knowledge.png',
    'events':'banners/events.png',
    'opportunities':'banners/opportunities.png',
    'labaccess':'banners/labaccess.png',
    'ideas':'banners/ideas.png',
    'observatory':'banners/observatory.png',
}
SEPARATOR_FILE='separator.png'

SIGNATURE='Technologie patří všem.'

def footer(section):
    # Existing seed reconciliation relies on the exact historical footer format.
    return 'POLYGON  /  '+section+'  •  '+SIGNATURE

def embed(title,description='',color=GRAPHITE,section='COMMUNITY'):
    return discord.Embed(title=title,description=description or None,color=color).set_footer(text=footer(section))

def editorial_embed(title,description='',color=GRAPHITE,*,author=None,thumbnail=None,image=None,footer_text=None):
    """Restrained editorial embed without repetitive default footers."""
    e=discord.Embed(title=title or None,description=description or None,color=color)
    if author:e.set_author(name=author)
    if thumbnail:e.set_thumbnail(url=thumbnail)
    if image:e.set_image(url=image)
    if footer_text:e.set_footer(text=footer_text)
    return validate_embed(e)

def brand_asset_spec(variant='symbol'):
    """Resolve a brand variant to (Path, attachment_filename) without altering proportions."""
    if not variant:return None,None
    if variant in BRAND_FILES:
        rel=BRAND_FILES[variant];fname=rel
    elif variant=='separator':
        rel=SEPARATOR_FILE;fname='polygon_separator.png'
    elif variant.startswith('banner:'):
        key=variant[7:]
        rel=BANNERS.get(key)
        if not rel:return None,None
        fname=f'banner_{key}.png'
    elif variant.startswith('service:'):
        key=variant[8:]
        rel=SERVICE_ICONS.get(key)
        if not rel:return None,None
        fname=f'service_{key}.png'
    else:
        return None,None
    path=BRAND_DIR/rel
    if not path.is_file():return None,None
    return path,fname

def brand_attachment(variant='symbol'):
    """Return an approved brand PNG as (discord.File, attachment_url) without altering proportions."""
    path,fname=brand_asset_spec(variant)
    if not path or not fname:return None,None
    return discord.File(path,filename=fname),f'attachment://{fname}'

def service_icon_bytes(service):
    """Return PNG bytes for a service identity icon, falling back to the approved CYLAB avatar."""
    rel=SERVICE_ICONS.get(service)
    if rel:
        path=BRAND_DIR/rel
        if path.is_file():return path.read_bytes()
    return (BRAND_DIR/BRAND_FILES['avatar']).read_bytes()

# --- Discord Components V2 builders (discord.py 2.7+) ---

def v2_text(content):
    return discord.ui.TextDisplay(str(content)[:4000])

def v2_sep(visible=True,small=True):
    spacing=discord.SeparatorSpacing.small if small else discord.SeparatorSpacing.large
    return discord.ui.Separator(visible=visible,spacing=spacing)

def v2_section(content,accessory):
    return discord.ui.Section(v2_text(content),accessory=accessory)

def v2_banner(url,alt=None):
    return discord.ui.MediaGallery(discord.MediaGalleryItem(media=url,description=alt or None))

def v2_container(*items,accent=GRAPHITE):
    return discord.ui.Container(*items,accent_colour=discord.Color(accent))

def card(title,summary='',*,tone='neutral',section='COMMUNITY',fields=(),next_step=None,command_ids=None,thumbnail=None,image=None,author=None):
    """Compact, left-aligned institutional card following CYLAB Graphic Manual v1.0."""
    e=embed(title,summary,TONES.get(tone,GRAPHITE),section)
    if author:e.set_author(name=author)
    if thumbnail:e.set_thumbnail(url=thumbnail)
    if image:e.set_image(url=image)
    for item in fields:
        if len(item)==2:name,value=item;inline=False
        else:name,value,inline=item
        if value:
            e.add_field(name=str(name)[:256],value=command_links(str(value),command_ids or {})[:1024],inline=inline)
    if next_step:
        e.add_field(name='Další krok',value=command_links(str(next_step),command_ids or {})[:1024],inline=False)
    return validate_embed(e)

COMMAND=re.compile(r'\*\*/([a-z0-9_-]+(?: [a-z0-9_-]+){0,2})\*\*')
def command_index(commands):
    """Use only the actual command registrations returned by guild sync."""
    result={}
    def walk(root,path,options):
        for opt in options:
            if opt.type==discord.AppCommandOptionType.subcommand:
                result[path+' '+opt.name]=root.id
            elif opt.type==discord.AppCommandOptionType.subcommand_group:
                walk(root,path+' '+opt.name,opt.options)
    for root in commands:
        if root.type!=discord.AppCommandType.chat_input:continue
        nested=any(o.type in (discord.AppCommandOptionType.subcommand,discord.AppCommandOptionType.subcommand_group) for o in root.options)
        if nested:walk(root,root.name,root.options)
        else:result[root.name]=root.id
    return result

def command_links(copy,index):
    """Render clickable Discord command mentions only for known synced paths."""
    def replace(m):
        name=m.group(1);cid=index.get(name)
        return f'</{name}:{cid}>' if type(cid) is int and cid>0 else m.group(0)
    return COMMAND.sub(replace,copy)

def validate_embed(e):
    """Offline validation for authored panels, not silent truncation of user input."""
    if len(e)>6000 or len(e.fields)>25:raise ValueError('Embed exceeds Discord total limits')
    if len(e.title or '')>256 or len(e.description or '')>4096:raise ValueError('Embed heading exceeds Discord limits')
    if len(e.footer.text or '')>2048 or len(e.author.name or '')>256:raise ValueError('Embed identity exceeds Discord limits')
    for field in e.fields:
        if not 1<=len(field.name)<=256 or not 1<=len(field.value)<=1024:raise ValueError('Embed field exceeds Discord limits')
    return e


# Startup results are observations, not live service availability.
PANEL_NAMES={
    'desk':'Community Desk',
    'welcome':'Vstupní panel',
    'rules':'Pravidla komunity',
    'directory':'Rozcestník',
    'ideas':'Komunitní návrhy',
    'events':'Kalendář akcí',
    'challenges':'Výzvy a studijní trasy',
    'knowledge':'Znalostní báze',
    'opportunities':'Příležitosti',
    'labaccess':'Open Lab',
}
CORE_PANELS=('desk','welcome','ideas','events','challenges')
SEMANTIC_STATES={'ok':'● Aktivní','warn':'▲ Vyžaduje pozornost','err':'✕ Nedostupné','off':'○ Vypnuto'}

def safe_text(value,limit=1000):
    """Sanitize user-supplied text for safe Discord display without mentions or broken formatting."""
    return discord.utils.escape_mentions(discord.utils.escape_markdown(str(value),ignore_links=False)).replace('<','‹').replace('>','›')[:limit]

def status_badge(kind,label=None):
    base=SEMANTIC_STATES.get(kind,SEMANTIC_STATES['off'])
    return f'{base} · {label}' if label else base

def empty_embed(title,detail,action=None,color=SLATE,section='COMMUNITY',command_ids=None):
    e=embed(title,detail,color,section)
    if action:
        e.add_field(name='Další krok',value=command_links(action,command_ids or {}),inline=False)
    return validate_embed(e)

def error_embed(title,detail,next_step=None,section='SYSTEM / NOTICE',command_ids=None):
    e=embed(title,detail,DARK_ORANGE,section)
    if next_step:
        e.add_field(name='Co můžeš udělat',value=command_links(next_step,command_ids or {}),inline=False)
    return validate_embed(e)

PANEL_STATES={
    'updated':'Připojeno při inicializaci',
    'already-current':'Aktivní a ověřeno',
    'created':'Vytvořeno při inicializaci',
    'custom-components-preserved':'Vlastní ovládání zachováno',
    'not-configured':'Čeká na inicializaci',
    'entry-pending':'Rozpracováno; ověř přes /system panel-pripojit',
    'entry-tag-required':'Fórum vyžaduje štítek; uprav nastavení fóra',
    'state-mismatch':'Nesouhlasí instalační mapa',
    'channel-unavailable':'Kanál nebyl dostupný',
    'unmanaged-message':'Vlastní zpráva zachována',
    'unmanaged-thread':'Vlastní příspěvek zachován',
    'archived-or-locked':'Příspěvek archivován nebo uzamčen',
    'unavailable':'Inicializaci nelze ověřit',
    'timeout':'Kontrola překročila časový limit',
}
def panel_lines(results,keys=None):
    show=keys or tuple(k for k in PANEL_NAMES if k in results or k in CORE_PANELS)
    return '\n'.join(f"**{PANEL_NAMES[key]}** — {PANEL_STATES.get(results.get(key),'Dosud neověřeno')}" for key in show if key in PANEL_NAMES)
def panels_complete(results):
    return all(results.get(key) in ('updated','already-current','created') for key in CORE_PANELS)
