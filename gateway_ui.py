"""Owner-only cached infrastructure report; no interactive network destinations."""
import discord
from gateway import LABELS
STATES={'configuration':'Neplatná konfigurace','disabled':'Nepřipojeno','pending':'Čeká na první kontrolu','stale':'Neaktuální výsledek','unavailable':'Odpověď nelze ověřit','ok':'Kontrola OK','down':'Závislost nedostupná','degraded':'Omezený provoz','optional_degraded':'Jádro dostupné · volitelná služba nedostupná','verified':'Vydání ověřeno'}
TRANSLATE={'up':'dostupné','down':'nedostupné','connected':'připojena','disconnected':'odpojena'}

def register(bot,guild,service,embed,respond,check_guild):
    group=bot.tree.get_command('system',guild=guild)
    if not group:raise RuntimeError('Control Centre unavailable')
    @group.command(name='infrastruktura',description='Vlastník: ověřené provozní informace a vydání CYRIS')
    async def infrastructure(i:discord.Interaction):
        if not check_guild(i) or not bot.installed or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():
            return await respond(i,'Přehled je dostupný pouze vlastníkovi serveru.')
        await i.response.defer(ephemeral=True,thinking=True)
        try:m=await i.guild.fetch_member(i.user.id)
        except discord.HTTPException:return await respond(i,'Oprávnění nelze ověřit.')
        if m.id!=i.guild.owner_id or m.bot or m.pending or m.is_timed_out():return await respond(i,'Oprávnění již není dostupné.')
        e=embed('Polygon | Infrastructure Gateway','Pouze ověřená metadata existujících API. Kontroly každých pět minut; výsledek starší 15 minut je neaktuální. Žádné odhady kapacity, VM ani zátěže.',0x92B6DA,'OPERATIONS / INFRASTRUCTURE')
        for key,r in service.report().items():
            lines=[STATES[r.state]]
            if r.checked:lines.append(f'Kontrola <t:{r.checked}:R>')
            if r.last_verified and r.last_verified!=r.checked:lines.append(f'Poslední ověřená odpověď <t:{r.last_verified}:R>')
            for k,v in r.detail:lines.append(f'{k}: '+(f'<t:{v}:D>' if isinstance(v,int) else TRANSLATE.get(v,v)))
            e.add_field(name=LABELS[key],value='\n'.join(lines),inline=False)
        e.add_field(name='Další integrace',value='CYLAB / CloudStack — bez ověřeného adaptéru.\nCzechCybertron / akce — bez ověřeného adaptéru.\nStav těchto služeb nelze určit.',inline=False)
        e.add_field(name='Rozsah',value='Zdraví API není důkazem funkčnosti celé laboratoře. Verze vydání na GitHubu nemusí být nasazenou verzí. Nepřipojené služby nejsou výpadek.',inline=False)
        await i.followup.send(embed=e,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
    return group
