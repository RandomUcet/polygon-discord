"""Explicit nominations and consent; no message-content intent or copying."""
import discord
from discord import app_commands
from recognition import SOURCE_KEYS,THRESHOLD,parse_link

def register(bot,guild,roles,channels,store,embed,respond,check_guild):
    group=app_commands.Group(name='oceneni',description='Starboard: hodnotné příspěvky komunity')
    none=discord.AllowedMentions.none()
    sources={channels[k] for k in SOURCE_KEYS if k in channels}
    team={roles[k] for k in ('Administrator','Moderator','Community Manager') if k in roles}
    def eligible(i):
        return check_guild(i) and bot.installed and not i.user.bot and not i.user.pending and not i.user.is_timed_out()
    def staff(i):return eligible(i) and (i.user.id==i.guild.owner_id or bool(team & {r.id for r in i.user.roles}))
    async def current_staff(i):
        member=await i.guild.fetch_member(i.user.id)
        return not member.bot and not member.pending and not member.is_timed_out() and (member.id==i.guild.owner_id or bool(team & {r.id for r in member.roles}))
    async def ack(i):
        if not i.response.is_done():await i.response.defer(ephemeral=True,thinking=True)
    async def source(i,cid,mid,author=None):
        if cid not in sources:raise ValueError('Nominovat lze jen příspěvky z vybraných veřejných textových kanálů.')
        c=await bot.fetch_channel(cid)
        if not isinstance(c,discord.TextChannel) or c.guild.id!=guild.id:raise ValueError('Zdroj není dostupný.')
        for who in (i.guild.default_role,i.user,i.guild.me):
            p=c.permissions_for(who)
            if not p.view_channel or not p.read_message_history:raise ValueError('Zdroj není veřejně přístupný.')
        m=await c.fetch_message(mid)
        if m.author.bot or m.webhook_id is not None or m.type not in (discord.MessageType.default,discord.MessageType.reply):
            raise ValueError('Nominovat lze běžný příspěvek člena, nikoli zprávu bota.')
        if author is not None and m.author.id!=int(author):raise ValueError('Zdroj již neodpovídá evidenci.')
        return m
    async def checked(i,r):
        return await source(i,int(r['channel']),int(r['message']),r['author'])
    def revision(m):return m.edited_at.isoformat() if m.edited_at else 'original'
    def link(r):return f"https://discord.com/channels/{guild.id}/{r['channel']}/{r['message']}"
    async def list_rows(i,mode,page):
        if not eligible(i) or (mode=='queue' and not staff(i)):return await respond(i,'Přehled není dostupný.')
        await ack(i)
        e=embed({'public':'Polygon Starboard','mine':'Nominace tvých příspěvků','queue':'Fronta ocenění','votes':'Moje nominace'}[mode],
            'Ocenění za přínos, nikoli za počet zpráv. Zobrazuje se pouze odkaz na originál; žádné kopie textu, příloh nebo obrázků.',0xE6C57C,'COMMUNITY / RECOGNITION')
        for r in store.listing(mode,i.user.id,page):
            if mode=='public' and r['n']<THRESHOLD:continue
            try:m=await checked(i,r)
            except (ValueError,discord.HTTPException):continue
            changed=r['status']=='published' and r['reviewed_revision']!=revision(m)
            if mode=='public' and changed:continue
            state='Změněný originál · nutná nová kontrola' if changed else {'pending':'Čeká','published':'Zveřejněno','hidden':'Skryto'}[r['status']]
            consent={-1:'Odmítnuto',0:'Čeká na autora',1:'Souhlas udělen'}[r['consent']]
            e.add_field(name=f"#{r['id']} · {r['n']} nominací",value=f"[Původní příspěvek]({link(r)})"+(f"\n{state} · {consent}" if mode!='public' else ''),inline=False)
        if not e.fields:e.add_field(name='Žádné dostupné položky',value='Na této straně nejsou dostupné příspěvky. Smazaný nebo omezený zdroj se nezobrazí.')
        if mode=='mine':e.add_field(name='Tvůj souhlas',value='**/oceneni souhlas** — povol nebo odmítni zveřejnění odkazu. Souhlas lze odvolat.')
        await i.followup.send(embed=e,ephemeral=True,allowed_mentions=none)
    @group.command(name='nominovat',description='Nominovat hodnotný příspěvek pomocí odkazu')
    async def nominate(i:discord.Interaction,odkaz:str):
        if not eligible(i):return await respond(i,'Nominace není dostupná.')
        await ack(i)
        try:
            cid,mid=parse_link(odkaz,guild.id);m=await source(i,cid,mid)
            n=store.nominate(cid,mid,m.author.id,i.user.id)
        except (ValueError,discord.HTTPException) as exc:return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Zdroj nelze ověřit.')
        await respond(i,f'Nominace #{n} uložena. Ke zveřejnění odkazu jsou potřeba tři různí nominující, souhlas autora a nezávislá kontrola. Autor najde žádost v /oceneni moje; neposíláme automatické DM.')
    @group.command(name='prehled',description='Prohlédnout schválené komunitní příspěvky')
    async def board(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await list_rows(i,'public',strana)
    @group.command(name='moje',description='Nominace tvých příspěvků a souhlas autora')
    async def mine(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await list_rows(i,'mine',strana)
    @group.command(name='nominace',description='Přehled příspěvků, které jsi nominoval/a')
    async def votes(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await list_rows(i,'votes',strana)
    @group.command(name='odebrat',description='Odebrat vlastní nominaci')
    async def unvote(i:discord.Interaction,cislo:int):
        if not eligible(i):return await respond(i,'Nominace není dostupná.')
        store.unvote(cislo,i.user.id);await respond(i,'Případná vlastní nominace byla odebrána.')
    @group.command(name='souhlas',description='Autor povolí nebo odmítne zveřejnění odkazu')
    async def consent(i:discord.Interaction,cislo:int,povolit:bool):
        if not check_guild(i) or i.user.bot or (povolit and not eligible(i)):return await respond(i,'Volba není dostupná.')
        await ack(i)
        try:
            r=store.get(cislo)
            if r['author']!=str(i.user.id):raise ValueError('Volba není dostupná.')
            if povolit:await checked(i,r)
            store.consent(cislo,i.user.id,povolit)
        except (ValueError,discord.HTTPException):return await respond(i,'Volbu nelze ověřit.')
        await respond(i,'Souhlas uložen. Odkaz ještě posoudí tým.' if povolit else 'Souhlas odmítnut nebo odvolán. Odkaz není ve Starboardu.')
    @group.command(name='fronta',description='Nominace k posouzení včetně kontroly zveřejněných')
    async def queue(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await list_rows(i,'queue',strana)
    @group.command(name='schvalit',description='Nezávisle schválit odkaz po kontrole původního příspěvku')
    async def approve(i:discord.Interaction,cislo:int,potvrdit:bool=False):
        if not staff(i):return await respond(i,'Nominace není dostupná.')
        if not potvrdit:return await respond(i,'Nejprve otevři originál přes /oceneni fronta. Zveřejněné změněné příspěvky vyžadují nové schválení. Ověř přínos, soukromí a pravidla. Pak použij potvrdit:true.')
        await ack(i)
        try:
            r=store.get(cislo);m=await checked(i,r)
            if not await current_staff(i):raise ValueError('Oprávnění již není dostupné.')
            store.approve(cislo,i.user.id,revision(m))
        except (ValueError,discord.HTTPException) as exc:return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Zdroj nelze ověřit.')
        await respond(i,'Odkaz byl zveřejněn v /oceneni prehled.')
    @group.command(name='skryt',description='Skrýt nevhodnou nominaci nebo zveřejněný odkaz')
    async def hide(i:discord.Interaction,cislo:int,potvrdit:bool=False):
        if not staff(i) or not potvrdit:return await respond(i,'Pouze pověřený tým s potvrdit:true.')
        await ack(i)
        try:
            if not await current_staff(i):raise ValueError('Oprávnění již není dostupné.')
            store.hide(cislo)
        except (ValueError,discord.HTTPException):return await respond(i,'Nominace není dostupná.')
        await respond(i,'Odkaz skryt. Původní zpráva nebyla změněna.')
    bot.tree.add_command(group,guild=guild)
    return group
