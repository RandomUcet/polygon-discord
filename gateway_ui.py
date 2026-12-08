"""Owner-only cached infrastructure report; no interactive network destinations."""
import asyncio
import discord
from design import BLUE,validate_embed
from gateway import LABELS,ADAPTER_BOUNDARIES
STATES={'configuration':'Neplatná konfigurace','disabled':'Nepřipojeno','pending':'Čeká na první kontrolu','stale':'Neaktuální výsledek','unavailable':'Odpověď nelze ověřit','ok':'Kontrola OK','down':'Závislost nedostupná','degraded':'Omezený provoz','degraded_untimestamped':'Omezený provoz · odpověď bez časového razítka','optional_degraded':'Jádro dostupné · volitelná služba nedostupná','verified':'Vydání ověřeno'}
TRANSLATE={'up':'dostupné','down':'nedostupné','connected':'připojena','disconnected':'odpojena'}

def register(bot,guild,service,embed,respond,check_guild):
    group=bot.tree.get_command('system',guild=guild)
    if not group:raise RuntimeError('Control Centre unavailable')
    none=discord.AllowedMentions.none()
    async def verify_owner(i):
        if not check_guild(i) or not bot.installed or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():
            return False
        if not i.response.is_done():await i.response.defer(ephemeral=True,thinking=True)
        try:
            fresh=await asyncio.wait_for(bot.fetch_guild(i.guild.id),timeout=10)
            m=await asyncio.wait_for(i.guild.fetch_member(i.user.id),timeout=10)
        except (discord.HTTPException,asyncio.TimeoutError):return False
        return fresh.id==guild.id and fresh.owner_id==i.guild.owner_id and m.id==i.user.id and m.id==fresh.owner_id and not m.bot and not m.pending and not m.is_timed_out()
    def build_embed():
        e=embed('Polygon | Infrastructure Gateway','Pouze ověřená metadata existujících API. Kontroly každých pět minut; výsledek starší 15 minut je neaktuální. Žádné odhady kapacity, VM ani zátěže.',BLUE,'OPERATIONS / INFRASTRUCTURE')
        for key,r in service.report().items():
            lines=[STATES[r.state]]
            if r.checked:lines.append(f'Kontrola <t:{r.checked}:R>')
            if r.source_timestamp is not None:lines.append(f'Čas zdroje <t:{r.source_timestamp}:R>')
            if r.last_verified and r.last_verified!=r.checked:lines.append(f'Poslední ověřená odpověď <t:{r.last_verified}:R>')
            for k,v in r.detail:lines.append(f'{k}: '+(f'<t:{v}:D>' if isinstance(v,int) else TRANSLATE.get(v,v)))
            e.add_field(name=LABELS[key],value='\n'.join(lines),inline=False)
        boundary_lines=[f"**{b['name']}** — {b['detail']}" for b in ADAPTER_BOUNDARIES.values()]
        boundary_lines.append('Stav těchto služeb nelze určit.')
        e.add_field(name='Další integrace',value='\n'.join(boundary_lines),inline=False)
        e.add_field(name='Rozsah',value='Zdraví API není důkazem funkčnosti celé laboratoře. Verze vydání na GitHubu nemusí být nasazenou verzí. Nepřipojené služby nejsou výpadek.',inline=False)
        return validate_embed(e)
    def panel_view(uid):
        v=discord.ui.View(timeout=180)
        if any(ep.url for ep in getattr(service,'endpoints',{}).values()):
            btn=discord.ui.Button(label='Obnovit kontrolu',style=discord.ButtonStyle.secondary)
            async def refresh_cb(j):
                if j.user.id!=uid or not await verify_owner(j):return await respond(j,'Oprávnění již není dostupné.')
                if hasattr(service,'refresh_now') and not await service.refresh_now():
                    return await respond(j,'Obnovení bylo spuštěno nedávno. Další ruční kontrola je možná za 60 sekund.')
                await j.followup.send(embed=build_embed(),view=panel_view(uid),ephemeral=True,allowed_mentions=none)
            btn.callback=refresh_cb;v.add_item(btn)
        return v if v.children else None
    @group.command(name='infrastruktura',description='Vlastník: ověřené provozní informace a vydání CYRIS')
    async def infrastructure(i:discord.Interaction):
        if not check_guild(i) or not bot.installed or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():
            return await respond(i,'Přehled je dostupný pouze vlastníkovi serveru.')
        if not await verify_owner(i):return await respond(i,'Oprávnění nelze ověřit.')
        v=panel_view(i.user.id)
        kw=dict(embed=build_embed(),ephemeral=True,allowed_mentions=none)
        if v is not None:kw['view']=v
        await i.followup.send(**kw)
    return group
