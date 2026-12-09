"""Read-only, native Components V2 operational status. Panel identity is not service health."""
import math
import discord
from design import PANEL_NAMES,PANEL_STATES,v2_container,v2_text,v2_sep,GRAPHITE,DARK_ORANGE

OK=frozenset(('updated','already-current','created'))
HEALTH={'Operational':'V provozu','Degraded':'Omezený provoz','Maintenance':'Údržba','Offline':'Offline'}

def status_layout(*,version,ready,latency,installed,health,results,checked_at,
                  lab_enabled,verification_enabled,gate_enabled,observatory_enabled,
                  members=None,online=None):
    keys=tuple(PANEL_NAMES)
    good=sum(results.get(k) in OK for k in keys)
    gateway=('Připojeno · '+str(round(latency*1000))+' ms') if ready and math.isfinite(latency) else 'Neověřeno'
    items=[v2_text('-# CYLAB / PROVOZ\n## Stav služeb\n**'+HEALTH.get(health,'Dosud neověřeno')+'** · '+version),
           v2_text('**Discord:** '+gateway+'\n**Inicializace:** '+('Dokončena' if installed else 'Nedokončena')),
           v2_sep(),v2_text(f'**Panely · {good}/{len(keys)} ověřeno při poslední kontrole**')]
    for group in (keys[:5],keys[5:]):
        if group:items.append(v2_text('\n'.join(
            ('✓' if results.get(k) in OK else '○')+' '+PANEL_NAMES[k]+' — '+PANEL_STATES.get(results.get(k),'Dosud neověřeno')
            for k in group)))
    items.append(v2_text('-# '+(f'Kontrola <t:{int(checked_at.timestamp())}:R>' if checked_at else 'Kontrola dosud neprovedena')+' · neověřuje každé tlačítko.'))
    items.extend([v2_sep(),v2_text('**Režim služeb**\n'
        'Open Lab — '+('Povoleno konfigurací' if lab_enabled else 'Pozastaveno')+'\n'
        'Ověřovací panel — '+('Zapnuto' if verification_enabled else 'Vypnuto')+'\n'
        'Příkazová brána — '+('Zapnuto' if gate_enabled else 'Vypnuto')+'\n'
        'Observatory — '+('Sběr povolen' if observatory_enabled else 'Vypnuto'))])
    items.append(v2_text('-# Členové / online (odhad Discordu): '+str(members if members is not None else '—')+' / '+str(online if online is not None else '—')+' · nejde o stav laboratorní infrastruktury.'))
    view=discord.ui.LayoutView(timeout=180)
    view.add_item(v2_container(*items,accent=GRAPHITE if installed and ready and good==len(keys) and health=='Operational' else DARK_ORANGE))
    return view
