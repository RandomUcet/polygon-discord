"""Private discovery in the existing events channel visibility boundary."""
import time
import discord
from discord import app_commands
from events import TYPES,parse_time
from publication_access import PublicationAccess
from permission_audit import effective,missing
from permission_audit_ui import acl
from design import VIOLET,validate_embed

OPP_STATES={'pending':'Čeká na schválení','published':'Zveřejněno','rejected':'Zamítnuto','withdrawn':'Staženo'}

def register(bot,guild,roles,channels,store,embed,respond,check_guild):
    group=bot.tree.get_command('akce',guild=guild)
    access=PublicationAccess(bot,guild.id,roles,channels)
    none=discord.AllowedMentions.none()
    async def ack(i):
        if not i.response.is_done():await i.response.defer(ephemeral=True,thinking=True)
    async def authorized(i,staff=False):
        if not check_guild(i) or not bot.installed or i.user.bot or i.user.pending or i.user.is_timed_out():return None
        try:
            snapshot=await access.snapshot(i.guild,[i.user.id])
            owner,inventory,members=snapshot
            if staff:await access.target(i.guild,'events',[i.user.id],snapshot)
            else:
                c=await bot.fetch_channel(channels['events'])
                if not isinstance(c,discord.TextChannel) or c.id!=channels['events'] or c.guild.id!=guild.id:return None
                if i.user.id!=owner and missing(effective(inventory,guild.id,members[i.user.id],i.user.id,acl(c),False),('view_channel','read_message_history')):return None
            return snapshot
        except (discord.HTTPException,ValueError,TypeError,KeyError,AttributeError):return None
    def safe(s,n=1400):return discord.utils.escape_mentions(discord.utils.escape_markdown(s,ignore_links=False)).replace('<','‹').replace('>','›')[:n]
    def card(r,staff=False):
        e=embed(f"#{r['id']} · "+safe(r['title'],200),safe(r['body']),VIOLET,'COMMUNITY / OPPORTUNITIES')
        e.add_field(name='Pořadatel',value=safe(r['organizer'],200))
        e.add_field(name='Typ',value=TYPES[r['kind']])
        e.add_field(name='Termín',value=f"<t:{r['starts']}:F>",inline=False)
        e.add_field(name='Registrace do',value=f"<t:{r['deadline']}:F>",inline=False)
        e.add_field(name='Podmínky',value='Bezplatné dle redakčně kontrolované nabídky. Registrace a případné změny výhradně u externího pořadatele. Polygon neověřuje účast.',inline=False)
        e.add_field(name='Oficiální odkaz pořadatele',value=f"<{r['url']}>",inline=False)
        if staff:
            e.add_field(name='Interní stav',value=OPP_STATES.get(r['status'],r['status']))
            if r['note']:e.add_field(name='Poznámka',value=safe(r['note'],900),inline=False)
        return validate_embed(e)
    class Confirm(discord.ui.View):
        def __init__(self,uid,oid,approve,note):
            super().__init__(timeout=180);self.uid=uid;self.oid=oid;self.approve=approve;self.note=note;self.used=False
        @discord.ui.button(label='Potvrdit rozhodnutí',style=discord.ButtonStyle.primary)
        async def confirm(self,i,button):
            if self.used or i.user.id!=self.uid:return await respond(i,'Potvrzení není dostupné.')
            self.used=True;self.stop();await ack(i)
            if not await authorized(i,True):return await respond(i,'Oprávnění již není dostupné.')
            try:store.review(self.oid,i.user.id,self.approve,self.note)
            except ValueError as exc:return await respond(i,str(exc))
            await respond(i,'Příležitost byla zpřístupněna v katalogu.' if self.approve else 'Návrh byl zamítnut.')
        @discord.ui.button(label='Zrušit',style=discord.ButtonStyle.secondary)
        async def cancel(self,i,button):
            if self.used or i.user.id!=self.uid:return await respond(i,'Potvrzení není dostupné.')
            self.used=True;self.stop();await i.response.edit_message(content='Rozhodnutí zrušeno.',embed=None,view=None)
    @group.command(name='prilezitost-pridat',description='Redakce: připravit bezplatnou externí příležitost')
    @app_commands.choices(typ=[app_commands.Choice(name=v,value=k) for k,v in TYPES.items()])
    async def create(i:discord.Interaction,typ:app_commands.Choice[str],nazev:str,popis:str,poradatel:str,odkaz:str,termin:str,uzaverka:str,zdarma:bool):
        await ack(i)
        if not await authorized(i,True):return await respond(i,'Redakce není dostupná.')
        try:r=store.create(i.user.id,typ.value,nazev,popis,poradatel,odkaz,parse_time(termin),parse_time(uzaverka),zdarma)
        except ValueError as exc:return await respond(i,str(exc))
        await i.followup.send('Koncept čeká na jiného redaktora. Zatím není veřejný.',embed=card(r,True),ephemeral=True,allowed_mentions=none)
    @group.command(name='prilezitosti',description='Přehled schválených bezplatných externích příležitostí')
    @app_commands.choices(rezim=[app_commands.Choice(name='Veřejný katalog',value='public'),app_commands.Choice(name='Redakční fronta',value='pending'),app_commands.Choice(name='Moje návrhy',value='mine')])
    async def listing(i:discord.Interaction,rezim:app_commands.Choice[str]|None=None,strana:app_commands.Range[int,1,100]=1):
        await ack(i);mode=rezim.value if rezim else 'public'
        if not await authorized(i,mode!='public'):return await respond(i,'Přehled není dostupný.')
        rows=store.list(mode,i.user.id,strana)
        e=embed('Polygon | Příležitosti','Externí akce · bezplatné · registrace u pořadatele. Vyber položku níže pro podmínky a odkaz.',VIOLET,'COMMUNITY / OPPORTUNITIES')
        for r in rows:
            e.add_field(name=f"#{r['id']} · "+safe(r['title'],200),value=f"{TYPES[r['kind']]} · <t:{r['starts']}:D>\nUzávěrka <t:{r['deadline']}:D>"+(f" · {OPP_STATES.get(r['status'],r['status'])}" if mode!='public' else ''),inline=False)
        if not rows:e.add_field(name='Žádné položky',value='Na této straně není žádná aktuální nabídka.')
        v=discord.ui.View(timeout=300)
        if rows:
            uid=i.user.id
            pick=discord.ui.Select(placeholder='Otevřít příležitost',options=[discord.SelectOption(label=f"#{r['id']} · {r['title']}"[:100],description=TYPES[r['kind']],value=str(r['id'])) for r in rows])
            async def opened(j):
                if j.user.id!=uid:return await respond(j,'Přehled není dostupný.')
                await ack(j)
                if not await authorized(j,mode!='public'):return await respond(j,'Příležitost není dostupná.')
                try:r=store.get(int(pick.values[0]))
                except ValueError:return await respond(j,'Příležitost není dostupná.')
                dkw=dict(embed=card(r,mode!='public'),ephemeral=True,allowed_mentions=none)
                if mode=='pending' and r['status']=='pending' and r['author']!=str(j.user.id) and r['deadline']>time.time():
                    rv=discord.ui.View(timeout=180)
                    for lbl,ok,sty in (('Schválit příležitost',True,discord.ButtonStyle.success),('Zamítnout',False,discord.ButtonStyle.danger)):
                        b=discord.ui.Button(label=lbl,style=sty)
                        async def rev_cb(ev,approve=ok,oid=r['id'],title_lbl=lbl):
                            if ev.user.id!=uid:return await respond(ev,'Tento panel není dostupný.')
                            m=discord.ui.Modal(title=f'{title_lbl} #{oid}'[:45],timeout=300)
                            note=discord.ui.TextInput(label='Poznámka' if approve else 'Důvod zamítnutí',style=discord.TextStyle.paragraph,required=not approve,max_length=500)
                            m.add_item(note)
                            async def on_sub(s):
                                if s.user.id!=uid:return await respond(s,'Formulář není dostupný.')
                                await ack(s)
                                if not await authorized(s,True):return await respond(s,'Redakce není dostupná.')
                                try:cur=store.get(oid)
                                except ValueError:return await respond(s,'Návrh není dostupný.')
                                if cur['author']==str(s.user.id) or cur['status']!='pending' or cur['deadline']<=time.time():
                                    return await respond(s,'Návrh již nelze posoudit.')
                                await s.followup.send('Před potvrzením ověř skutečného pořadatele, veřejnou HTTPS stránku, termín, uzávěrku a bezplatnost.',embed=card(cur,True),view=Confirm(s.user.id,oid,approve,str(note).strip()),ephemeral=True,allowed_mentions=none)
                            m.on_submit=on_sub;await ev.response.send_modal(m)
                        b.callback=rev_cb;rv.add_item(b)
                    dkw['view']=rv
                await j.followup.send(**dkw)
            pick.callback=opened;v.add_item(pick)
        kw=dict(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
        if v.children:kw['view']=v
        await i.followup.send(**kw)
    @group.command(name='prilezitost-detail',description='Podmínky a oficiální odkaz externího pořadatele')
    async def detail(i:discord.Interaction,cislo:int):
        await ack(i)
        if not await authorized(i):return await respond(i,'Příležitost není dostupná.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Příležitost není dostupná.')
        public=r['status']=='published' and r['deadline']>time.time()
        if not public and not await authorized(i,True):return await respond(i,'Příležitost není dostupná.')
        await i.followup.send(embed=card(r,not public),ephemeral=True,allowed_mentions=none)
    @group.command(name='prilezitost-schvalit',description='Nezávisle posoudit externí nabídku')
    async def review(i:discord.Interaction,cislo:int,schvalit:bool,poznamka:str=''):
        await ack(i)
        if not await authorized(i,True):return await respond(i,'Redakce není dostupná.')
        try:
            r=store.get(cislo)
            if r['author']==str(i.user.id) or r['status']!='pending' or r['deadline']<=time.time():raise ValueError()
        except ValueError:return await respond(i,'Návrh není dostupný pro posouzení.')
        await i.followup.send('Před potvrzením ověř skutečného pořadatele, veřejnou HTTPS stránku, termín, uzávěrku, bezplatnost a podmínky účasti. Bot stránku neotevírá.',embed=card(r,True),view=Confirm(i.user.id,cislo,schvalit,poznamka),ephemeral=True,allowed_mentions=none)
    @group.command(name='prilezitost-stahnout',description='Stáhnout vlastní externí příležitost nebo chybnou nabídku')
    async def withdraw(i:discord.Interaction,cislo:int,duvod:str,potvrdit:bool=False):
        await ack(i);snapshot=await authorized(i,True)
        if not snapshot:return await respond(i,'Redakce není dostupná.')
        if not potvrdit:return await respond(i,'Potvrď stažení parametrem potvrdit:true.')
        try:store.withdraw(cislo,i.user.id,duvod,i.user.id==snapshot[0] or roles['Administrator'] in snapshot[2][i.user.id])
        except ValueError as exc:return await respond(i,str(exc))
        await respond(i,'Příležitost už není ve veřejném katalogu.')
    return group
