"""Event catalogue and registration within the existing calendar access boundary."""
import discord,time,json,logging
from pathlib import Path
from discord import app_commands
from events import TYPES,STATES,parse_time

def register(bot,guild,roles,channels,store,embed,respond,check_guild):
    group=app_commands.Group(name='akce',description='Bezplatné akce Polygonu a registrace účastníků')
    none=discord.AllowedMentions.none()
    team={roles[k] for k in ('Events Team','Community Manager','Administrator') if k in roles}
    def read(i):
        if not check_guild(i) or i.user.bot or i.user.pending:return False
        c=i.guild.get_channel(channels.get('events',0))
        return isinstance(c,discord.TextChannel) and c.permissions_for(i.user).view_channel
    def eligible(i):return read(i) and not i.user.is_timed_out()
    def staff(i):return eligible(i) and (i.user.id==i.guild.owner_id or bool(team & {r.id for r in i.user.roles}))
    def admin(i):return staff(i) and (i.user.id==i.guild.owner_id or roles.get('Administrator') in {r.id for r in i.user.roles})
    def safe(s,n=2000):
        return discord.utils.escape_mentions(discord.utils.escape_markdown(s,ignore_links=False)).replace('<','‹').replace('>','›')[:n]
    def card(r,uid):
        e=embed(f"#{r['id']} · "+safe(r['title'],200),safe(r['body']),0xC2AFE8,'COMMUNITY / EVENTS')
        e.add_field(name='Typ',value=TYPES[r['kind']])
        e.add_field(name='Stav',value=('Registrace uzavřena · akce probíhá / skončila' if r['status']=='open' and r['starts']<=time.time() else STATES[r['status']]))
        e.add_field(name='Termín',value=f"<t:{r['starts']}:F> – <t:{r['ends']}:F>",inline=False)
        e.add_field(name='Místo / forma',value=safe(r['place'],300),inline=False)
        c=store.counts(r['id'])
        e.add_field(name='Kapacita',value=f"{c['confirmed']}/{r['capacity']} · čeká {c['waiting']}")
        e.add_field(name='Cena',value='Zdarma')
        own=store.registration(r['id'],uid)
        e.add_field(name='Tvoje registrace',value=('Akce byla zrušena; registrace již neplatí' if r['status']=='cancelled' else {'confirmed':'Rezervované místo','waiting':'Čekací listina',None:'Nepřihlášen/a'}[own]),inline=False)
        if r['note']:e.add_field(name='Informace pořadatele',value=safe(r['note'],1000),inline=False)
        return e
    class RSVP(discord.ui.View):
        def __init__(self,uid,eid):
            super().__init__(timeout=180);self.uid=uid;self.eid=eid
        async def act(self,i,join):
            if i.user.id!=self.uid or not eligible(i):return await respond(i,'Registrace není dostupná.')
            try:
                if join:
                    status=store.join(self.eid,i.user.id)
                    msg='Máš rezervované místo.' if status=='confirmed' else 'Jsi na čekací listině. Při uvolnění místa postupuje nejstarší čekající registrace. Stav sleduj přes /akce moje.'
                else:
                    store.leave(self.eid,i.user.id);msg='Registrace byla odebrána. Případné uvolněné místo se přidělí prvnímu čekajícímu.'
            except ValueError as exc:return await respond(i,str(exc))
            await i.response.edit_message(content=msg,embed=card(store.get(self.eid),i.user.id),view=self,allowed_mentions=none)
        @discord.ui.button(label='Přihlásit se',style=discord.ButtonStyle.success)
        async def join(self,i,button):await self.act(i,True)
        @discord.ui.button(label='Odhlásit se',style=discord.ButtonStyle.secondary)
        async def leave(self,i,button):await self.act(i,False)
    class Confirm(discord.ui.View):
        def __init__(self,uid,op):
            super().__init__(timeout=180);self.uid=uid;self.op=op;self.used=False
        @discord.ui.button(label='Potvrdit rozhodnutí',style=discord.ButtonStyle.primary)
        async def confirm(self,i,button):
            if self.used or i.user.id!=self.uid or not staff(i):return await respond(i,'Potvrzení není dostupné.')
            self.used=True;self.stop()
            try:msg=self.op(i)
            except ValueError as exc:return await respond(i,str(exc))
            await i.response.edit_message(content=msg,embed=None,view=None,allowed_mentions=none)
        @discord.ui.button(label='Zrušit',style=discord.ButtonStyle.secondary)
        async def cancel(self,i,button):
            if self.used or i.user.id!=self.uid:return await respond(i,'Potvrzení není dostupné.')
            self.used=True;self.stop();await i.response.edit_message(content='Změna zrušena.',embed=None,view=None)
    class Intake(discord.ui.Modal,title='Připrav komunitní akci'):
        heading=discord.ui.TextInput(label='Název',max_length=100)
        body=discord.ui.TextInput(label='Program, cílová skupina a příprava',style=discord.TextStyle.paragraph,max_length=1200)
        place=discord.ui.TextInput(label='Veřejné místo / forma (bez tajných odkazů)',max_length=150)
        start=discord.ui.TextInput(label='Začátek s časovým posunem',placeholder='2027-01-15T17:00+01:00',max_length=35)
        end=discord.ui.TextInput(label='Konec s časovým posunem',placeholder='2027-01-15T19:00+01:00',max_length=35)
        def __init__(self,uid,kind,capacity):
            super().__init__(timeout=300);self.uid=uid;self.kind=kind;self.capacity=capacity
        async def on_submit(self,i):
            if i.user.id!=self.uid or not staff(i):return await respond(i,'Formulář není dostupný.')
            try:r=store.create(i.user.id,self.kind,self.heading.value,self.body.value,self.place.value,parse_time(self.start.value),parse_time(self.end.value),self.capacity)
            except ValueError as exc:return await respond(i,str(exc))
            await i.response.send_message('Koncept je uložený. Jiný pořadatel jej musí zkontrolovat a zveřejnit přes /akce schvalit.',embed=card(r,i.user.id),ephemeral=True,allowed_mentions=none)
    @group.command(name='pripravit',description='Připravit koncept bezplatné komunitní akce')
    @app_commands.choices(typ=[app_commands.Choice(name=v,value=k) for k,v in TYPES.items()])
    async def create(i:discord.Interaction,typ:app_commands.Choice[str],kapacita:app_commands.Range[int,1,250]):
        if not staff(i):return await respond(i,'Příprava akce je dostupná pořadatelskému týmu.')
        await i.response.send_modal(Intake(i.user.id,typ.value,kapacita))
    @group.command(name='schvalit',description='Nezávisle schválit a zpřístupnit budoucí akci')
    async def publish(i:discord.Interaction,cislo:int):
        if not staff(i):return await respond(i,'Akce není dostupná.')
        try:
            r=store.get(cislo)
            if r['status']!='draft' or r['author']==str(i.user.id) or r['starts']<=time.time():raise ValueError('Schválit lze pouze budoucí koncept jiného pořadatele.')
        except ValueError as exc:return await respond(i,str(exc))
        def op(j):
            store.publish(cislo,j.user.id);return 'Akce je dostupná v /akce prehled. Registrace je otevřena.'
        await i.response.send_message('Ověř termín, kapacitu, bezpečnost místa, bezplatnost a přístupnost programu. Informace budou dostupné členům s přístupem do kalendáře.',embed=card(r,i.user.id),view=Confirm(i.user.id,op),ephemeral=True,allowed_mentions=none)
    async def listing(i,mode,page):
        if not read(i) or (mode in ('draft','organizer') and not staff(i)):return await respond(i,'Přehled není dostupný.')
        rows=store.listing(mode,i.user.id,page)
        e=embed({'public':'Kalendář Polygonu','mine':'Moje registrace','draft':'Koncepty ke schválení','organizer':'Moje připravené akce'}[mode],f'Strana {page} · /akce detail zobrazí program a registraci.',0xC2AFE8,'COMMUNITY / EVENTS')
        for r in rows:
            c=store.counts(r['id'])
            e.add_field(name=f"#{r['id']} · "+safe(r['title'],200),value=f"<t:{r['starts']}:f> · {STATES[r['status']]} · {c['confirmed']}/{r['capacity']}"+('\nTvoje registrace: '+('místo' if store.registration(r['id'],i.user.id)=='confirmed' else 'čekací listina') if mode=='mine' else ''),inline=False)
        if not rows:e.add_field(name='Žádné položky',value='Na této straně není žádná akce.',inline=False)
        await i.response.send_message(embed=e,ephemeral=True,allowed_mentions=none)
    @group.command(name='prehled',description='Nadcházející schválené akce')
    async def upcoming(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await listing(i,'public',strana)
    @group.command(name='moje',description='Tvoje registrace včetně čekací listiny')
    async def mine(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await listing(i,'mine',strana)
    @group.command(name='fronta',description='Koncepty akcí čekající na kontrolu')
    async def queue(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await listing(i,'draft',strana)
    @group.command(name='poradam',description='Přehled akcí, které jsi připravil/a')
    async def organizer(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await listing(i,'organizer',strana)
    @group.command(name='detail',description='Program, kapacita a soukromá registrace')
    async def detail(i:discord.Interaction,cislo:int):
        if not read(i):return await respond(i,'Akce není dostupná.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Akce není dostupná.')
        if r['status']=='draft' and not staff(i):return await respond(i,'Akce není dostupná.')
        if r['status']=='cancelled' and r['reviewer'] is None and not staff(i):return await respond(i,'Akce není dostupná.')
        kw={'embed':card(r,i.user.id),'ephemeral':True,'allowed_mentions':none}
        if r['status']=='open' and r['starts']>time.time() and eligible(i):
            kw.update(view=RSVP(i.user.id,cislo),content='Registrací souhlasíš s evidencí svého Discord ID a stavu registrace pro pořadatele. Účast je dobrovolná a zdarma. Stav kontroluj přes /akce moje. Dobrovolná soukromá upozornění nastavíš přes /akce upozorneni.')
        await i.response.send_message(**kw)
    @group.command(name='ucastnici',description='Neveřejný seznam registrací pro pořadatele akce')
    async def roster(i:discord.Interaction,cislo:int,strana:app_commands.Range[int,1,100]=1):
        if not staff(i):return await respond(i,'Přehled není dostupný.')
        try:
            r=store.get(cislo)
            if r['author']!=str(i.user.id) and not admin(i):raise ValueError('Přehled není dostupný.')
        except ValueError as exc:return await respond(i,str(exc))
        e=embed('Registrace | '+safe(r['title'],200),f'Strana {strana} · neveřejné údaje pro organizaci akce; nejde o evidenci skutečné docházky.',0xC2AFE8,'OPERATIONS / EVENTS')
        rows=store.roster(cislo,strana)
        e.add_field(name='Účastníci',value='\n'.join(f"<@{x['member']}> · "+('Místo' if x['status']=='confirmed' else 'Čeká') for x in rows) or 'Bez registrací',inline=False)
        await i.response.send_message(embed=e,ephemeral=True,allowed_mentions=none)
    @group.command(name='ukoncit',description='Zrušit akci nebo ji po termínu ukončit s důvodem')
    @app_commands.choices(stav=[app_commands.Choice(name='Zrušit',value='cancelled'),app_commands.Choice(name='Ukončit po termínu',value='finished')])
    async def close(i:discord.Interaction,cislo:int,stav:app_commands.Choice[str],duvod:str):
        if not staff(i):return await respond(i,'Akce není dostupná.')
        try:
            r=store.get(cislo)
            if r['author']!=str(i.user.id) and not admin(i):raise ValueError('Akci spravuje pořadatel nebo správce.')
        except ValueError as exc:return await respond(i,str(exc))
        def op(j):
            r=store.close(cislo,j.user.id,stav.value,duvod,admin(j));return 'Stav akce: '+STATES[r['status']]+'. Registrace zůstávají v neveřejné evidenci.'
        await i.response.send_message('Potvrzením změníš stav akce. Přihlášení k dobrovolným upozorněním mohou dostat DM, je-li doručování aktivní. Pořadatel stále musí změnu oznámit.',embed=card(r,i.user.id),view=Confirm(i.user.id,op),ephemeral=True,allowed_mentions=none)
    class EventsPanel(discord.ui.View):
        def __init__(self):super().__init__(timeout=None)
        @discord.ui.button(label='Nadcházející akce',style=discord.ButtonStyle.primary,custom_id='polygon:events:upcoming:v1')
        async def upcoming(self,i,button):await listing(i,'public',1)
        @discord.ui.button(label='Moje registrace',style=discord.ButtonStyle.secondary,custom_id='polygon:events:mine:v1')
        async def mine(self,i,button):await listing(i,'mine',1)
    bot.tree.add_command(group,guild=guild)
    return group,EventsPanel

PANEL_IDS={'polygon:events:upcoming:v1','polygon:events:mine:v1'}
FOOTERS={'POLYGON / FOUNDATION / EVENTS','POLYGON / EVENTS'}
async def sync_events_panel(g,installer,channel_id,view_factory):
    """Only update components on the exact existing managed calendar message."""
    try:
        if not channel_id:return 'not-configured'
        state=json.loads((Path(installer)/'state'/f'{g.id}-server.json').read_text())
        mid=state.get('messages',{}).get('events')
        if not mid:return 'not-configured'
        if str(state.get('channels',{}).get('events'))!=str(channel_id):return 'state-mismatch'
        ch=g.get_channel(channel_id)
        if not isinstance(ch,discord.TextChannel) or ch.guild.id!=g.id:return 'channel-unavailable'
        m=await ch.fetch_message(int(mid))
        if m.author.id!=g.me.id or m.webhook_id is not None or not any(e.footer.text in FOOTERS for e in m.embeds):return 'unmanaged-message'
        if any(not getattr(row,'children',None) for row in m.components):return 'custom-components-preserved'
        children=[child for row in m.components for child in row.children]
        ids={getattr(child,'custom_id',None) for child in children}
        if ids-PANEL_IDS or len(ids)!=len(children):return 'custom-components-preserved'
        if ids==PANEL_IDS:return 'already-current'
        await m.edit(view=view_factory(),allowed_mentions=discord.AllowedMentions.none())
        return 'updated'
    except (OSError,ValueError,TypeError,KeyError,AttributeError,discord.HTTPException):
        logging.getLogger('polygon.events').warning('Calendar panel unavailable; original message preserved')
        return 'unavailable'

