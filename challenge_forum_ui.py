"""Forum publication and durable, private solution entry points."""
import asyncio,sqlite3
import discord
from challenge_forum import ChallengeForum,BUTTON
from core import snowflake
from discord import app_commands
from challenge_catalog import PACK,CASE_PACK

def register(bot,group,guild,channels,store,card,respond,read,check_guild,open_detail):
    none=discord.AllowedMentions.none()
    class ForumView(discord.ui.View):
        def __init__(self):super().__init__(timeout=None)
        @discord.ui.button(label='Otevřít výzvu / odevzdat řešení',style=discord.ButtonStyle.primary,custom_id=BUTTON)
        async def open(self,i,button):
            if not read(i) or not isinstance(i.channel,discord.Thread) or i.channel.parent_id!=channels.get('challenges'):return await respond(i,'Výzva není dostupná.')
            if i.message is None or i.message.id!=i.channel.id or i.message.author.id!=bot.user.id:return await respond(i,'Neověřený příspěvek.')
            cid=service.mapped(i.channel.id)
            if cid is None:return await respond(i,'Příspěvek zatím není ověřen.')
            try:r=store.get(cid)
            except ValueError:return await respond(i,'Výzva není dostupná.')
            if r['status']!='open':return await respond(i,'Tato výzva již není otevřená.')
            await open_detail(i,cid)
    service=ChallengeForum(bot,store,channels.get('challenges'),card,ForumView)
    lock=asyncio.Lock()
    async def owner(i):
        if not check_guild(i) or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():return False
        try:
            fresh=await bot.fetch_guild(guild.id);actor=await i.guild.fetch_member(i.user.id)
            return fresh.owner_id==actor.id==i.user.id and not actor.bot and not actor.pending and not actor.is_timed_out()
        except discord.HTTPException:return False
    @group.command(name='forum',description='Vlastník: zveřejnit schválené výzvy ve fóru bez duplicit')
    @app_commands.choices(balicek=[app_commands.Choice(name='Základní výzvy',value=PACK),app_commands.Choice(name='Případové studie',value=CASE_PACK)])
    async def publish(i:discord.Interaction,cislo:int|None=None,potvrdit:bool=False,balicek:app_commands.Choice[str]|None=None):
        if not check_guild(i) or i.user.id!=i.guild.owner_id:return await respond(i,'Pouze vlastník serveru.')
        await i.response.defer(ephemeral=True,thinking=True)
        if not await owner(i):return await respond(i,'Oprávnění vlastníka nelze ověřit.')
        try:ids=service.ids(cislo,balicek.value if balicek else PACK);ch=service.target(i.guild)
        except ValueError as exc:return await respond(i,str(exc))
        if not ids:return await respond(i,'Nejsou žádné otevřené startovní výzvy. Nejprve schval katalog.')
        if not potvrdit:
            rows=[]
            for cid in ids:
                old=service.row(cid);status='nový příspěvek' if old is None else ('čeká na ověření' if old['state']=='pending' else 'již evidováno')
                rows.append(f"#{cid} · {discord.utils.escape_markdown(store.get(cid)['title'])} — {status}")
            return await i.followup.send(f'Cíl: <#{ch.id}>\n'+'\n'.join(rows)+'\nPro zveřejnění použij potvrdit:true.',ephemeral=True,allowed_mentions=none)
        if lock.locked():return await respond(i,'Publikace již probíhá.')
        labels={'created':'zveřejněno','existing':'již existuje','pending':'vyžaduje ověření','mismatch':'nesouhlasí identita nebo obsah','closed':'uzavřeno','archived':'archivováno nebo uzamčeno'}
        rows=[]
        async with lock:
            for cid in ids:
                if not await owner(i):
                    rows.append('Oprávnění se změnilo. Publikace zastavena.');break
                try:status=await service.publish(i.guild,cid);rows.append(f"#{cid}: {labels[status]}")
                except (ValueError,sqlite3.Error) as exc:rows.append(f"#{cid}: nelze zveřejnit ({type(exc).__name__})")
        await respond(i,'\n'.join(rows))
    @group.command(name='forum-pripojit',description='Vlastník: ověřit příspěvek po přerušené publikaci')
    async def attach(i:discord.Interaction,cislo:int,prispevek:str):
        if not check_guild(i) or i.user.id!=i.guild.owner_id:return await respond(i,'Pouze vlastník serveru.')
        await i.response.defer(ephemeral=True,thinking=True)
        if not await owner(i):return await respond(i,'Oprávnění vlastníka nelze ověřit.')
        async with lock:
            try:await service.attach(i.guild,cislo,snowflake(prispevek))
            except (ValueError,discord.HTTPException,sqlite3.Error,asyncio.TimeoutError):return await respond(i,'Příspěvek se nepodařilo bezpečně přiřadit.')
        await respond(i,'Příspěvek ověřen a připojen.')
    return ForumView
