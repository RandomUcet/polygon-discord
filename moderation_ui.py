"""Private moderation interface with explicit confirmation and fresh authorization."""
import asyncio,datetime,logging,sqlite3
import discord
from discord import app_commands
from moderation import ACTIONS,STATUS,APPEALS,REMEDIES,Actor,validate,text
from design import command_links,validate_embed

LOG=logging.getLogger('polygon.moderation')
def register(bot,guild,roles,store,embed,respond,check_guild):
    group=app_commands.Group(name='moderace',description='Moderátorské případy, evidence a odvolání')
    none=discord.AllowedMentions.none();lock=asyncio.Lock()
    protected={roles[k] for k in ('Founder','Directorate','Administrator','Moderator','Community Manager','Core Team','Community Staff') if k in roles}
    staff={roles[k] for k in ('Administrator','Moderator') if k in roles}
    def member(i):return check_guild(i) and not i.user.bot and not i.user.pending
    def permitted(i):
        return member(i) and (i.user.id==i.guild.owner_id or bool(staff & {r.id for r in i.user.roles}) and i.user.guild_permissions.moderate_members)
    def administrator(i):
        return permitted(i) and (i.user.id==i.guild.owner_id or roles.get('Administrator') in {r.id for r in i.user.roles})
    def safe(s,limit=1000):
        return discord.utils.escape_mentions(discord.utils.escape_markdown(s,ignore_links=False)).replace('<','‹').replace('>','›')[:limit]
    async def current(g,*uids):
        # REST member.role IDs are authoritative; Member.roles is cache-backed
        # and silently omits roles the gateway cache does not know.
        fresh_guild=await asyncio.wait_for(bot.fetch_guild(g.id),timeout=10)
        if fresh_guild.id!=g.id or fresh_guild.owner_id!=g.owner_id:
            raise ValueError('Vlastnictví serveru se změnilo. Zkus to později.')
        fresh={r.id:r for r in await asyncio.wait_for(g.fetch_roles(),timeout=10)}
        if not ({g.id}|protected|staff)<=fresh.keys():
            raise ValueError('Chybí očekávané bezpečnostní role.')
        out=[]
        for uid in uids:
            m=await asyncio.wait_for(g.fetch_member(uid),timeout=10)
            raw=getattr(m,'_roles',None)
            if m.id!=uid or raw is None or not set(raw)<=fresh.keys():
                raise ValueError('Aktuální identitu nebo role člena nelze ověřit.')
            ids=set(raw)|{g.id}
            assigned=[fresh[rid] for rid in ids]
            # @everyone is always below every other role, even on equal position.
            top=max((-1,0) if r.id==g.id else (r.position,-r.id) for r in assigned)
            bits=0
            for r in assigned:bits|=r.permissions.value
            p=discord.Permissions(bits)
            out.append((m,Actor(m.id,top,bool(protected & ids),p.administrator,m.bot,p.moderate_members or p.administrator),ids))
        return out
    async def fresh_staff(i,admin=False,targets=()):
        if not (administrator(i) if admin else permitted(i)):raise ValueError('Oprávnění už není dostupné.')
        rows=await current(i.guild,i.user.id,*targets)
        m,a,ids=rows[0]
        if m.bot or m.pending or m.is_timed_out() or (m.id!=i.guild.owner_id and (not a.moderate or not (ids & staff) or (admin and roles.get('Administrator') not in ids))):
            raise ValueError('Oprávnění už není dostupné.')
        return rows
    async def verified(i,admin=False):
        if not (administrator(i) if admin else permitted(i)):return False
        if not i.response.is_done():await i.response.defer(ephemeral=True,thinking=True)
        try:await fresh_staff(i,admin);return True
        except (ValueError,discord.HTTPException,asyncio.TimeoutError):return False
    async def send_private(i,*args,**kwargs):
        kwargs.update(ephemeral=True,allowed_mentions=none)
        if i.response.is_done():await i.followup.send(*args,**kwargs)
        else:await i.response.send_message(*args,**kwargs)
    def case_card(r,private=False):
        e=embed(f"Moderátorský případ #{r['id']}",'Záznam rozhodnutí Polygonu. Nejde o veřejné označení člena.',0xE18484,'OPERATIONS / MODERATION')
        e.add_field(name='Opatření',value=ACTIONS[r['kind']]+(f" · {r['minutes']} min" if r['minutes'] else ''))
        remedy=store.remedy(r['id'])
        e.add_field(name='Stav',value=REMEDIES[remedy['outcome']] if remedy else STATUS[r['status']])
        e.add_field(name='Důvod sdílený s členem',value=safe(r['reason']),inline=False)
        e.add_field(name='Datum evidence',value=f"<t:{r['created']}:F>",inline=False)
        if private:e.add_field(name='Interní identifikátory',value=f"Člen {r['target']} · moderátor {r['actor']}",inline=False)
        a=store.get_appeal(r['id'])
        if a:
            e.add_field(name='Odvolání',value=APPEALS[a['status']],inline=False)
            e.add_field(name='Odůvodnění odvolání',value=safe(a['reason']),inline=False)
            if a['decision']:e.add_field(name='Rozhodnutí',value=safe(a['decision']),inline=False)
        if a and a['status']=='accepted':
            remedy=store.remedy(r['id'])
            e.add_field(name='Náprava',value=(REMEDIES[remedy['outcome']]+'\n'+safe(remedy['note'],500)) if remedy else 'Čeká na samostatné dokončení nápravy. Uznání odvolání samo nemění timeout.',inline=False)
        return e
    class Confirm(discord.ui.View):
        def __init__(self,uid,operation):
            super().__init__(timeout=180);self.uid=uid;self.operation=operation;self.used=False
        @discord.ui.button(label='Potvrdit rozhodnutí',style=discord.ButtonStyle.danger)
        async def confirm(self,i,button):
            if self.used or i.user.id!=self.uid or not member(i):return await respond(i,'Toto potvrzení není dostupné.')
            self.used=True;self.stop();await i.response.defer(ephemeral=True,thinking=True)
            try:
                async with lock:msg=await self.operation(i)
            except ValueError as exc:msg=str(exc)
            except (discord.HTTPException,asyncio.TimeoutError):msg='Discord nedovolil operaci ověřit. Zkontroluj stav případu, neopakuj akci naslepo.'
            await i.followup.send(msg,ephemeral=True,allowed_mentions=none)
        @discord.ui.button(label='Zrušit',style=discord.ButtonStyle.secondary)
        async def cancel(self,i,button):
            if self.used or i.user.id!=self.uid:return await respond(i,'Toto potvrzení není dostupné.')
            self.used=True;self.stop();await i.response.edit_message(content='Rozhodnutí zrušeno.',embed=None,view=None)
    @group.command(name='zasah',description='Připravit evidované varování nebo dočasný timeout')
    @app_commands.choices(opatreni=[app_commands.Choice(name=v,value=k) for k,v in ACTIONS.items()])
    @app_commands.describe(duvod='Důvod viditelný dotčenému členovi; bez citlivých údajů',minuty='0 pro varování, 1–1440 pro timeout')
    async def sanction(i:discord.Interaction,clen:discord.Member,opatreni:app_commands.Choice[str],duvod:str,minuty:app_commands.Range[int,0,1440]=0):
        if not permitted(i):return await respond(i,'Moderátorské centrum není dostupné.')
        try:
            reason=text(duvod)
            kind=opatreni.value
            if (kind=='warning' and minuty!=0) or (kind=='timeout' and not 1<=minuty<=1440):raise ValueError('Varování má délku 0, timeout 1 až 1440 minut.')
        except ValueError as exc:return await respond(i,str(exc))
        uid=clen.id
        async def operation(j):
            (am,a,_),(tm,t,_),(bm,b,_)=await fresh_staff(j,targets=(uid,bot.user.id))
            if tm.pending or not bm.bot:raise ValueError('Identita nebo členství cíle či bota není ověřeno.')
            validate(a,t,b,j.guild.owner_id,kind,minuty,tm.is_timed_out())
            r=store.create(uid,j.user.id,kind,minuty,reason)
            if kind=='warning':return f"Varování #{r['id']} je evidováno. Člen je najde přes /moderace moje; žádná DM nebyla odeslána."
            confirmed=False
            try:
                until=discord.utils.utcnow()+datetime.timedelta(minutes=minuty)
                await asyncio.wait_for(tm.timeout(until,reason=f"POLYGON case #{r['id']}"),timeout=15)
                checked=await asyncio.wait_for(j.guild.fetch_member(uid),timeout=10)
                observed=checked.timed_out_until
                confirmed=checked.id==uid and observed is not None and abs((observed-until).total_seconds())<=5
            except asyncio.CancelledError:
                store.finish(r['id'],False)
                raise
            except Exception:
                LOG.warning('Moderation timeout case %s requires reconciliation',r['id'])
            store.finish(r['id'],confirmed)
            return f"Případ #{r['id']}: "+('timeout potvrzen.' if confirmed else 'zásah není ověřen. Správce musí zkontrolovat audit Discordu; bot jej nebude automaticky opakovat.')
        e=embed('Připravovaný moderátorský zásah','Před potvrzením zkontroluj pravidla, přiměřenost opatření a dostupné důkazy. Bot znovu ověří oprávnění a hierarchii.',0xE18484,'OPERATIONS / DECISION')
        e.add_field(name='Dotčený člen',value=f'<@{uid}> · {uid}',inline=False)
        e.add_field(name='Opatření',value=ACTIONS.get(opatreni.value,'Neplatné')+(f' · {minuty} min' if minuty else ''),inline=False)
        e.add_field(name='Důvod pro člena',value=safe(reason),inline=False)
        e.add_field(name='Soukromí',value='Důvod se ukládá do neveřejné evidence a uvidí jej dotčený člen. Neuváděj identitu oznamovatele, soukromé zprávy ani citlivé údaje.',inline=False)
        await i.response.send_message(embed=e,view=Confirm(i.user.id,operation),ephemeral=True,allowed_mentions=none)
    QUEUES={'all':'Všechny cizí případy','appeals':'Odvolání k nezávislému posouzení','uncertain':'Zásahy k ověření','remedies':'Uznaná odvolání – náprava'}
    def read_rows(i,queue,page=1,before=None,case_id=None):
        scope={'target':i.user.id} if queue is None else {'queue':queue,'viewer':i.user.id}
        return store.listing(**scope,page=page,before=before,case_id=case_id)
    def queue_card(rows,queue,page,before):
        title='Moje moderátorské případy' if queue is None else 'Moderátorské centrum'
        e=embed(title,(QUEUES[queue] if queue else 'Vlastní evidovaná opatření')+f' · strana {page}. Vyber případ nebo pokračuj ke starším záznamům.',0xE18484,'OPERATIONS / MODERATION')
        for r in rows:
            remedy=store.remedy(r['id'])
            a=store.get_appeal(r['id'])
            state=REMEDIES[remedy['outcome']] if remedy else APPEALS[a['status']] if a else STATUS[r['status']]
            if a and a['status']=='accepted' and not remedy:state='Uznané odvolání · čeká na nápravu'
            e.add_field(name=f"#{r['id']} · {ACTIONS[r['kind']]}",value=f"{state} · <t:{r['created']}:R>",inline=False)
        if not rows:e.add_field(name='Žádné položky',value='V tomto přehledu nejsou další záznamy.',inline=False)
        return validate_embed(e)
    async def show_queue(i,queue,page=1,before=None,checked=False):
        if not member(i) or (queue is not None and not checked and not await verified(i)):
            return await respond(i,'Přehled není dostupný.')
        try:rows=read_rows(i,queue,page,before)
        except (ValueError,sqlite3.Error):return await respond(i,'Evidenci nelze ověřit.')
        await send_private(i,embed=queue_card(rows,queue,page,before),view=CaseQueue(i.user.id,queue,page,before,rows))
    class CaseQueue(discord.ui.View):
        def __init__(self,uid,queue,page,before,rows):
            super().__init__(timeout=300);self.uid=uid;self.used=False
            async def allowed(i):
                if self.used or i.user.id!=uid or not member(i):
                    await respond(i,'Tento přehled není dostupný.');return False
                if queue is not None and not await verified(i):
                    await respond(i,'Oprávnění již není dostupné.');return False
                return True
            if rows:
                ids={r['id'] for r in rows}
                pick=discord.ui.Select(placeholder='Otevřít případ',options=[discord.SelectOption(label=f"#{r['id']} · {ACTIONS[r['kind']]}",value=str(r['id'])) for r in rows])
                async def selected(i):
                    if not await allowed(i):return
                    try:
                        cid=int(pick.values[0])
                        if cid not in ids:raise ValueError()
                        matches=read_rows(i,queue,case_id=cid)
                        if not matches:return await respond(i,'Případ již není v této frontě. Obnov přehled.')
                        card=detail_card(matches[0],queue is not None,i.user.id)
                    except (ValueError,sqlite3.Error,IndexError):return await respond(i,'Případ nelze ověřit.')
                    self.used=True;self.stop()
                    back=discord.ui.View(timeout=300)
                    button=discord.ui.Button(label='Zpět do přehledu',style=discord.ButtonStyle.secondary)
                    async def return_queue(j):
                        if j.user.id!=uid or not member(j):return await respond(j,'Tento přehled není dostupný.')
                        back.stop();await show_queue(j,queue,page,before)
                    button.callback=return_queue;back.add_item(button)
                    await send_private(i,embed=card,view=back)
                pick.callback=selected;self.add_item(pick)
            refresh=discord.ui.Button(label='Obnovit',style=discord.ButtonStyle.secondary,row=1)
            async def reload(i):
                if not await allowed(i):return
                self.used=True;self.stop();await show_queue(i,queue,page,before,checked=True)
            refresh.callback=reload;self.add_item(refresh)
            if len(rows)==10:
                older=discord.ui.Button(label='Starší případy',style=discord.ButtonStyle.secondary,row=1)
                async def next_page(i):
                    if not await allowed(i):return
                    self.used=True;self.stop();await show_queue(i,queue,1,rows[-1]['id'],checked=True)
                older.callback=next_page;self.add_item(older)
    @group.command(name='moje',description='Soukromý přehled vlastních evidovaných opatření')
    async def mine(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1,pred:int|None=None):
        await show_queue(i,None,strana,pred)
    @group.command(name='fronta',description='Neveřejný přehled případů a odvolání pro moderátory')
    @app_commands.choices(typ=[app_commands.Choice(name=v,value=k) for k,v in QUEUES.items()])
    async def queue(i:discord.Interaction,typ:app_commands.Choice[str],strana:app_commands.Range[int,1,100]=1,pred:int|None=None):
        await show_queue(i,typ.value,strana,pred)
    def detail_card(r,staff_view,uid):
        own=r['target']==str(uid)
        e=case_card(r,staff_view and not own)
        if staff_view and not own:
            n=store.linked_ticket_count(r['id'])
            if n:e.add_field(name='Propojená bezpečnostní hlášení',value=f'{n} · identita oznamovatelů a ID ticketů nejsou v tomto detailu zveřejněny.',inline=False)
            history=store.history(r['id'])
            e.add_field(name='Audit (poslední události)',value='\n'.join(f"<t:{x['created']}:R> · {x['event']} · {x['actor']}" for x in history[:10])[:1024] or 'Bez záznamů',inline=False)
            a=store.get_appeal(r['id'])
            if a and a['status']=='pending' and str(uid)!=r['actor']:action='**/moderace posoudit**'
            elif a and a['status']=='accepted' and not store.remedy(r['id']) and str(uid)!=r['actor']:action='**/moderace naprava**'
            elif r['status']=='uncertain':action='**/moderace overit** — pouze správce po kontrole auditu.'
            elif r['status']=='executing':action='Probíhá zásah. Neopakuj jej.'
            else:action='Evidence je dostupná k nahlédnutí.'
            e.add_field(name='Další postup',value=command_links(action,getattr(bot,'command_ids',{})),inline=False)
        else:e.add_field(name='Nesouhlasíš?',value='Použij /moderace odvolani. Vysvětli, co má tým znovu posoudit. Při omezení přístupu můžeš kontaktovat vedení nebo využít ticket po skončení timeoutu.',inline=False)
        return validate_embed(e)
    @group.command(name='detail',description='Detail vlastního případu nebo moderátorské evidence')
    async def detail(i:discord.Interaction,cislo:int):
        if not member(i):return await respond(i,'Případ není dostupný.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Případ není dostupný.')
        staff_view=await verified(i) if permitted(i) else False
        own=r['target']==str(i.user.id)
        if (own and r['status']!='applied') or (not own and not staff_view):return await respond(i,'Případ není dostupný.')
        await send_private(i,embed=detail_card(r,staff_view,i.user.id))
    @group.command(name='odvolani',description='Podat odvolání proti vlastnímu evidovanému opatření')
    async def appeal(i:discord.Interaction,cislo:int,duvod:str):
        if not member(i):return await respond(i,'Případ není dostupný.')
        try:
            reason=text(duvod,1000);r=store.get(cislo)
            if r['target']!=str(i.user.id) or r['status']!='applied':raise ValueError('Případ není dostupný pro odvolání.')
            if store.get_appeal(cislo):raise ValueError('K případu již existuje odvolání.')
        except ValueError as exc:return await respond(i,str(exc))
        async def operation(j):
            store.appeal(cislo,j.user.id,reason)
            return 'Odvolání uloženo. Posoudí je jiný moderátor. Stav zjistíš přes /moderace detail; nejde o nepřetržitou pohotovost.'
        e=embed(f'Odvolání k případu #{cislo}',safe(reason),0x92B6DA,'COMMUNITY / APPEAL')
        e.add_field(name='Co bude následovat',value='Odvolání uvidí pověření moderátoři. Nepřidávej citlivé údaje. Podání samo nezruší opatření.',inline=False)
        await i.response.send_message(embed=e,view=Confirm(i.user.id,operation),ephemeral=True,allowed_mentions=none)
    @group.command(name='posoudit',description='Nezávisle posoudit odvolání; zásah se automaticky nemění')
    async def review(i:discord.Interaction,cislo:int,uznat:bool,duvod:str):
        if not await verified(i):return await respond(i,'Přehled není dostupný.')
        try:
            note=text(duvod,1000);r=store.get(cislo);a=store.get_appeal(cislo)
            if str(i.user.id) in (r['target'],r['actor']) or not a or a['status']!='pending':raise ValueError('Odvolání musí posoudit nezávislý moderátor.')
        except ValueError as exc:return await respond(i,str(exc))
        async def operation(j):
            await fresh_staff(j);store.decide(cislo,j.user.id,uznat,note)
            return 'Rozhodnutí uloženo. Dokonči nápravu přes /moderace naprava; případný timeout se automaticky neruší.' if uznat else 'Rozhodnutí uloženo; člen jej uvidí v detailu případu.'
        e=case_card(r,True)
        e.add_field(name='Připravované rozhodnutí',value=('Uznat' if uznat else 'Potvrdit opatření')+'\n'+safe(note),inline=False)
        await send_private(i,'Potvrzením uložíš odůvodnění viditelné členovi. Nezměníš tím automaticky Discord sankci.',embed=e,view=Confirm(i.user.id,operation))
    @group.command(name='naprava',description='Nezávisle uzavřít nápravu uznaného odvolání po ověření')
    async def remedy(i:discord.Interaction,cislo:int,duvod:str):
        if not await verified(i):return await respond(i,'Tato operace není dostupná.')
        try:
            note=text(duvod);r=store.remedy_candidate(cislo,i.user.id)
        except ValueError as exc:return await respond(i,str(exc))
        async def operation(j):
            await fresh_staff(j)
            row=store.remedy_candidate(cislo,j.user.id)
            if row['kind']=='timeout':
                # Read only; never clear a potentially unrelated Discord timeout.
                uid=int(row['target'])
                checked=await asyncio.wait_for(j.guild.fetch_member(uid),timeout=10)
                if checked.id!=uid or checked.bot or checked.pending:
                    raise ValueError('Identitu člena nelze ověřit.')
                until=checked.timed_out_until
                if checked.is_timed_out() or (until is not None and until>discord.utils.utcnow()):
                    raise ValueError('Člen má stále aktivní timeout. Ověř audit a případnou nápravu proveď ručně; bot jej nezruší.')
                outcome='timeout_inactive'
            else:outcome='warning_invalidated'
            store.complete_remedy(cislo,j.user.id,outcome,note)
            return 'Náprava uložena do evidence. Discord nebyl změněn; člen uvidí výsledek ve svém případu.'
        e=case_card(r,True)
        e.add_field(name='Odůvodnění nápravy pro člena',value=safe(note,500),inline=False)
        await send_private(i,'Potvrzením zneplatníš evidované varování nebo doložíš, že člen již nemá aktivní timeout. Příkaz timeout nemění ani neprokazuje, kdo jej odstranil.',embed=e,view=Confirm(i.user.id,operation))
    @group.command(name='overit',description='Správce ručně uzavře nejistý zásah po kontrole Discord auditu')
    async def reconcile(i:discord.Interaction,cislo:int,provedeno:bool,duvod:str):
        if not await verified(i,True):return await respond(i,'Tato operace je dostupná správci.')
        try:
            note=text(duvod);r=store.get(cislo)
            if r['status']!='uncertain' or r['target']==str(i.user.id):raise ValueError('Případ vyžaduje ruční kontrolu jiným správcem.')
        except ValueError as exc:return await respond(i,str(exc))
        async def operation(j):
            await fresh_staff(j,True);store.reconcile(cislo,j.user.id,provedeno,note)
            return 'Ruční ověření uloženo. Bot neposlal nový zásah.'
        await send_private(i,'Ověř audit Discordu a skutečný stav člena. Potvrzení pouze změní evidenci, neprovede nový timeout.',embed=case_card(r,True),view=Confirm(i.user.id,operation))
    bot.tree.add_command(group,guild=guild)
    return group
