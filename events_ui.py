"""Event catalogue and registration within the existing calendar access boundary."""
import asyncio,discord,time,json,logging
from pathlib import Path
from discord import app_commands
from events import TYPES,STATES,parse_time
from permission_audit import Role,effective,missing
from permission_audit_ui import acl

def register(bot,guild,roles,channels,store,embed,respond,check_guild):
    group=app_commands.Group(name='akce',description='Bezplatné akce CYLAB a registrace účastníků')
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
        e=embed(f"#{r['id']} · "+safe(r['title'],200),safe(r['body']),0xE15C19,'COMMUNITY / EVENTS')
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
        e=embed({'public':'Kalendář CYLAB','mine':'Moje registrace','draft':'Koncepty ke schválení','organizer':'Moje připravené akce'}[mode],f'Strana {page} · Vyber akci níže pro program a registraci.',0xE15C19,'COMMUNITY / EVENTS')
        for r in rows:
            c=store.counts(r['id'])
            e.add_field(name=f"#{r['id']} · "+safe(r['title'],200),value=f"<t:{r['starts']}:f> · {STATES[r['status']]} · {c['confirmed']}/{r['capacity']}"+('\nTvoje registrace: '+('místo' if store.registration(r['id'],i.user.id)=='confirmed' else 'čekací listina') if mode=='mine' else ''),inline=False)
        if not rows:e.add_field(name='Žádné položky',value='Na této straně není žádná akce.',inline=False)
        v=discord.ui.View(timeout=300)
        if rows:
            uid=i.user.id
            pick=discord.ui.Select(placeholder='Otevřít detail akce',options=[discord.SelectOption(label=f"#{r['id']} · {r['title']}"[:100],description=STATES[r['status']],value=str(r['id'])) for r in rows])
            async def opened(j):
                if j.user.id!=uid or not read(j):return await respond(j,'Akce není dostupná.')
                try:r=store.get(int(pick.values[0]))
                except ValueError:return await respond(j,'Akce není dostupná.')
                if r['status']=='draft' and not staff(j):return await respond(j,'Akce není dostupná.')
                kw={'embed':card(r,j.user.id),'ephemeral':True,'allowed_mentions':none}
                if r['status']=='open' and r['starts']>time.time() and eligible(j):
                    kw.update(view=RSVP(j.user.id,r['id']),content='Registrací souhlasíš s evidencí svého Discord ID a stavu registrace pro pořadatele. Účast je dobrovolná a zdarma.')
                elif staff(j) and r['status']=='draft':
                    dv=discord.ui.View(timeout=180)
                    if r['author']!=str(j.user.id) and r['starts']>time.time():
                        ab=discord.ui.Button(label='Schválit a zveřejnit',style=discord.ButtonStyle.success)
                        async def app_cb(ev,eid=r['id']):
                            if ev.user.id!=uid or not staff(ev):return await respond(ev,'Akce není dostupná.')
                            try:cur=store.get(eid)
                            except ValueError:return await respond(ev,'Akce není dostupná.')
                            if cur['status']!='draft' or cur['author']==str(ev.user.id) or cur['starts']<=time.time():return await respond(ev,'Koncept už nelze schválit.')
                            def op(x):store.publish(eid,x.user.id);return 'Akce je dostupná v /akce prehled. Registrace je otevřena.'
                            await ev.response.send_message('Ověř termín, kapacitu, bezpečnost místa a bezplatnost programu.',embed=card(cur,ev.user.id),view=Confirm(ev.user.id,op),ephemeral=True,allowed_mentions=none)
                        ab.callback=app_cb;dv.add_item(ab)
                    if r['author']==str(j.user.id) or admin(j):
                        cb=discord.ui.Button(label='Zrušit koncept',style=discord.ButtonStyle.danger)
                        async def can_cb(ev,eid=r['id']):
                            if ev.user.id!=uid or not staff(ev):return await respond(ev,'Akce není dostupná.')
                            m=discord.ui.Modal(title=f'Zrušit akci #{eid}',timeout=300)
                            why=discord.ui.TextInput(label='Důvod zrušení',style=discord.TextStyle.paragraph,min_length=3,max_length=500)
                            m.add_item(why)
                            async def on_sub(s):
                                if s.user.id!=uid or not staff(s):return await respond(s,'Akce není dostupná.')
                                def op(x):res=store.close(eid,x.user.id,'cancelled',str(why).strip(),admin(x));return 'Stav akce: '+STATES[res['status']]
                                await s.response.send_message('Potvrdit zrušení konceptu akce?',view=Confirm(s.user.id,op),ephemeral=True,allowed_mentions=none)
                            m.on_submit=on_sub;await ev.response.send_modal(m)
                        cb.callback=can_cb;dv.add_item(cb)
                    if dv.children:kw['view']=dv
                await j.response.send_message(**kw)
            pick.callback=opened;v.add_item(pick)
        if page>1:
            pb=discord.ui.Button(label='Předchozí',style=discord.ButtonStyle.secondary,row=1)
            async def prev_cb(j):
                if j.user.id!=uid or not read(j):return await respond(j,'Přehled není dostupný.')
                await listing(j,mode,page-1)
            pb.callback=prev_cb;v.add_item(pb)
        if len(rows)==10 and page<100:
            nb=discord.ui.Button(label='Další',style=discord.ButtonStyle.secondary,row=1)
            async def next_cb(j):
                if j.user.id!=uid or not read(j):return await respond(j,'Přehled není dostupný.')
                await listing(j,mode,page+1)
            nb.callback=next_cb;v.add_item(nb)
        kw=dict(embed=e,ephemeral=True,allowed_mentions=none)
        if v.children:kw['view']=v
        await i.response.send_message(**kw)
    @group.command(name='prehled',description='Nadcházející schválené akce')
    async def upcoming(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await listing(i,'public',strana)
    async def native_listing(i,page):
        if not read(i):return await respond(i,'Kalendář není dostupný.')
        await i.response.defer(ephemeral=True,thinking=True)
        try:
            g=i.guild
            member,role_rows,channel_rows,events=await asyncio.wait_for(asyncio.gather(
                g.fetch_member(i.user.id),g.fetch_roles(),g.fetch_channels(),g.fetch_scheduled_events(with_counts=False)),timeout=15)
            raw=getattr(member,'_roles',None)
            fresh={r.id:Role(r.id,r.position,r.permissions.value) for r in role_rows}
            if member.id!=i.user.id or member.bot or member.pending or raw is None or not ({g.id}|set(raw))<=fresh.keys():raise ValueError('Členství nelze ověřit.')
            by_id={c.id:c for c in channel_rows}
            calendar=by_id.get(channels['events'])
            if not isinstance(calendar,discord.TextChannel) or calendar.guild.id!=g.id or missing(effective(fresh,g.id,raw,member.id,acl(calendar)),('view_channel',)):
                raise ValueError('Kalendář není dostupný.')
            now=discord.utils.utcnow();rows=[];seen=set()
            for event in events:
                if event.guild_id!=g.id or event.id in seen or event.privacy_level!=discord.PrivacyLevel.guild_only:continue
                if event.status not in (discord.EventStatus.scheduled,discord.EventStatus.active) or (event.end_time is not None and event.end_time<=now):continue
                if event.entity_type==discord.EntityType.external:
                    if event.channel_id is not None:continue
                    kind='Externí místo'
                elif event.entity_type in (discord.EntityType.voice,discord.EntityType.stage_instance):
                    c=by_id.get(event.channel_id)
                    expected=discord.VoiceChannel if event.entity_type==discord.EntityType.voice else discord.StageChannel
                    if not isinstance(c,expected) or c.guild.id!=g.id:continue
                    try:
                        ow=acl(c)
                        # Even staff see only community-visible events here.
                        if missing(effective(fresh,g.id,[],None,ow),('view_channel','connect')) or missing(effective(fresh,g.id,raw,member.id,ow),('view_channel','connect')):continue
                    except ValueError:continue
                    kind='Hlasová místnost' if event.entity_type==discord.EntityType.voice else 'Stage'
                else:continue
                if event.start_time is None or event.start_time.tzinfo is None:continue
                rows.append((event.start_time,event.id,safe(event.name,180),kind,event.status))
                seen.add(event.id)
            rows.sort(key=lambda r:(r[0],r[1]))
        except (discord.HTTPException,asyncio.TimeoutError,ValueError,TypeError,AttributeError,KeyError):
            return await respond(i,'Nativní kalendář Discordu nelze ověřit. Nejde o potvrzení, že žádné akce nejsou.')
        e=embed('Discord | Nativní akce',f'Strana {page} · události přímo z Discordu. Registrace, podmínky účasti a případná cena se řídí jejich pořadatelem. CYLAB zde nevytváří rezervace.',0xE15C19,'COMMUNITY / NATIVE EVENTS')
        for starts,eid,name,kind,status in rows[(page-1)*10:page*10]:
            e.add_field(name=name or 'Událost',value=f"{'Probíhá' if status==discord.EventStatus.active else 'Naplánováno'} · {kind} · <t:{int(starts.timestamp())}:f>\n[Otevřít v Discordu](https://discord.com/events/{g.id}/{eid})",inline=False)
        if not e.fields:e.add_field(name='Žádné položky',value='Na této straně nejsou ověřené dostupné nativní události.',inline=False)
        await i.followup.send(embed=e,ephemeral=True,allowed_mentions=none)
    @group.command(name='discord',description='Nativní naplánované události serveru přímo z Discordu')
    async def native(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):await native_listing(i,strana)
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
        e=embed('Registrace | '+safe(r['title'],200),f'Strana {strana} · neveřejné údaje pro organizaci akce; nejde o evidenci skutečné docházky.',0xE15C19,'OPERATIONS / EVENTS')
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
        @discord.ui.button(label='Discord akce',style=discord.ButtonStyle.secondary,custom_id='polygon:events:native:v1')
        async def native(self,i,button):await native_listing(i,1)
        @discord.ui.button(label='Moje registrace',style=discord.ButtonStyle.secondary,custom_id='polygon:events:mine:v1')
        async def mine(self,i,button):await listing(i,'mine',1)
    bot.tree.add_command(group,guild=guild)
    return group,EventsPanel

PANEL_IDS={'polygon:events:upcoming:v1','polygon:events:mine:v1','polygon:events:native:v1'}
FOOTERS={'POLYGON / FOUNDATION / EVENTS','POLYGON / EVENTS','CYLAB / FOUNDATION / EVENTS','CYLAB / EVENTS'}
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

