import asyncio,logging
import discord
from discord import app_commands
from observatory import SOURCES,bounded_fetch,parse_feed

LOG=logging.getLogger('polygon.observatory')
class ObservatoryService:
    def __init__(self,bot,guild,store,embed,respond,check_guild,target,enabled):
        self.bot,self.guild,self.store=bot,guild,store
        self.embed,self.respond,self.check_guild,self.target=embed,respond,check_guild,target
        self.enabled=enabled;self.lock=asyncio.Lock()
        self.none=discord.AllowedMentions.none()
    async def collect(self):
        if not self.enabled or self.lock.locked():return
        async with self.lock:
            for key in SOURCES:
                try:
                    data=await asyncio.to_thread(bounded_fetch,key)
                    rows=await asyncio.to_thread(parse_feed,key,data)
                    n=self.store.ingest(key,rows)
                    LOG.info('Observatory %s: %s new candidates',key,n)
                except Exception as exc:
                    self.store.failure(key)
                    LOG.warning('Observatory %s unavailable: %s',key,type(exc).__name__)
    def register(self):
        svc=self
        group=app_commands.Group(name='observatory',description='Redakční přehled veřejných technologických zdrojů')
        def eligible(i):
            return svc.check_guild(i) and not i.user.bot and not i.user.pending and not i.user.is_timed_out()
        async def ack(i):
            if not i.response.is_done():await i.response.defer(ephemeral=True,thinking=True)
        async def allowed(i,service):
            return eligible(i) and await svc.target(i,service) is not None
        async def services(i):
            return [k for k in ('brief','security') if await allowed(i,k)]
        def safe(s):
            return discord.utils.escape_mentions(discord.utils.escape_markdown(s,ignore_links=False)).replace('<','‹').replace('>','›')[:400]
        def card(r):
            e=svc.embed(f"Podnět #{r['id']}",safe(r['title']),0x92B6DA,'EDITORIAL / OBSERVATORY')
            e.add_field(name='Zdroj',value=SOURCES[r['feed']][0])
            e.add_field(name='Datum zdroje',value=f"<t:{r['published']}:D>")
            e.add_field(name='Otevřít originál',value=r['url'],inline=False)
            e.add_field(name='Redakční kontrola',value='Ověř původní informace a relevanci pro Polygon. Napiš vlastní české shrnutí; podnět není schválený článek. U KEV jde o datum zařazení do katalogu, nikoli datum zveřejnění CVE.',inline=False)
            return e
        class Draft(discord.ui.Modal,title='Vytvořit redakční koncept'):
            heading=discord.ui.TextInput(label='Vlastní český nadpis',max_length=200)
            body=discord.ui.TextInput(label='Vlastní shrnutí a význam pro komunitu',style=discord.TextStyle.paragraph,max_length=3500)
            def __init__(self,uid,cid):
                super().__init__(timeout=300);self.uid=uid;self.cid=cid
            async def on_submit(self,i):
                if i.user.id!=self.uid or not eligible(i):return await svc.respond(i,'Formulář není dostupný.')
                await ack(i)
                try:
                    r=svc.store.get(self.cid)
                    if not await allowed(i,SOURCES[r['feed']][1]):raise ValueError('Oprávnění už není dostupné.')
                    aid=svc.store.convert(self.cid,i.user.id,self.heading.value,self.body.value)
                except ValueError as exc:return await svc.respond(i,str(exc))
                await svc.respond(i,f'Koncept #{aid} byl předán do /redakcni-fronta. Jiný redaktor musí článek schválit. Nic nebylo zveřejněno.')
        class Actions(discord.ui.View):
            def __init__(self,uid,cid):
                super().__init__(timeout=180);self.uid=uid;self.cid=cid
            @discord.ui.button(label='Připravit český koncept',style=discord.ButtonStyle.primary)
            async def draft(self,i,button):
                if i.user.id!=self.uid or not eligible(i):return await svc.respond(i,'Tento panel není dostupný.')
                # Modal must be the initial response; fresh permissions checked on submit.
                await i.response.send_modal(Draft(self.uid,self.cid))
        @group.command(name='fronta',description='Nové veřejné zdroje k redakčnímu posouzení')
        async def queue(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):
            await ack(i)
            keys=await services(i)
            if not keys:return await svc.respond(i,'Redakční fronta není dostupná.')
            rows=svc.store.queue(keys,strana)
            e=svc.embed('Polygon Observatory','Podněty z posledních 14 dnů. Nejde o automatické články. Vyber podnět níže pro otevření zdroje a formuláře.',0x92B6DA,'EDITORIAL / OBSERVATORY')
            for r in rows:
                e.add_field(name=f"#{r['id']} · "+safe(r['title'])[:200],value=SOURCES[r['feed']][0]+f" · <t:{r['published']}:D>",inline=False)
            if not rows:e.add_field(name='Žádné nové podněty',value='Fronta je prázdná. Stav zdrojů najdeš přes /observatory stav.')
            v=discord.ui.View(timeout=300)
            if rows:
                uid=i.user.id
                pick=discord.ui.Select(placeholder='Otevřít podnět',options=[discord.SelectOption(label=f"#{r['id']} · {r['title']}"[:100],description=SOURCES[r['feed']][0],value=str(r['id'])) for r in rows])
                async def opened(j):
                    if j.user.id!=uid or not eligible(j):return await svc.respond(j,'Podnět není dostupný.')
                    await ack(j)
                    try:r=svc.store.get(int(pick.values[0]))
                    except ValueError:return await svc.respond(j,'Podnět není dostupný.')
                    if not await allowed(j,SOURCES[r['feed']][1]):return await svc.respond(j,'Podnět není dostupný.')
                    await j.followup.send(embed=card(r),view=Actions(j.user.id,r['id']) if r['status']=='pending' else None,ephemeral=True,allowed_mentions=svc.none)
                pick.callback=opened;v.add_item(pick)
            kw=dict(embed=e,ephemeral=True,allowed_mentions=svc.none)
            if v.children:kw['view']=v
            await i.followup.send(**kw)
        @group.command(name='detail',description='Otevřít podnět a připravit nezávisle schvalovaný článek')
        async def detail(i:discord.Interaction,cislo:int):
            await ack(i)
            if not eligible(i):return await svc.respond(i,'Podnět není dostupný.')
            try:r=svc.store.get(cislo)
            except ValueError:return await svc.respond(i,'Podnět není dostupný.')
            if not await allowed(i,SOURCES[r['feed']][1]):return await svc.respond(i,'Podnět není dostupný.')
            await i.followup.send(embed=card(r),view=Actions(i.user.id,cislo) if r['status']=='pending' else None,ephemeral=True,allowed_mentions=svc.none)
        @group.command(name='odlozit',description='Odložit nerelevantní podnět s důvodem')
        async def dismiss(i:discord.Interaction,cislo:int,duvod:str):
            await ack(i)
            if not eligible(i):return await svc.respond(i,'Podnět není dostupný.')
            try:
                r=svc.store.get(cislo)
                if not await allowed(i,SOURCES[r['feed']][1]):raise ValueError('Podnět není dostupný.')
                svc.store.dismiss(cislo,i.user.id,duvod)
            except ValueError as exc:return await svc.respond(i,str(exc))
            await svc.respond(i,'Podnět byl odložen. Opakované načtení jej nevrátí do fronty.')
        @group.command(name='tyden',description='Redakční výběr podnětů z posledního dokončeného týdne')
        @app_commands.choices(zdroj=[app_commands.Choice(name=v[0],value=k) for k,v in SOURCES.items()])
        async def week(i:discord.Interaction,zdroj:app_commands.Choice[str],strana:app_commands.Range[int,1,10]=1):
            await ack(i)
            feed=zdroj.value
            if feed not in SOURCES or not await allowed(i,SOURCES[feed][1]):return await svc.respond(i,'Přehled není dostupný.')
            start,end=svc.store.digest_period()
            e=svc.embed('Observatory | Týdenní výběr',f'<t:{start}:D> – <t:{end-1}:D> · UTC\nVyber ID 1–5 položek a použij /observatory digest. Napiš vlastní český kontext a ověř originály. Nejde o úplný soupis.',0x92B6DA,'EDITORIAL / DIGEST')
            for r in svc.store.digest_items(feed)[(strana-1)*10:strana*10]:
                e.add_field(name=f"#{r['id']} · "+safe(r['title'])[:200],value=f"<t:{r['published']}:D> · {r['url']}",inline=False)
            if not e.fields:e.add_field(name='Žádné položky',value='Zkontroluj stav zdroje a období.')
            await i.followup.send(embed=e,ephemeral=True,allowed_mentions=svc.none)
        @group.command(name='digest',description='Předat týdenní výběr s vlastní analýzou k nezávislému schválení')
        @app_commands.choices(zdroj=[app_commands.Choice(name=v[0],value=k) for k,v in SOURCES.items()])
        async def digest(i:discord.Interaction,zdroj:app_commands.Choice[str],cisla:str,kontext:str):
            await ack(i)
            feed=zdroj.value
            if not svc.enabled or feed not in SOURCES or not await allowed(i,SOURCES[feed][1]):return await svc.respond(i,'Přehled není dostupný; ověř aktivaci zdroje a oprávnění.')
            try:
                parts=cisla.replace(',',' ').split()
                if len(cisla)>100 or not 1<=len(parts)<=5 or any(not p.isascii() or not p.isdecimal() or len(p)>12 for p in parts):raise ValueError('Zadej 1–5 čísel podnětů.')
                aid=svc.store.digest_create(feed,i.user.id,[int(p) for p in parts],kontext)
            except ValueError as exc:return await svc.respond(i,str(exc))
            await svc.respond(i,f'Týdenní přehled #{aid} je v /redakcni-fronta. Jiný redaktor musí zkontrolovat český kontext a všechny zdroje. Nic nebylo zveřejněno.')
        @group.command(name='stav',description='Stav veřejných zdrojů a posledního sběru')
        async def health(i:discord.Interaction):
            await ack(i)
            keys=await services(i)
            if not keys:return await svc.respond(i,'Přehled není dostupný.')
            e=svc.embed('Observatory | Stav','Automatický sběr '+('aktivní' if svc.enabled else 'vypnutý konfigurací')+'. Žádné automatické publikace.',0x92B6DA,'OPERATIONS / OBSERVATORY')
            health=svc.store.health()
            for k,(name,service,url) in SOURCES.items():
                if service not in keys:continue
                r=health.get(k)
                e.add_field(name=name,value=('Zatím nenačteno' if not r else f"Poslední pokus <t:{r['checked']}:R> · "+('chyba zdroje' if r['error'] else f"{r['imported']} nových podnětů")+(f"\nPoslední úspěch <t:{r['success']}:R>" if r['success'] else '')),inline=False)
            await i.followup.send(embed=e,ephemeral=True,allowed_mentions=svc.none)
        svc.bot.tree.add_command(group,guild=svc.guild)
        return group
