"""Private personal recognition and owner-only aggregate reports."""
from datetime import datetime,timezone
import asyncio,io,json,sqlite3
import discord
from discord import app_commands
from core import MODERATION_STAFF
from intelligence import period
from design import command_links,validate_embed

PERSONAL={'solutions':'Uznaná řešení (datum hodnocení)','resources':'Schválené zachované zdroje','articles':'Články založené v období, nyní publikované','ideas':'Realizované návrhy (poslední změna)','registrations':'Potvrzené registrace na ukončené akce'}
AGG={'registered_cases':'Evidované nové případy','closed_actions':'Potvrzené akce uzavření (i opakované)','articles_created_published':'Založené články, nyní publikované','resources_approved_retained':'Schválené zachované zdroje','implemented_ideas_retained':'Realizované návrhy (poslední změna)','accepted_solutions':'Uznaná řešení (datum hodnocení)','finished_events_started':'Ukončené akce zahájené v období','confirmed_registrations_finished':'Potvrzené registrace na tyto akce'}
OPS={'desk_open':'Otevřené evidované případy','desk_uncertain':'Případy čekající na ověření ACL','editorial_pending':'Redakční koncepty k posouzení','editorial_blocked':'Neověřené redakční odeslání','knowledge_pending':'Zdroje ke kontrole','ideas_pending':'Návrhy ke kontrole','event_drafts':'Koncepty akcí','solutions_pending':'Řešení k hodnocení','voice_reservations':'Neověřené hlasové rezervace'}
LIMITS='Výpočet z aktuálně zachovaných záznamů, nikoli neměnný historický snímek. Registrace nejsou docházka. Neobsahuje zprávy, hlasovou aktivitu ani infrastrukturu.'
MOD_TASKS=(
    ('incidents','Guard · otevřené incidenty','**/guard fronta**'),
    ('uncertain','Zásahy k ověření','**/moderace fronta**'),
    ('appeals','Odvolání k posouzení','**/moderace fronta**'),
    ('remedies','Uznaná odvolání · náprava','**/moderace fronta** · **/moderace naprava**'),
)
WORK_GROUPS={
    'desk':('Community Desk',(('open','Otevřené případy'),('acl','Neověřené ACL'),('moves','Přesuny k ověření'),('consent','Odvolání souhlasu k ověření')),'**/desk prehled** · **/ticket-fronta**'),
    'moderation':('Moderation & Guard',tuple((k,label) for k,label,_ in MOD_TASKS),'**/prehledy moderace** · **/guard fronta**'),
    'content':('Redakce a komunita',(('editorial','Koncepty k posouzení'),('blocked','Neověřená odeslání'),('knowledge','Zdroje ke kontrole'),('ideas','Návrhy ke kontrole')),'**/redakcni-fronta** · **/znalosti fronta** · **/napady fronta**'),
    'learning':('Vzdělávání a akce',(('events','Koncepty akcí'),('solutions','Řešení k hodnocení'),('opportunities','Aktuální příležitosti ke kontrole'),('lab_requests','Laboratorní žádosti ke kontrole')),'**/akce fronta** · **/vyzvy fronta** · **/vyzvy lab**'),
    'operations':('Provoz a audit',(('voice','Neověřené hlasové rezervace'),('voice_pending','Rozpracované hlasové změny'),('containment','Evidovaná aktivní či neověřená opatření'),('audit_pending','Auditní doručení čekající / probíhající'),('audit_uncertain','Neověřená auditní doručení')),'**/voice diagnostika** · **/guard omezeni** · **/system audit** · **/system centrum**'),
}
def register(bot,guild,store,embed,respond,check_guild,roles=None,*,owner_check_guild=None):
    staff={roles[k] for k in MODERATION_STAFF if roles and k in roles}
    group=app_commands.Group(name='prehledy',description='Osobní pokrok a provozní souhrny CYLAB')
    none=discord.AllowedMentions.none()
    owner_guild_ok=owner_check_guild or check_guild
    def eligible(i):return check_guild(i) and bot.installed and not i.user.bot and not i.user.pending
    def owner(i):return owner_guild_ok(i) and bot.installed and not i.user.bot and not i.user.pending and i.user.id==i.guild.owner_id and not i.user.is_timed_out()
    async def verify_owner(i):
        if not owner(i):return False
        try:
            fresh=await asyncio.wait_for(bot.fetch_guild(i.guild.id),timeout=10)
            m=await asyncio.wait_for(i.guild.fetch_member(i.user.id),timeout=10)
        except (discord.HTTPException,asyncio.TimeoutError):return False
        return fresh.id==guild.id and fresh.owner_id==i.guild.owner_id==i.user.id==m.id and not m.bot and not m.pending and not m.is_timed_out()
    async def verify_moderator(i):
        if not owner_guild_ok(i) or not bot.installed or i.user.bot or i.user.pending or i.user.is_timed_out():return False
        if owner(i):return await verify_owner(i)
        if not staff or not staff&{r.id for r in i.user.roles}:return False
        try:
            fresh=await asyncio.wait_for(bot.fetch_guild(i.guild.id),timeout=10)
            m=await asyncio.wait_for(i.guild.fetch_member(i.user.id),timeout=10)
            rs={r.id:r for r in await asyncio.wait_for(i.guild.fetch_roles(),timeout=10)}
            raw=getattr(m,'_roles',None)
            if fresh.id!=guild.id or fresh.owner_id!=i.guild.owner_id or m.id!=i.user.id or m.bot or m.pending or m.is_timed_out() or raw is None:return False
            if not ({guild.id}|staff|set(raw))<=rs.keys() or not staff&set(raw):return False
            bits=rs[guild.id].permissions.value
            for rid in raw:bits|=rs[rid].permissions.value
            p=discord.Permissions(bits)
            return p.moderate_members or p.administrator
        except (discord.HTTPException,asyncio.TimeoutError,ValueError,TypeError,AttributeError):return False
    def fields(e,labels,values):
        for k,label in labels.items():e.add_field(name=label,value=str(values[k]),inline=True)
    async def report(i,year,month,aggregate=False):
        if (aggregate and not owner(i)) or (not aggregate and not eligible(i)):return await respond(i,'Přehled není dostupný.')
        if aggregate:
            await i.response.defer(ephemeral=True,thinking=True)
            if not await verify_owner(i):return await respond(i,'Oprávnění nelze ověřit.')
        try:
            year=year or datetime.now(timezone.utc).year
            start,end=period(year,month)
            values=store.aggregate(start,end) if aggregate else store.personal(i.user.id,start,end)
        except (ValueError,sqlite3.Error):return await respond(i,'Období nebo evidence není dostupná. Nuly nelze nahradit chybějící data.')
        e=embed('CYLAB | '+('Komunitní souhrn' if aggregate else 'Můj Wrapped'),f'{year}' +(f' / {month:02d}' if month else ' · rok')+' · UTC\n'+LIMITS,0xE15C19,'INTELLIGENCE')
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
        e=embed('CYLAB | Moje odznaky','Odznaky se počítají z aktuálních schválených výsledků. Neudělují role, pravomoci ani přístup. Jsou soukromé.',0xE15C19,'INTELLIGENCE / RECOGNITION')
        for r in rows:e.add_field(name=('✓ ' if r['earned'] else '○ ')+r['label'],value=f"{min(r['value'],r['target'])}/{r['target']}",inline=True)
        await i.response.send_message(embed=e,ephemeral=True,allowed_mentions=none)
    @group.command(name='souhrn',description='Vlastník: agregovaný měsíční nebo roční report a export')
    async def summary(i:discord.Interaction,rok:app_commands.Range[int,2000,2100]|None=None,mesic:app_commands.Range[int,0,12]=0):await report(i,rok,mesic,True)
    @group.command(name='provoz',description='Vlastník: aktuální fronty a případy vyžadující kontrolu')
    async def operations(i:discord.Interaction):
        if not owner(i):return await respond(i,'Přehled není dostupný.')
        await i.response.defer(ephemeral=True,thinking=True)
        if not await verify_owner(i):return await respond(i,'Oprávnění nelze ověřit.')
        try:values=store.operations_detail()
        except (ValueError,sqlite3.Error):return await respond(i,'Evidence není dostupná. Chybějící údaje nelze nahradit nulami.')
        e=embed('CYLAB | Control Centre','Pracovní fronty z místní evidence. Nula není důkazem funkčnosti služby. Počty dílčích operací se mohou překrývat; nejsou součtem unikátních případů.',0xE15C19,'OPERATIONS / INTELLIGENCE')
        for key,(title,metrics,links) in WORK_GROUPS.items():
            body='\n'.join(f"**{values[key][metric]}** · {label}" for metric,label in metrics)
            e.add_field(name=title,value=body+'\n'+command_links(links,getattr(bot,'command_ids',{})),inline=False)
        e.timestamp=discord.utils.utcnow()
        await i.followup.send(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
    @group.command(name='moderace',description='Neveřejný přehled pracovních front pro moderátory')
    async def moderation(i:discord.Interaction):
        if not owner_guild_ok(i) or not bot.installed or i.user.bot or i.user.pending or i.user.is_timed_out() or (not owner(i) and not staff&{r.id for r in i.user.roles}):return await respond(i,'Přehled není dostupný.')
        await i.response.defer(ephemeral=True,thinking=True)
        if not await verify_moderator(i):return await respond(i,'Oprávnění nelze ověřit.')
        try:values=store.moderation_backlog(i.user.id)
        except (ValueError,sqlite3.Error):return await respond(i,'Evidence není dostupná. Chybějící údaje nelze nahradit nulami.')
        e=embed('CYLAB | Moderation Centre','Pracovní fronty bez identit a obsahu případů. Vlastní incidenty a sankce nejsou započtené; odvolání k vlastnímu zásahu vyžaduje jiného posuzovatele. Počty nejsou oprávněním k zásahu.',0xAB400D,'OPERATIONS / MODERATION')
        for key,label,links in MOD_TASKS:
            e.add_field(name=label,value=f"**{values[key]}**\n"+command_links(links,getattr(bot,'command_ids',{})),inline=False)
        e.timestamp=discord.utils.utcnow()
        await i.followup.send(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
    bot.tree.add_command(group,guild=guild)
    return group
