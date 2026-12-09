"""Private moderation interface with explicit confirmation and fresh authorization."""
import asyncio,datetime,logging,sqlite3
import discord
from discord import app_commands
from moderation import ACTIONS,STATUS,APPEALS,REMEDIES,REVERSALS,Actor,validate,text
from design import command_links,validate_embed
from core import MODERATION_STAFF

LOG=logging.getLogger('polygon.moderation')
EVENT_NAMES={
    'warning_recorded':'Varování evidováno',
    'timeout_requested':'Timeout připraven',
    'timeout_confirmed':'Timeout potvrzen',
    'timeout_uncertain':'Timeout neověřen',
    'kick_requested':'Kick připraven','kick_confirmed':'Kick potvrzen','kick_uncertain':'Kick neověřen',
    'ban_requested':'Ban připraven','ban_confirmed':'Ban potvrzen','ban_uncertain':'Ban neověřen',
    'unmute_requested':'Unmute připraven','unmute_confirmed':'Unmute potvrzen','unmute_uncertain':'Unmute neověřen',
    'unban_requested':'Unban připraven','unban_confirmed':'Unban potvrzen','unban_uncertain':'Unban neověřen',
    'restart_uncertain':'Přerušeno restartem',
    'manual_verified':'Ručně potvrzeno',
    'manual_not_applied':'Ručně označeno jako neprovedené',
    'appeal_submitted':'Podáno odvolání',
    'appeal_accepted':'Odvolání uznáno',
    'appeal_upheld':'Rozhodnutí potvrzeno',
    'safety_ticket_linked':'Propojeno s bezpečnostním ticketem',
    'safety_ticket_unlinked':'Odpojeno od bezpečnostního ticketu',
    'remedy_warning_invalidated':'Náprava: varování zneplatněno',
    'remedy_timeout_inactive':'Náprava: timeout neaktivní',
    'false_positive_retracted':'Zrušeno jako falešně pozitivní',
}
def register(bot,guild,roles,store,embed,respond,check_guild):
    group=app_commands.Group(name='moderace',description='Moderátorské případy, evidence a odvolání')
    none=discord.AllowedMentions.none();lock=asyncio.Lock()
    protected={roles[k] for k in ('Founder','Directorate','Administrator','Moderator','Community Manager','Core Team','Community Staff') if k in roles}
    staff={roles[k] for k in MODERATION_STAFF if k in roles}
    def member(i):return check_guild(i) and not i.user.bot and not i.user.pending
    def permitted(i):
        return member(i) and not i.user.is_timed_out() and (i.user.id==i.guild.owner_id or bool(staff & {r.id for r in i.user.roles}) and i.user.guild_permissions.moderate_members)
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
            out.append((m,Actor(m.id,top,bool(protected & ids),p.administrator,m.bot,p.moderate_members or p.administrator,p.kick_members,p.ban_members),ids))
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
        e=embed(f"Moderátorský případ #{r['id']}",'Záznam rozhodnutí CYLAB. Nejde o veřejné označení člena.',0xAB400D,'OPERATIONS / MODERATION')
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
    @app_commands.choices(opatreni=[app_commands.Choice(name=v,value=k) for k,v in ACTIONS.items() if k in ('warning','timeout')])
    @app_commands.describe(duvod='Důvod viditelný dotčenému členovi; bez citlivých údajů',minuty='0 pro varování, 1–1440 pro timeout')
    async def sanction(i:discord.Interaction,clen:discord.Member,opatreni:app_commands.Choice[str],duvod:str,minuty:app_commands.Range[int,0,1440]=0):
        if not permitted(i):return await respond(i,'Moderátorské centrum není dostupné.')
        try:
            reason=text(duvod)
            kind=opatreni.value
            if kind not in ('warning','timeout'):raise ValueError('Použij samostatný příkaz kick nebo ban.')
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
                await asyncio.wait_for(tm.timeout(until,reason=f"CYLAB case #{r['id']}"),timeout=15)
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
        e=embed('Připravovaný moderátorský zásah','Před potvrzením zkontroluj pravidla, přiměřenost opatření a dostupné důkazy. Bot znovu ověří oprávnění a hierarchii.',0xAB400D,'OPERATIONS / DECISION')
        e.add_field(name='Dotčený člen',value=f'<@{uid}> · {uid}',inline=False)
        e.add_field(name='Opatření',value=ACTIONS.get(opatreni.value,'Neplatné')+(f' · {minuty} min' if minuty else ''),inline=False)
        e.add_field(name='Důvod pro člena',value=safe(reason),inline=False)
        e.add_field(name='Soukromí',value='Důvod se ukládá do neveřejné evidence a uvidí jej dotčený člen. Neuváděj identitu oznamovatele, soukromé zprávy ani citlivé údaje.',inline=False)
        await i.response.send_message(embed=e,view=Confirm(i.user.id,operation),ephemeral=True,allowed_mentions=none)
    # Discoverable shortcuts share exactly the existing confirmation, evidence and REST checks.
    @group.command(name='mute',description='Dočasně omezit komunikaci člena (timeout)')
    @app_commands.describe(minuty='Délka omezení v minutách (1–1440)',duvod='Důvod omezení viditelný členovi')
    async def mute(i:discord.Interaction,clen:discord.Member,minuty:app_commands.Range[int,1,1440],duvod:str):
        await sanction.callback(i,clen,app_commands.Choice(name='Timeout',value='timeout'),duvod,minuty)
    @group.command(name='warn',description='Uložit evidované varování člena')
    async def warn(i:discord.Interaction,clen:discord.Member,duvod:str):
        await sanction.callback(i,clen,app_commands.Choice(name='Varování',value='warning'),duvod,0)
    async def removal(i,clen,duvod,kind):
        if not permitted(i):return await respond(i,'Moderátorské centrum není dostupné.')
        try:reason=text(duvod)
        except ValueError as exc:return await respond(i,str(exc))
        uid=clen.id
        async def operation(j):
            (am,a,_),(tm,t,_),(bm,b,_)=await fresh_staff(j,targets=(uid,bot.user.id))
            if tm.pending or not bm.bot:raise ValueError('Identita člena nebo bota není ověřena.')
            validate(a,t,b,j.guild.owner_id,kind,0)
            r=store.create(uid,j.user.id,kind,0,reason)
            confirmed=False
            try:
                audit_reason=f"CYLAB case #{r['id']}"
                if kind=='ban':
                    await asyncio.wait_for(tm.ban(reason=audit_reason,delete_message_seconds=0),timeout=15)
                    checked=await asyncio.wait_for(j.guild.fetch_ban(discord.Object(id=uid)),timeout=10)
                    confirmed=checked.user.id==uid
                else:
                    await asyncio.wait_for(tm.kick(reason=audit_reason),timeout=15)
                    try:await asyncio.wait_for(j.guild.fetch_member(uid),timeout=10)
                    except discord.NotFound as exc:confirmed=exc.code==10007
            except asyncio.CancelledError:
                store.finish(r['id'],False);raise
            except Exception:
                LOG.warning('Moderation removal case %s requires reconciliation',r['id'])
            store.finish(r['id'],confirmed)
            return f"Případ #{r['id']}: "+('zásah potvrzen.' if confirmed else 'zásah není ověřen. Zkontroluj audit Discordu; neopakuj akci naslepo.')
        e=embed('CYLAB | '+('Ban' if kind=='ban' else 'Kick'),'Před potvrzením ověř přiměřenost a důvod. Bot znovu načte role a hierarchii. Zprávy člena nemaže.',0xAB400D,'OPERATIONS / MODERATION')
        e.add_field(name='Člen',value=f'<@{uid}>',inline=False)
        e.add_field(name='Důvod',value=safe(reason),inline=False)
        await i.response.send_message(embed=validate_embed(e),view=Confirm(i.user.id,operation),ephemeral=True,allowed_mentions=none)
    @group.command(name='kick',description='Vyloučit člena ze serveru bez trvalého zákazu')
    async def kick(i:discord.Interaction,clen:discord.Member,duvod:str):
        await removal(i,clen,duvod,'kick')
    @group.command(name='ban',description='Zakázat členovi vstup na server bez mazání zpráv')
    async def ban(i:discord.Interaction,clen:discord.Member,duvod:str):
        await removal(i,clen,duvod,'ban')
    @group.command(name='unmute',description='Zrušit aktivní timeout člena')
    async def unmute(i:discord.Interaction,clen:discord.Member,duvod:str):
        if not permitted(i):return await respond(i,'Moderátorské centrum není dostupné.')
        try:reason=text(duvod)
        except ValueError as exc:return await respond(i,str(exc))
        uid=clen.id
        # The confirmation binds the specific timeout, not a later unrelated one.
        expected=clen.timed_out_until
        if expected is None or expected<=discord.utils.utcnow():return await respond(i,'Člen nemá aktivní timeout.')
        async def operation(j):
            (am,a,_),(tm,t,_),(bm,b,_)=await fresh_staff(j,targets=(uid,bot.user.id))
            if tm.pending or not bm.bot:raise ValueError('Identita člena nebo bota není ověřena.')
            if tm.timed_out_until!=expected:raise ValueError('Timeout se mezitím změnil. Otevři nové potvrzení.')
            validate(a,t,b,j.guild.owner_id,'unmute',0,tm.is_timed_out())
            r=store.create(uid,j.user.id,'unmute',0,reason);confirmed=False
            try:
                await asyncio.wait_for(tm.timeout(None,reason=f"CYLAB case #{r['id']}"),timeout=15)
                checked=await asyncio.wait_for(j.guild.fetch_member(uid),timeout=10)
                confirmed=checked.id==uid and checked.timed_out_until is None and not checked.is_timed_out()
            except asyncio.CancelledError:
                store.finish(r['id'],False);raise
            except Exception:LOG.warning('Unmute case %s requires reconciliation',r['id'])
            store.finish(r['id'],confirmed)
            return f"Případ #{r['id']}: "+('timeout zrušen.' if confirmed else 'výsledek není ověřen; zkontroluj audit.')
        e=embed('CYLAB | Unmute',f'<@{uid}> · timeout do <t:{int(expected.timestamp())}:F>',0xAB400D,'OPERATIONS / MODERATION')
        e.add_field(name='Důvod',value=safe(reason),inline=False)
        await i.response.send_message(embed=validate_embed(e),view=Confirm(i.user.id,operation),ephemeral=True,allowed_mentions=none)
    @group.command(name='unban',description='Zrušit zákaz vstupu podle Discord ID uživatele')
    async def unban(i:discord.Interaction,uzivatel_id:str,duvod:str):
        if not permitted(i):return await respond(i,'Moderátorské centrum není dostupné.')
        try:
            reason=text(duvod)
            if not uzivatel_id.isascii() or not uzivatel_id.isdecimal() or not 17<=len(uzivatel_id)<=22:raise ValueError('Zadej číselné Discord ID.')
            uid=int(uzivatel_id)
            if uid<=0 or uid>=2**64 or uid in (i.user.id,i.guild.owner_id,bot.user.id):raise ValueError('Neplatný cíl.')
        except ValueError as exc:return await respond(i,str(exc))
        async def check(j):
            (am,a,_),(bm,b,_)=await fresh_staff(j,targets=(bot.user.id,))
            if not bm.bot or uid in (j.user.id,j.guild.owner_id,bot.user.id):raise ValueError('Neplatný cíl.')
            if not (b.ban or b.administrator) or (a.id!=j.guild.owner_id and not (a.ban or a.administrator)):
                raise ValueError('Chybí oprávnění Ban Members.')
            entry=await asyncio.wait_for(j.guild.fetch_ban(discord.Object(id=uid)),timeout=10)
            if entry.user.id!=uid or entry.user.bot:raise ValueError('Identita zakázaného účtu není ověřena.')
            if a.id!=j.guild.owner_id and not store.recorded_ban(uid,entry.reason):raise ValueError('Zákaz mimo evidenci CYLAB může zrušit pouze vlastník.')
            return entry.reason
        await i.response.defer(ephemeral=True,thinking=True)
        try:expected=await check(i)
        except (ValueError,discord.HTTPException,asyncio.TimeoutError):return await respond(i,'Ban nebo oprávnění nelze ověřit.')
        async def operation(j):
            if await check(j)!=expected:raise ValueError('Ban se mezitím změnil. Otevři nové potvrzení.')
            r=store.create(uid,j.user.id,'unban',0,reason);confirmed=False
            try:
                await asyncio.wait_for(j.guild.unban(discord.Object(id=uid),reason=f"CYLAB case #{r['id']}"),timeout=15)
                try:await asyncio.wait_for(j.guild.fetch_ban(discord.Object(id=uid)),timeout=10)
                except discord.NotFound as exc:confirmed=exc.code==10026
            except asyncio.CancelledError:
                store.finish(r['id'],False);raise
            except Exception:LOG.warning('Unban case %s requires reconciliation',r['id'])
            store.finish(r['id'],confirmed)
            return f"Případ #{r['id']}: "+('ban zrušen.' if confirmed else 'výsledek není ověřen; zkontroluj audit.')
        e=embed('CYLAB | Unban',f'Účet `{uid}` · zrušení zákazu vstupu, nikoliv automatické přijetí na server.',0xAB400D,'OPERATIONS / MODERATION')
        e.add_field(name='Důvod',value=safe(reason),inline=False)
        await send_private(i,embed=validate_embed(e),view=Confirm(i.user.id,operation))
    @group.command(name='centrum',description='Moderace: rychlý přehled akcí a evidence')
    async def centre(i:discord.Interaction):
        if not await verified(i):return await respond(i,'Moderátorské centrum není dostupné.')
        copy=('**Rychlé zásahy**\n**/moderace mute** — dočasně omezit komunikaci\n'
              '**/moderace warn** — evidované varování\n\n'
              '**Případy a odvolání**\n**/moderace historie** — historie konkrétního člena\n'
              '**/moderace fronta** — otevřít přehled a posoudit případy\n\n'
              '**/moderace kick** — vyloučit člena\n**/moderace ban** — zakázat vstup\n**/moderace unmute** — zrušit timeout\n**/moderace unban** — zrušit ban podle ID\n\nPravé tlačítko na člena → Aplikace → Moderace člena.')
        e=embed('CYLAB | Moderace',command_links(copy,getattr(bot,'command_ids',{})),0xAB400D,'OPERATIONS / MODERATION')
        await send_private(i,embed=validate_embed(e))
    QUEUES={'all':'Všechny cizí případy','appeals':'Odvolání k nezávislému posouzení','uncertain':'Zásahy k ověření','remedies':'Uznaná odvolání – náprava'}
    def read_rows(i,queue,page=1,before=None,case_id=None):
        scope={'target':i.user.id} if queue is None else {'queue':queue,'viewer':i.user.id}
        return store.listing(**scope,page=page,before=before,case_id=case_id)
    def queue_card(rows,queue,page,before):
        title='Moje moderátorské případy' if queue is None else 'Moderátorské centrum'
        e=embed(title,(QUEUES[queue] if queue else 'Vlastní evidovaná opatření')+f' · strana {page}. Vyber případ nebo pokračuj ke starším záznamům.',0xAB400D,'OPERATIONS / MODERATION')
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
                    v=detail_view(matches[0],queue is not None,i.user.id,back_args=(queue,page,before))
                    await send_private(i,embed=card,view=v)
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
    @group.command(name='historie',description='Neveřejná historie moderátorských případů vybraného člena')
    async def member_history_cmd(i:discord.Interaction,clen:discord.Member,strana:app_commands.Range[int,1,100]=1,pred:int|None=None):
        if not await verified(i):return await respond(i,'Přehled není dostupný.')
        try:rows=store.member_history(clen.id,i.user.id,strana,pred)
        except (ValueError,sqlite3.Error) as exc:return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Evidenci nelze ověřit.')
        e=embed('Moderátorské centrum | Historie člena',f'Člen <@{clen.id}> (`{clen.id}`) · strana {strana}.',0xAB400D,'OPERATIONS / MODERATION')
        for r in rows:
            remedy=store.remedy(r['id'])
            a=store.get_appeal(r['id'])
            state=REMEDIES[remedy['outcome']] if remedy else APPEALS[a['status']] if a else STATUS[r['status']]
            if a and a['status']=='accepted' and not remedy:state='Uznané odvolání · čeká na nápravu'
            e.add_field(name=f"#{r['id']} · {ACTIONS[r['kind']]}",value=f"{state} · <t:{r['created']}:R>",inline=False)
        if not rows:e.add_field(name='Historie',value='Žádné evidované případy.')
        await send_private(i,embed=validate_embed(e))
    def detail_card(r,staff_view,uid):
        own=r['target']==str(uid)
        e=case_card(r,staff_view and not own)
        if staff_view and not own:
            n=store.linked_ticket_count(r['id'])
            if n:e.add_field(name='Propojená bezpečnostní hlášení',value=f'{n} · identita oznamovatelů a ID ticketů nejsou v tomto detailu zveřejněny.',inline=False)
            history=store.history(r['id'])
            e.add_field(name='Audit (poslední události)',value='\n'.join(f"<t:{x['created']}:R> · {EVENT_NAMES.get(x['event'],x['event'])} · {x['actor']}" for x in history[:10])[:1024] or 'Bez záznamů',inline=False)
            a=store.get_appeal(r['id'])
            if a and a['status']=='pending' and str(uid)!=r['actor']:action='Použij tlačítka níže nebo **/moderace posoudit**.'
            elif a and a['status']=='accepted' and not store.remedy(r['id']) and str(uid)!=r['actor']:action='Použij tlačítko níže nebo **/moderace naprava**.'
            elif r['status']=='uncertain':action='**/moderace overit** — pouze správce po kontrole auditu.'
            elif r['status']=='executing':action='Probíhá zásah. Neopakuj jej.'
            else:action='Evidence je dostupná k nahlédnutí.'
            e.add_field(name='Další postup',value=command_links(action,getattr(bot,'command_ids',{})),inline=False)
        elif r['kind'] not in REVERSALS:e.add_field(name='Nesouhlasíš?',value='Použij tlačítko Podat odvolání nebo /moderace odvolani. Vysvětli, co má tým znovu posoudit. Při omezení přístupu můžeš kontaktovat vedení nebo využít ticket po skončení timeoutu.',inline=False)
        return validate_embed(e)
    def detail_view(r,staff_view,uid,back_args=None):
        v=discord.ui.View(timeout=300)
        if back_args is not None:
            q,p,b=back_args
            button=discord.ui.Button(label='Zpět do přehledu',style=discord.ButtonStyle.secondary,row=1)
            async def return_queue(j):
                if j.user.id!=uid or not member(j):return await respond(j,'Tento přehled není dostupný.')
                v.stop();await show_queue(j,q,p,b)
            button.callback=return_queue;v.add_item(button)
        own=r['target']==str(uid)
        a=store.get_appeal(r['id'])
        if own and r['status']=='applied' and r['kind'] not in REVERSALS and not a:
            btn=discord.ui.Button(label='Podat odvolání',style=discord.ButtonStyle.primary,row=0)
            async def open_appeal(j):
                if j.user.id!=uid or not member(j):return await respond(j,'Tento přehled není dostupný.')
                modal=discord.ui.Modal(title=f"Odvolání k případu #{r['id']}")
                reason_in=discord.ui.TextInput(label='Odůvodnění odvolání',style=discord.TextStyle.paragraph,min_length=5,max_length=1000,placeholder='Vysvětli, co má nezávislý moderátor znovu posoudit.')
                modal.add_item(reason_in)
                async def submitted(k):
                    try:reason=text(reason_in.value,1000)
                    except ValueError as exc:return await respond(k,str(exc))
                    async def op(m_i):
                        store.appeal(r['id'],m_i.user.id,reason)
                        return 'Odvolání uloženo. Posoudí je jiný moderátor. Stav zjistíš přes /moderace detail.'
                    pe=embed(f"Odvolání k případu #{r['id']}",safe(reason),0x313131,'COMMUNITY / APPEAL')
                    await k.response.send_message(embed=pe,view=Confirm(uid,op),ephemeral=True,allowed_mentions=none)
                modal.on_submit=submitted
                await j.response.send_modal(modal)
            btn.callback=open_appeal;v.add_item(btn)
        elif staff_view and not own and a and a['status']=='pending' and str(uid)!=r['actor']:
            for lbl,accept,style in (('Uznat odvolání',True,discord.ButtonStyle.success),('Potvrdit opatření',False,discord.ButtonStyle.danger)):
                btn=discord.ui.Button(label=lbl,style=style,row=0)
                async def review_modal(j,acc=accept,title=lbl):
                    if j.user.id!=uid or not permitted(j):return await respond(j,'Tento přehled není dostupný.')
                    modal=discord.ui.Modal(title=f"{title} (#{r['id']})")
                    note_in=discord.ui.TextInput(label='Odůvodnění rozhodnutí pro člena',style=discord.TextStyle.paragraph,min_length=5,max_length=1000)
                    modal.add_item(note_in)
                    async def submitted(k):
                        try:note=text(note_in.value,1000)
                        except ValueError as exc:return await respond(k,str(exc))
                        async def op(m_i):
                            await fresh_staff(m_i);store.decide(r['id'],m_i.user.id,acc,note)
                            return 'Rozhodnutí uloženo. Dokonči nápravu přes /moderace naprava.' if acc else 'Rozhodnutí uloženo; člen jej uvidí v detailu případu.'
                        pe=case_card(r,True);pe.add_field(name='Připravované rozhodnutí',value=title+'\n'+safe(note),inline=False)
                        await send_private(k,'Potvrzením uložíš odůvodnění viditelné členovi.',embed=pe,view=Confirm(uid,op))
                    modal.on_submit=submitted
                    await j.response.send_modal(modal)
                btn.callback=review_modal;v.add_item(btn)
        elif staff_view and not own and a and a['status']=='accepted' and r['kind'] in ('warning','timeout') and not store.remedy(r['id']) and str(uid)!=r['actor']:
            btn=discord.ui.Button(label='Dokončit nápravu',style=discord.ButtonStyle.primary,row=0)
            async def remedy_modal(j):
                if j.user.id!=uid or not permitted(j):return await respond(j,'Tento přehled není dostupný.')
                modal=discord.ui.Modal(title=f"Náprava případu #{r['id']}")
                note_in=discord.ui.TextInput(label='Odůvodnění nápravy pro člena',style=discord.TextStyle.paragraph,min_length=5,max_length=500)
                modal.add_item(note_in)
                async def submitted(k):
                    try:note=text(note_in.value,500)
                    except ValueError as exc:return await respond(k,str(exc))
                    async def op(m_i):
                        await fresh_staff(m_i)
                        row=store.remedy_candidate(r['id'],m_i.user.id)
                        if row['kind']=='timeout':
                            tuid=int(row['target'])
                            checked=await asyncio.wait_for(m_i.guild.fetch_member(tuid),timeout=10)
                            if checked.id!=tuid or checked.bot or checked.pending:raise ValueError('Identitu člena nelze ověřit.')
                            until=checked.timed_out_until
                            if checked.is_timed_out() or (until is not None and until>discord.utils.utcnow()):
                                raise ValueError('Člen má stále aktivní timeout. Ověř audit a případnou nápravu proveď ručně; bot jej nezruší.')
                            outcome='timeout_inactive'
                        else:outcome='warning_invalidated'
                        store.complete_remedy(r['id'],m_i.user.id,outcome,note)
                        return 'Náprava uložena do evidence. Discord nebyl změněn; člen uvidí výsledek ve svém případu.'
                    pe=case_card(r,True);pe.add_field(name='Odůvodnění nápravy pro člena',value=safe(note,500),inline=False)
                    await send_private(k,'Potvrzením uzavřeš nápravu uznaného odvolání.',embed=pe,view=Confirm(uid,op))
                modal.on_submit=submitted
                await j.response.send_modal(modal)
            btn.callback=remedy_modal;v.add_item(btn)
        return v if v.children else None
    @group.command(name='detail',description='Detail vlastního případu nebo moderátorské evidence')
    async def detail(i:discord.Interaction,cislo:int):
        if not member(i):return await respond(i,'Případ není dostupný.')
        try:r=store.get(cislo)
        except ValueError:return await respond(i,'Případ není dostupný.')
        staff_view=await verified(i) if permitted(i) else False
        own=r['target']==str(i.user.id)
        if (own and r['status']!='applied') or (not own and not staff_view):return await respond(i,'Případ není dostupný.')
        v=detail_view(r,staff_view,i.user.id)
        if v is not None:await send_private(i,embed=detail_card(r,staff_view,i.user.id),view=v)
        else:await send_private(i,embed=detail_card(r,staff_view,i.user.id))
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
        e=embed(f'Odvolání k případu #{cislo}',safe(reason),0x313131,'COMMUNITY / APPEAL')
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
    async def member_menu(i:discord.Interaction,clen:discord.Member):
        if not await verified(i):return await respond(i,'Moderátorské centrum není dostupné.')
        uid=i.user.id;target_id=clen.id
        view=discord.ui.View(timeout=180)
        for label,kind,style in (
            ('Warn','warn',discord.ButtonStyle.secondary),
            ('Mute','mute',discord.ButtonStyle.secondary),
            ('Unmute','unmute',discord.ButtonStyle.secondary),
            ('Kick','kick',discord.ButtonStyle.danger),
            ('Ban','ban',discord.ButtonStyle.danger),
        ):
            button=discord.ui.Button(label=label,style=style,row=0)
            async def begin(j,action=kind,title=label):
                if j.user.id!=uid or not permitted(j):return await respond(j,'Tato akce není dostupná.')
                modal=discord.ui.Modal(title='CYLAB | '+title,timeout=180)
                reason_in=discord.ui.TextInput(label='Důvod (viditelný členovi)',min_length=1,max_length=500,style=discord.TextStyle.paragraph)
                modal.add_item(reason_in)
                minutes_in=None
                if action=='mute':
                    minutes_in=discord.ui.TextInput(label='Délka v minutách (1–1440)',default='60',min_length=1,max_length=4)
                    modal.add_item(minutes_in)
                async def submit(k):
                    if k.user.id!=uid or not permitted(k):return await respond(k,'Tato akce není dostupná.')
                    if k.guild.id!=guild.id or target_id!=clen.id:return await respond(k,'Identita člena nesouhlasí.')
                    if action=='mute':
                        try:
                            duration=int(minutes_in.value)
                            if not 1<=duration<=1440:raise ValueError()
                        except ValueError:return await respond(k,'Zadej 1–1440 minut.')
                        await mute.callback(k,clen,duration,reason_in.value)
                    else:
                        await {'warn':warn,'unmute':unmute,'kick':kick,'ban':ban}[action].callback(k,clen,reason_in.value)
                modal.on_submit=submit
                await j.response.send_modal(modal)
            button.callback=begin;view.add_item(button)
        history_button=discord.ui.Button(label='Historie člena',style=discord.ButtonStyle.primary,row=1)
        async def open_history(j):
            if j.user.id!=uid or not permitted(j):return await respond(j,'Tento přehled není dostupný.')
            await member_history_cmd.callback(j,clen,1,None)
        history_button.callback=open_history;view.add_item(history_button)
        e=embed('CYLAB | Moderace člena',f'<@{target_id}>\nVyber akci. Zásahy vyžadují důvod, potvrzení a novou kontrolu oprávnění.',0xAB400D,'OPERATIONS / MODERATION')
        await send_private(i,embed=validate_embed(e),view=view)
    bot.tree.add_command(group,guild=guild)
    bot.tree.add_command(app_commands.ContextMenu(name='Moderace člena',callback=member_menu),guild=guild)
    return group
