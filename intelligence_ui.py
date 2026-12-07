"""Private personal recognition and owner-only aggregate reports."""
from datetime import datetime,timezone
import io,json,sqlite3
import discord
from discord import app_commands
from intelligence import period

PERSONAL={'solutions':'Uznaná řešení (datum hodnocení)','resources':'Schválené zachované zdroje','articles':'Články založené v období, nyní publikované','ideas':'Realizované návrhy (poslední změna)','registrations':'Potvrzené registrace na ukončené akce'}
AGG={'registered_cases':'Evidované nové případy','closed_actions':'Potvrzené akce uzavření (i opakované)','articles_created_published':'Založené články, nyní publikované','resources_approved_retained':'Schválené zachované zdroje','implemented_ideas_retained':'Realizované návrhy (poslední změna)','accepted_solutions':'Uznaná řešení (datum hodnocení)','finished_events_started':'Ukončené akce zahájené v období','confirmed_registrations_finished':'Potvrzené registrace na tyto akce'}
OPS={'desk_open':'Otevřené evidované případy','desk_uncertain':'Případy čekající na ověření ACL','editorial_pending':'Redakční koncepty k posouzení','editorial_blocked':'Neověřené redakční odeslání','knowledge_pending':'Zdroje ke kontrole','ideas_pending':'Návrhy ke kontrole','event_drafts':'Koncepty akcí','solutions_pending':'Řešení k hodnocení','voice_reservations':'Neověřené hlasové rezervace'}
LIMITS='Výpočet z aktuálně zachovaných záznamů, nikoli neměnný historický snímek. Registrace nejsou docházka. Neobsahuje zprávy, hlasovou aktivitu ani infrastrukturu.'
def register(bot,guild,store,embed,respond,check_guild):
    group=app_commands.Group(name='prehledy',description='Osobní pokrok a provozní souhrny Polygonu')
    none=discord.AllowedMentions.none()
    def eligible(i):return check_guild(i) and bot.installed and not i.user.bot and not i.user.pending
    def owner(i):return eligible(i) and i.user.id==i.guild.owner_id and not i.user.is_timed_out()
    async def verify_owner(i):
        if not owner(i):return False
        try:m=await i.guild.fetch_member(i.user.id)
        except discord.HTTPException:return False
        return m.id==i.guild.owner_id and not m.bot and not m.pending and not m.is_timed_out()
    def fields(e,labels,values):
        for k,label in labels.items():e.add_field(name=label,value=str(values[k]),inline=True)
    async def report(i,year,month,aggregate=False):
        if not eligible(i) or (aggregate and not owner(i)):return await respond(i,'Přehled není dostupný.')
        if aggregate:
            await i.response.defer(ephemeral=True,thinking=True)
            if not await verify_owner(i):return await respond(i,'Oprávnění nelze ověřit.')
        try:
            year=year or datetime.now(timezone.utc).year
            start,end=period(year,month)
            values=store.aggregate(start,end) if aggregate else store.personal(i.user.id,start,end)
        except (ValueError,sqlite3.Error):return await respond(i,'Období nebo evidence není dostupná. Nuly nelze nahradit chybějící data.')
        e=embed('Polygon | '+('Komunitní souhrn' if aggregate else 'Můj Wrapped'),f'{year}' +(f' / {month:02d}' if month else ' · rok')+' · UTC\n'+LIMITS,0xE6C57C,'INTELLIGENCE')
        fields(e,AGG if aggregate else PERSONAL,values)
        if aggregate:
            payload={'period_start_utc':start,'period_end_exclusive_utc':end,'computed_at_utc':int(datetime.now(timezone.utc).timestamp()),'metrics':values,'definitions':AGG,'limitations':LIMITS}
            await i.followup.send(embed=e,file=discord.File(io.BytesIO(json.dumps(payload,ensure_ascii=False,indent=2).encode()),filename='polygon-report.json'),ephemeral=True,allowed_mentions=none)
        else:await i.response.send_message(embed=e,ephemeral=True,allowed_mentions=none)
    @group.command(name='moje',description='Soukromý osobní měsíční nebo roční souhrn (0 = celý rok)')
    async def mine(i:discord.Interaction,rok:app_commands.Range[int,2000,2100]|None=None,mesic:app_commands.Range[int,0,12]=0):await report(i,rok,mesic)
    @group.command(name='odznaky',description='Soukromé odznaky za skutečně uznané výsledky')
    async def awards(i:discord.Interaction):
        if not eligible(i):return await respond(i,'Přehled není dostupný.')
        try:rows=store.achievements(i.user.id)
        except (ValueError,sqlite3.Error):return await respond(i,'Výsledky nejsou dostupné.')
        e=embed('Polygon | Moje odznaky','Odznaky se počítají z aktuálních schválených výsledků. Neudělují role, pravomoci ani přístup. Jsou soukromé.',0xE6C57C,'INTELLIGENCE / RECOGNITION')
        for r in rows:e.add_field(name=('✓ ' if r['earned'] else '○ ')+r['label'],value=f"{min(r['value'],r['target'])}/{r['target']}",inline=True)
        await i.response.send_message(embed=e,ephemeral=True,allowed_mentions=none)
    @group.command(name='souhrn',description='Vlastník: agregovaný měsíční nebo roční report a export')
    async def summary(i:discord.Interaction,rok:app_commands.Range[int,2000,2100]|None=None,mesic:app_commands.Range[int,0,12]=0):await report(i,rok,mesic,True)
    @group.command(name='provoz',description='Vlastník: aktuální fronty a případy vyžadující kontrolu')
    async def operations(i:discord.Interaction):
        if not owner(i):return await respond(i,'Přehled není dostupný.')
        await i.response.defer(ephemeral=True,thinking=True)
        if not await verify_owner(i):return await respond(i,'Oprávnění nelze ověřit.')
        try:values=store.operations()
        except sqlite3.Error:return await respond(i,'Evidence není dostupná.')
        e=embed('Polygon | Provoz','Aktuální počty z databází. Nula ve frontě není důkazem funkčnosti služby ani zdraví infrastruktury.',0xE6C57C,'OPERATIONS / INTELLIGENCE')
        fields(e,OPS,values)
        await i.followup.send(embed=e,ephemeral=True,allowed_mentions=none)
    bot.tree.add_command(group,guild=guild)
    return group
