"""Shared runtime presentation tokens. Existing managed message identity is immutable."""
import re
import discord

GOLD=0xE6C57C
TEAL=0x83B9AA
BLUE=0x92B6DA
VIOLET=0xC2AFE8
RED=0xE18484
PALETTE=frozenset((GOLD,TEAL,BLUE,VIOLET,RED))
SIGNATURE='Technologie patří všem.'
def footer(section):
    # Existing seed reconciliation relies on the exact historical footer.
    return 'POLYGON  /  '+section+'  •  '+SIGNATURE

def embed(title,description,color=GOLD,section='COMMUNITY'):
    return discord.Embed(title=title,description=description,color=color).set_footer(text=footer(section))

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
PANEL_NAMES={'desk':'Community Desk','welcome':'Vstupní panel','ideas':'Komunitní návrhy','events':'Kalendář akcí','challenges':'Výzvy'}
SEMANTIC_STATES={'ok':'🟢 Aktivní','warn':'🟡 Vyžaduje pozornost','err':'🔴 Nedostupné','off':'⚪ Vypnuto'}

def safe_text(value,limit=1000):
    """Sanitize user-supplied text for safe Discord display without mentions or broken formatting."""
    return discord.utils.escape_mentions(discord.utils.escape_markdown(str(value),ignore_links=False)).replace('<','‹').replace('>','›')[:limit]

def status_badge(kind,label=None):
    base=SEMANTIC_STATES.get(kind,SEMANTIC_STATES['off'])
    return f'{base} · {label}' if label else base

def empty_embed(title,detail,action=None,color=TEAL,section='COMMUNITY',command_ids=None):
    e=embed(title,detail,color,section)
    if action:
        e.add_field(name='Další krok',value=command_links(action,command_ids or {}),inline=False)
    return validate_embed(e)

def error_embed(title,detail,next_step=None,section='SYSTEM / NOTICE',command_ids=None):
    e=embed(title,detail,RED,section)
    if next_step:
        e.add_field(name='Co můžeš udělat',value=command_links(next_step,command_ids or {}),inline=False)
    return validate_embed(e)
PANEL_STATES={
    'updated':'Připojeno při inicializaci',
    'already-current':'Ovládání již bylo připojeno',
    'created':'Vytvořeno při inicializaci',
    'custom-components-preserved':'Vlastní ovládání zachováno',
    'not-configured':'Čeká na prvotní konfiguraci',
    'entry-pending':'Rozpracováno; ověř zprávu a použij /system panel-pripojit',
    'entry-tag-required':'Fórum vyžaduje štítek; nejprve uprav nastavení fóra',
    'state-mismatch':'Nesouhlasí instalační mapa',
    'channel-unavailable':'Kanál nebyl dostupný',
    'unmanaged-message':'Neznámá nebo upravená zpráva zachována',
    'unmanaged-thread':'Neznámý příspěvek zachován',
    'archived-or-locked':'Příspěvek archivován nebo uzamčen',
    'unavailable':'Inicializaci nelze ověřit',
    'timeout':'Kontrola překročila časový limit',
}
def panel_lines(results):
    return '\n'.join(f"**{label}** — {PANEL_STATES.get(results.get(key),'Dosud neověřeno')}" for key,label in PANEL_NAMES.items())
def panels_complete(results):
    return all(results.get(key) in ('updated','already-current','created') for key in PANEL_NAMES)
