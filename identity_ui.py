"""Private identity controls. Fresh exact-ID Administrator or guild owner."""
import asyncio
import discord
from discord import app_commands
from identity import KINDS,GRAPHITE
NONE=discord.AllowedMentions.none()

def register(bot,guild,roles,service,respond,check_guild):
    group=app_commands.Group(name='identita',description='CYLAB: identita, aktivita a stav provozu')
    async def admin(i):
        if not check_guild(i) or i.user.bot or i.user.pending or i.user.is_timed_out():return False
        try:
            g=await asyncio.wait_for(bot.fetch_guild(guild.id),timeout=8)
            m=await asyncio.wait_for(g.fetch_member(i.user.id),timeout=8)
            if g.id!=guild.id or m.id!=i.user.id or m.bot or m.pending or m.is_timed_out():return False
            if m.id==g.owner_id:return True
            rows=await asyncio.wait_for(g.fetch_roles(),timeout=8)
            r=next((x for x in rows if x.id==roles.get('Administrator')),None)
            return bool(r and r.id in m._roles and (r.permissions.administrator or r.permissions.manage_guild))
        except (discord.HTTPException,asyncio.TimeoutError,AttributeError):return False
    async def guarded(i):
        if not check_guild(i):await respond(i,'Pouze na CYLAB.');return False
        await i.response.defer(ephemeral=True,thinking=True)
        if not await admin(i):await respond(i,'Pouze ověřený administrátor nebo vlastník.');return False
        return True
    @group.command(name='stav',description='Zobrazit aktuální politiku identity')
    async def status(i:discord.Interaction):
        if not await guarded(i):return
        p=service.store.policy();last=service.last
        e=discord.Embed(title='CYLAB | Identity & Presence',color=GRAPHITE)
        e.add_field(name='Provozní stav',value=last.health if last else 'Dosud nezobrazen',inline=True)
        e.add_field(name='Aktivita',value=last.text if last else 'Čeká na první cyklus',inline=False)
        e.add_field(name='Režim profilu',value=p['profile_mode'],inline=True)
        e.add_field(name='Rotace',value='300 sekund · zdravotní stav má přednost',inline=False)
        e.add_field(name='Profilové zápisy',value='Poslední požadavek <t:'+str(p['profile_attempt'])+':R>' if p['profile_attempt'] else 'Dosud žádný',inline=False)
        await i.followup.send(embed=e,ephemeral=True,allowed_mentions=NONE)
    @group.command(name='audit',description='Poslední změny identity a provozního stavu')
    async def audit(i:discord.Interaction):
        if not await guarded(i):return
        rows=service.store.db.execute('SELECT actor,action,detail,created FROM identity_audit WHERE guild=? ORDER BY id DESC LIMIT 10',(service.store.guild,)).fetchall()
        e=discord.Embed(title='CYLAB | Audit identity',color=GRAPHITE)
        e.description='Posledních deset evidovaných změn a výsledků synchronizace.' if rows else 'Zatím žádné záznamy.'
        for row in rows:
            actor='Systém' if row['actor']=='system' else 'Účet '+str(row['actor'])
            e.add_field(name=discord.utils.escape_markdown(row['action'])[:256],value=f"<t:{row['created']}:R> · {actor}\n{discord.utils.escape_markdown(row['detail'])}",inline=False)
        await i.followup.send(embed=e,ephemeral=True,allowed_mentions=NONE)
    @group.command(name='aktivita',description='Nastavit dočasnou aktivitu nebo obnovit automatiku')
    @app_commands.choices(typ=[app_commands.Choice(name=k.title(),value=k) for k in KINDS]+[app_commands.Choice(name='Automaticky',value='auto')])
    async def manual(i:discord.Interaction,typ:app_commands.Choice[str],text:str='',minuty:app_commands.Range[int,1,1440]=60,potvrdit:bool=False):
        if not await guarded(i):return
        if not potvrdit:return await respond(i,'Zopakuj s potvrdit:True. Provozní stav má vždy přednost.')
        try:
            async with service.lock:service.store.manual(i.user.id,None if typ.value=='auto' else typ.value,text,minuty)
        except ValueError as exc:return await respond(i,str(exc))
        await respond(i,'Nastavení uloženo. Zobrazí se v nejbližším cyklu, pokud je provoz Operational.')
    @group.command(name='udrzba',description='Označit plánovanou údržbu nebo obnovit standardní stav')
    async def maintenance(i:discord.Interaction,zapnuto:bool,potvrdit:bool=False):
        if not await guarded(i):return
        if not potvrdit:return await respond(i,'Zopakuj s potvrdit:True. Jde o označení plánované údržby, nikoliv vypnutí služeb.')
        async with service.lock:service.store.update(i.user.id,'maintenance','on' if zapnuto else 'off',maintenance=int(zapnuto))
        await respond(i,'Provozní stav uložen. Po ukončení údržby bude vycházet ze skutečného health monitoringu.')
    @group.command(name='profil',description='Správa schváleného per-guild avataru, banneru a bio')
    @app_commands.choices(rezim=[app_commands.Choice(name='Nespravovat',value='off'),app_commands.Choice(name='Sezónní automatika',value='auto'),app_commands.Choice(name='Ruční varianta',value='manual')])
    async def profile(i:discord.Interaction,rezim:app_commands.Choice[str],varianta:str='standard',potvrdit:bool=False):
        if not await guarded(i):return
        if not potvrdit:return await respond(i,'Zopakuj s potvrdit:True. Změní se pouze profil tohoto bota na CYLAB, nikoli role či globální profil.')
        try:
            async with service.profile_lock:
                if rezim.value!='off':service.catalog.desired(guild.id,rezim.value,varianta)
                service.store.update(i.user.id,'profile_policy',rezim.value,profile_mode=rezim.value,profile_key=varianta if rezim.value=='manual' else None,profile_fingerprint=None)
        except (ValueError,OSError,TypeError) as exc:return await respond(i,'Profil nebo schválený asset není dostupný.')
        await respond(i,'Režim uložen. Profil se synchronizuje v nejbližším pětiminutovém cyklu; mezi zápisy je nejméně 15 minut. Vypnutí zachová poslední profil.')
    bot.tree.add_command(group,guild=guild)
