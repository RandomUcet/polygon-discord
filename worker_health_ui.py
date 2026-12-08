"""Owner-only diagnostics with explicit limits."""
import discord
from discord import app_commands

LABELS={'digest':'Automatické souhrny','retention':'Retence auditu','audit':'Audit Centre','stats':'Statistiky Discordu','gateway':'Infrastructure Gateway','voice':'Dynamic Voice',
        'editorial':'Redakční doručování','observatory':'Observatory','notifications':'Upozornění akcí'}
STATES={'disabled':'Vypnuto konfigurací','stopped':'Smyčka neběží','pending':'Čeká na první cyklus',
        'running':'Probíhá cyklus','completed':'Cyklus dokončen','failed':'Chyba cyklu',
        'interrupted':'Cyklus přerušen','stale':'Neaktuální průběh'}

def register(bot,guild,health,workers,embed,respond,check_guild):
    group=bot.tree.get_command('system',guild=guild)
    if group is None:raise RuntimeError('Control Centre unavailable')
    @group.command(name='sluzby',description='Vlastník: stav automatických pracovních smyček')
    async def services(i:discord.Interaction):
        if not check_guild(i) or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():
            return await respond(i,'Přehled je dostupný pouze vlastníkovi serveru.')
        await i.response.defer(ephemeral=True,thinking=True)
        try:m=await i.guild.fetch_member(i.user.id)
        except discord.HTTPException:return await respond(i,'Oprávnění nelze ověřit.')
        if m.id!=i.guild.owner_id or m.bot or m.pending or m.is_timed_out():return await respond(i,'Oprávnění již není dostupné.')
        e=embed('Polygon | Stav pracovních smyček','Dokončený cyklus neznamená úspěch každé dílčí operace. Podrobnosti jsou v diagnostice jednotlivých modulů. Údaje se obnovují po restartu.',0xE6C57C,'OPERATIONS / WORKERS')
        rows=health.report({k:w.is_running() for k,w in workers.items()})
        for key,r in rows.items():
            lines=[STATES[r['state']]]
            if r['last_started'] is not None:lines.append(f"Poslední začátek <t:{r['last_started']}:R>")
            if r['last_success'] is not None:lines.append(f"Poslední dokončený cyklus <t:{r['last_success']}:R>")
            if r['consecutive_failures']:
                err=f" ({r['last_error']})" if r.get('last_error') else ''
                lines.append(f"Počet následných chyb: {r['consecutive_failures']}{err}")
            e.add_field(name=LABELS[key],value='\n'.join(lines),inline=False)
        await i.followup.send(embed=e,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
    return group
