"""Read-only closure, reopen and case workflow on existing private channels."""
import asyncio,logging,sqlite3
import discord
from discord import app_commands
from core import parse_ticket
from desk import PRIORITIES,PHASES,ROUTING,reason,CATEGORY_LIMIT,category_usage,SPECIALISTS,route_ids,case_base_ids,desk_rank,DESK_RANKS,blocks_case_lane
from experience import STATUS
from design import validate_embed,command_links,v2_text,v2_sep,v2_container,GRAPHITE,SIGNAL_ORANGE

LOG=logging.getLogger('polygon.desk')
ARCHIVE_NAME='━━・🔒 CASE ARCHIVE・━━'
ARCHIVE_LIMIT=CATEGORY_LIMIT
def closed_ow():
    return discord.PermissionOverwrite(view_channel=True,read_message_history=True,
        send_messages=False,send_messages_in_threads=False,create_public_threads=False,
        create_private_threads=False,add_reactions=False,use_application_commands=True)

def active_ow():
    return discord.PermissionOverwrite(view_channel=True,read_message_history=True,
        send_messages=True,embed_links=True,attach_files=True)

def ticket_acl(g,requester,staff,closed):
    out={g.default_role:discord.PermissionOverwrite(view_channel=False),g.me:active_ow()}
    for r in [*staff,*([requester] if requester is not None else [])]:out[r]=closed_ow() if closed else active_ow()
    return out

def acl_shape(mapping):
    return {subject.id:tuple(p.value for p in ow.pair()) for subject,ow in mapping.items()}

def detect_acl(actual,opened,closed):
    actual=acl_shape(actual)
    if actual==acl_shape(opened):return False
    if actual==acl_shape(closed):return True
    raise ValueError('Kanál má neočekávaná oprávnění. Bot je nepřepíše; kontaktuj správce.')

def service_staff(base,fresh,extra):
    """Only explicit recorded specialist IDs, never inferred from role names."""
    by_id={r.id:r for r in fresh}
    if not extra<=by_id.keys():raise ValueError('Chybí role pověřeného týmu.')
    if any(by_id[r].id==getattr(getattr(by_id[r],'guild',None),'id',None) for r in extra):raise ValueError('Neplatná role týmu.')
    return [*base,*(by_id[r] for r in sorted(extra-{x.id for x in base}))]

async def case_override(g,actor,case,fresh,mapped,allowed):
    """Owner identity alone is not an operational rank. Resolve the current
    assignee from REST; equal rank cannot seize another person's case."""
    rank=desk_rank(set(actor._roles),mapped,allowed)
    if not rank:raise ValueError('Nemáš kompetenci pro tento ticket.')
    assigned=case['assignee']
    if assigned==str(actor.id):return False
    if not assigned:return rank>=20
    try:incumbent=await asyncio.wait_for(g.fetch_member(int(assigned)),timeout=10)
    except discord.NotFound:return rank>=20
    raw=getattr(incumbent,'_roles',None)
    if incumbent.id!=int(assigned) or raw is None or not set(raw)<=fresh.keys():raise ValueError('Řešitele nelze ověřit.')
    other=desk_rank(set(raw),mapped,allowed) if not incumbent.bot and not incumbent.pending and not incumbent.is_timed_out() else 0
    return rank>=20 and rank>other

async def verified_queue_actor(bot,g,uid,guild_id,roles):
    """Use the REST identity and raw role IDs, not cached owner or role membership."""
    fresh_guild=await asyncio.wait_for(bot.fetch_guild(g.id),timeout=10)
    if fresh_guild.id!=guild_id or g.id!=guild_id or fresh_guild.owner_id!=g.owner_id:
        raise ValueError('Aktuální vlastnictví nelze ověřit.')
    fresh={r.id:r for r in await asyncio.wait_for(g.fetch_roles(),timeout=10)}
    actor=await asyncio.wait_for(g.fetch_member(uid),timeout=10)
    base={roles[k] for k in ('Administrator','Moderator')}
    extra=set().union(*(route_ids(k,roles,True) for k in SPECIALISTS))
    raw=getattr(actor,'_roles',None)
    if actor.id!=uid or actor.bot or actor.pending or actor.is_timed_out() or raw is None or not ({g.id}|base|set(raw))<=fresh.keys():
        raise ValueError('Aktuální členství nelze ověřit.')
    delegated={roles[k] for k in DESK_RANKS if k in roles}
    if actor.id!=fresh_guild.owner_id and not set(raw)&(base|extra|delegated):
        raise ValueError('Fronta není dostupná.')
    return actor,fresh,base,set(raw)

def queue_rows(g,actor,fresh,base,raw,channels,category_id,store,roles):
    """Read-only projection of registered active cases; never returns ticket text."""
    rows=[];skipped=0
    base_staff=actor.id==g.owner_id or bool(raw&base)
    for c in channels:
        if not isinstance(c,discord.TextChannel) or c.guild.id!=g.id or c.category_id!=category_id:continue
        data=parse_ticket(c.topic)
        if not data or store.phase(c.id)!='open':continue
        try:
            extra=store.route(c.id,data[1],roles)
            case_base=case_base_ids(store,c.id,data[1],roles)
            if not (actor.id==g.owner_id or raw&(case_base|extra)):continue
            if store.archive_state(c.id)!={'location':'active','pending':None}:raise ValueError()
            meta=store.meta(c.id)
            if meta and (meta['owner'],meta['kind'])!=(str(data[0]),data[1]):raise ValueError()
            if not store.db.execute('SELECT 1 FROM cases WHERE id=?',(str(c.id),)).fetchone():raise ValueError()
            team=service_staff([],fresh.values(),case_base|extra)
            requester=discord.Object(id=data[0],type=discord.Member)
            if detect_acl(c.overwrites,ticket_acl(g,requester,team,False),ticket_acl(g,requester,team,True)):raise ValueError()
            if not c.permissions_for(actor).view_channel:continue
            case=store.get(c.id)
            if case['status'] not in STATUS:raise ValueError()
            priority=meta['priority'] if meta else 'normal'
            if priority not in PRIORITIES:raise ValueError()
            rows.append({'id':c.id,'kind':data[1],'status':case['status'],'assignee':case['assignee'],'priority':priority,'created':meta['created'] if meta else None})
        except (ValueError,KeyError,AttributeError,TypeError):
            if base_staff:skipped+=1
    priority_order={'urgent':0,'high':1,'normal':2}
    return sorted(rows,key=lambda r:(priority_order[r['priority']],r['created'] is None,r['created'] or 0,r['id'])),skipped

def queue_page(rows,page=1,status=None,assigned=None):
    if type(page) is not int or not 1<=page<=4 or (status is not None and status not in STATUS):raise ValueError('Neplatná strana nebo filtr.')
    selected=[r for r in rows if (status is None or r['status']==status) and (assigned is None or r['assignee']==str(assigned))]
    return selected[(page-1)*10:page*10],len(selected)

def register(bot,guild,roles,state,store,embed,respond,check_guild,staff_roles,refresh,moderation=None):
    group=app_commands.Group(name='desk',description='Správa a historie soukromých komunitních případů')
    none=discord.AllowedMentions.none()
    staff_ids={roles[k] for k in ('Administrator','Moderator')}
    def safe(s,limit=900):
        return discord.utils.escape_mentions(discord.utils.escape_markdown(s,ignore_links=False)).replace('<','‹').replace('>','›')[:limit]
    def eligible_staff(m):
        return not m.bot and not m.pending and not m.is_timed_out()
    def raw_roles(m):
        raw=getattr(m,'_roles',None)
        if raw is None:raise ValueError('Aktuální role nelze ověřit.')
        return set(raw)
    def staff(m,g,extra=frozenset()):
        return eligible_staff(m) and (m.id==g.owner_id or bool((staff_ids|extra) & raw_roles(m)))
    def admin(m,g):
        return eligible_staff(m) and (m.id==g.owner_id or roles['Administrator'] in raw_roles(m))
    async def current_member(g,uid,fresh_roles):
        m=await asyncio.wait_for(g.fetch_member(uid),timeout=10)
        if m.id!=uid or m.bot or m.pending or not raw_roles(m)<=fresh_roles.keys():
            raise ValueError('Aktuální členství nelze ověřit.')
        return m
    async def role_snapshot(g):
        snapshot={r.id:r for r in await asyncio.wait_for(g.fetch_roles(),timeout=10)}
        if g.id not in snapshot or not staff_ids<=snapshot.keys():
            raise ValueError('Chybí očekávané role moderace.')
        return snapshot
    def local(i):
        return check_guild(i) and bot.installed and not i.user.bot and not i.user.pending
    async def ack(i):
        if not i.response.is_done():await i.response.defer(ephemeral=True,thinking=True)
    async def context(i,allow_move=False,case_id=None,allow_delete=False):
        if not local(i):raise ValueError('Případ není dostupný.')
        g=i.guild
        fresh_guild=await asyncio.wait_for(bot.fetch_guild(g.id),timeout=10)
        if fresh_guild.id!=guild.id or fresh_guild.owner_id!=g.owner_id:raise ValueError('Aktuální vlastnictví nelze ověřit.')
        fresh_roles=await role_snapshot(g)
        actor=await current_member(g,i.user.id,fresh_roles)
        cid=i.channel_id if case_id is None else case_id
        c=await asyncio.wait_for(bot.fetch_channel(cid),timeout=10)
        parents={state.get('cases'),state.get('cases_archive')}-{None}
        if not isinstance(c,discord.TextChannel) or c.id!=cid or c.guild.id!=g.id or c.category_id not in parents:
            raise ValueError('Použij uvnitř svého ticketu.')
        data=parse_ticket(c.topic)
        if not data:raise ValueError('Případ není dostupný.')
        extra=store.route(c.id,data[1],roles)
        case_base=case_base_ids(store,c.id,data[1],roles)
        team=service_staff([],fresh_roles.values(),case_base|extra)
        if not (actor.id==data[0] or staff(actor,g,(case_base-staff_ids)|extra)):
            raise ValueError('Případ není dostupný.')
        if not c.permissions_for(actor).view_channel:raise ValueError('Případ není dostupný.')
        requester=actor if actor.id==data[0] else await current_member(g,data[0],fresh_roles)
        opened=ticket_acl(g,requester,team,False)
        closed=ticket_acl(g,requester,team,True)
        actual_closed=detect_acl(c.overwrites,opened,closed)
        m=store.track(c.id,*data)
        if m['channel_deleted'] or (m['delete_actor'] and not allow_delete):raise ValueError('Kanál byl odstraněn nebo čeká na ověření mazání.')
        placement=store.archive_state(c.id)
        observed='archive' if c.category_id==state.get('cases_archive') else 'active'
        if placement['pending']:
            if not allow_move or observed not in (placement['location'],placement['pending']) or m['phase']!='closed' or not actual_closed:
                raise ValueError('Přesun případu čeká na ověření vedoucím.')
        elif observed!=placement['location'] or (observed=='archive' and (m['phase']!='closed' or not actual_closed)):
            raise ValueError('Umístění případu neodpovídá evidenci.')
        if m['phase'] in ('open','closed') and actual_closed!=(m['phase']=='closed'):
            raise ValueError('Evidence neodpovídá oprávněním kanálu. Správce musí prověřit nastavení.')
        return g,c,actor,requester,m,opened,closed,actual_closed
    async def refresh_saved(c,kind):
        """Presentation failure must not imply a committed operation failed."""
        try:return await asyncio.wait_for(refresh(c,kind),timeout=25) is not False
        except (discord.HTTPException,asyncio.TimeoutError,ValueError,RuntimeError,sqlite3.Error):
            LOG.warning('Case %s committed; panel refresh unavailable',c.id)
            return False
    def saved_message(message,presented):
        return message if presented else message+' Stav je uložený, panel se nepodařilo obnovit; ověř stav přes /ticket-info.'
    async def authorize_phase(g,c,actor,requester,m):
        if not eligible_staff(actor):raise ValueError('Změna případu nyní není dostupná.')
        if actor.id==requester.id:return
        allowed=case_base_ids(store,c.id,m['kind'],roles)|store.route(c.id,m['kind'],roles)
        fresh=await role_snapshot(g)
        actor=await current_member(g,actor.id,fresh)
        if not eligible_staff(actor) or not c.permissions_for(actor).view_channel:
            raise ValueError('Změna případu nyní není dostupná.')
        case=store.get(c.id)
        override=await case_override(g,actor,case,fresh,roles,allowed)
        if case['assignee']!=str(actor.id) and not override:
            raise ValueError('Změnu provádí žadatel, řešitel nebo vedoucí s vyšší kompetencí.')
    async def change_phase(i,action,note):
        async with bot.lock:
            g,c,actor,requester,m,opened,closed,actual=await context(i)
            await authorize_phase(g,c,actor,requester,m)
            if action=='reopen':
                if store.intake_pending(requester.id,m['kind']):raise ValueError('Předchozí vytvoření ticketu čeká na ruční ověření.')
                # Match intake: separate safety and routine lanes, but unfinished phases block both.
                for other in await asyncio.wait_for(g.fetch_channels(),timeout=10):
                    if not isinstance(other,discord.TextChannel) or other.category_id!=state.get('cases') or other.id==c.id:continue
                    data=parse_ticket(other.topic)
                    if data and data[0]==requester.id and blocks_case_lane(data[1],m['kind'],store.phase(other.id)):
                        raise ValueError('Žadatel už má otevřený případ ve stejné oblasti nebo čeká na ověření.')
            store.begin(c.id,actor.id,action,note)
            desired=action=='close'
            try:
                await asyncio.wait_for(c.edit(overwrites=closed if desired else opened,reason='CYLAB case lifecycle'),timeout=15)
                checked=await asyncio.wait_for(bot.fetch_channel(c.id),timeout=10)
                if not isinstance(checked,discord.TextChannel) or checked.id!=c.id or checked.guild.id!=g.id or checked.category_id!=state.get('cases') or parse_ticket(checked.topic)!=(requester.id,m['kind']):
                    raise ValueError('Identita kanálu se změnila.')
                observed=detect_acl(checked.overwrites,opened,closed)
                result=store.finish(c.id,observed)
            except Exception:
                LOG.warning('Case %s needs manual ACL reconciliation',c.id)
                return 'Změnu se nepodařilo ověřit. Evidence čeká na ruční kontrolu správce přes /desk overit. Bot ji nebude opakovat naslepo.'
            presented=await refresh_saved(checked,m['kind'])
            return saved_message('Ticket je uzavřený a pouze pro čtení. Kontext zůstává; /desk otevrit jej znovu otevře a /desk hodnoceni umožní zpětnou vazbu.' if result['phase']=='closed' else 'Ticket je znovu otevřený. Čeká na převzetí.',presented)
    class Confirm(discord.ui.View):
        def __init__(self,uid,operation):
            super().__init__(timeout=180);self.uid=uid;self.op=operation;self.used=False
        @discord.ui.button(label='Potvrdit',style=discord.ButtonStyle.primary)
        async def confirm(self,i,button):
            if self.used or i.user.id!=self.uid or not local(i):return await respond(i,'Neplatné potvrzení.')
            self.used=True;self.stop();await ack(i)
            try:msg=await self.op(i)
            except ValueError as exc:msg=str(exc)
            except (discord.HTTPException,asyncio.TimeoutError,sqlite3.Error):msg='Discord nedovolil operaci ověřit. Zkontroluj stav případu.'
            await respond(i,msg)
        @discord.ui.button(label='Zrušit',style=discord.ButtonStyle.secondary)
        async def cancel(self,i,button):
            if self.used or i.user.id!=self.uid:return await respond(i,'Neplatné potvrzení.')
            self.used=True;self.stop();await i.response.edit_message(content='Změna zrušena.',embed=None,view=None)
    async def preview(i,action,note):
        if not local(i):return await respond(i,'Případ není dostupný.')
        await ack(i)
        try:
            note=reason(note);g,c,actor,requester,m,*_=await context(i)
            await authorize_phase(g,c,actor,requester,m)
            if store.archive_state(c.id)['location']=='archive':raise ValueError('Archivovaný případ musí vedoucí nejprve vrátit přes /desk vratit.')
            expected='open' if action=='close' else 'closed'
            if m['phase']!=expected:raise ValueError('Případ není v požadovaném stavu.')
        except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Případ se nepodařilo ověřit.')
        e=embed('Uzavřít ticket?' if action=='close' else 'Znovu otevřít ticket?',
          'Uzavření zachová kanál a nastaví jej pouze pro čtení. Správci s Administrator omezení mohou obejít.' if action=='close' else 'Případ bude znovu dostupný pro komunikaci a čeká na převzetí.',0x313131,'CASE / LIFECYCLE')
        e.add_field(name='Důvod viditelný účastníkům',value=safe(note),inline=False)
        e.add_field(name='Soukromí',value='Důvod se ukládá do historie případu. Nepiš hesla, osobní údaje ani neveřejné podklady. Bot nevytváří přepis konverzace.',inline=False)
        await i.followup.send(embed=e,view=Confirm(i.user.id,lambda j:change_phase(j,action,note)),ephemeral=True,allowed_mentions=none)
    @group.command(name='uzavrit',description='Uzavřít případ s důvodem a zachovat kontext')
    async def close(i:discord.Interaction,duvod:str):await preview(i,'close',duvod)
    @group.command(name='otevrit',description='Znovu otevřít uzavřený případ')
    async def reopen(i:discord.Interaction,duvod:str):await preview(i,'reopen',duvod)
    @group.command(name='priorita',description='Nastavit prioritu již převzatého případu')
    @app_commands.choices(priorita=[app_commands.Choice(name=v,value=k) for k,v in PRIORITIES.items()])
    async def priority(i:discord.Interaction,priorita:app_commands.Choice[str],duvod:str):
        if not local(i):return await respond(i,'Případ není dostupný.')
        await ack(i)
        async with bot.lock:
            try:
                g,c,actor,*_=await context(i)
                kind=store.meta(c.id)['kind'];allowed=case_base_ids(store,c.id,kind,roles)|store.route(c.id,kind,roles)
                fresh=await role_snapshot(g);actor=await current_member(g,actor.id,fresh)
                if actor.is_timed_out() or not c.permissions_for(actor).view_channel:raise ValueError('Případ není dostupný.')
                override=await case_override(g,actor,store.get(c.id),fresh,roles,allowed)
                store.triage(c.id,actor.id,priorita.value,duvod,override)
                presented=await refresh_saved(c,store.meta(c.id)['kind'])
            except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Případ se nepodařilo ověřit.')
        await respond(i,saved_message('Priorita byla aktualizována. Nejde o garantovanou dobu reakce.',presented))
    @group.command(name='predat',description='Přidělit nebo předat případ oprávněnému řešiteli')
    async def transfer(i:discord.Interaction,komu:discord.Member,duvod:str):
        if not local(i):return await respond(i,'Případ není dostupný.')
        await ack(i)
        async with bot.lock:
            try:
                g,c,actor,requester,*_=await context(i)
                fresh=await role_snapshot(g);actor=await current_member(g,actor.id,fresh)
                target=await current_member(g,komu.id,fresh)
                kind=store.meta(c.id)['kind'];allowed=case_base_ids(store,c.id,kind,roles)|store.route(c.id,kind,roles)
                if not eligible_staff(actor) or actor.id==requester.id or not eligible_staff(target) or not desk_rank(raw_roles(target),roles,allowed) or target.id==requester.id or not c.permissions_for(target).view_channel or not c.permissions_for(actor).view_channel:
                    raise ValueError('Předat lze pouze oprávněnému řešiteli tohoto ticketu.')
                override=await case_override(g,actor,store.get(c.id),fresh,roles,allowed)
                store.transfer(c.id,actor.id,target.id,duvod,override)
                presented=await refresh_saved(c,store.meta(c.id)['kind'])
            except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Případ se nepodařilo ověřit.')
        await respond(i,saved_message('Případ byl předán. Přístupová práva kanálu zůstala beze změny.',presented))
    @group.command(name='historie',description='Neveřejný přehled životního cyklu tohoto případu')
    async def history(i:discord.Interaction):
        if not local(i):return await respond(i,'Případ není dostupný.')
        await ack(i)
        try:g,c,actor,requester,m,*_=await context(i)
        except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error):return await respond(i,'Případ není dostupný.')
        e=embed('Historie případu',PHASES[m['phase']]+' · '+ROUTING[m['kind']]+' · '+PRIORITIES[m['priority']],0x313131,'CASE / HISTORY')
        labels={'specialist_consent':'Souhlas se zapojením týmu','specialist_revoke_requested':'Zahájeno odvolání souhlasu','specialist_revoked':'Přístup odborného týmu odebrán','archived':'Přesunuto do archivu','archive_returned':'Vráceno z archivu','archive_move_requested':'Zahájen přesun','archive_move_not_applied':'Přesun se neprovedl','registered':'Zaevidováno','closed':'Uzavřeno','reopened':'Znovu otevřeno','close_requested':'Zahájeno uzavření','reopen_requested':'Zahájeno znovuotevření','manual_acl_verified':'Ruční ověření','operation_not_applied':'Změna se neprovedla','rated':'Ohodnoceno','notes_hold':'Zapnuta ochrana poznámek','notes_hold_removed':'Ukončena ochrana poznámek','notes_minimized':'Místní poznámky minimalizovány'}
        for row in store.history(c.id)[:8]:
            action=row['action']
            label=labels.get(action,'Změna řešitele' if action.startswith('transfer:') else 'Změna priority' if action.startswith('priority:') else 'Změna stavu')
            e.add_field(name=label,value=f"<t:{row['created']}:F>"+('\n'+safe(row['note'],450) if row['note'] else ''),inline=False)
        if m['resolution']:e.add_field(name='Důvod uzavření',value=safe(m['resolution']),inline=False)
        ns=store.note_state(c.id)
        if ns['minimized']:e.add_field(name='Retence',value=f"Místní poznámky minimalizovány <t:{ns['minimized']}:D>. Zprávy Discordu zůstaly zachovány.",inline=False)
        await i.followup.send(embed=e,ephemeral=True,allowed_mentions=none)
    @group.command(name='hodnoceni',description='Ohodnotit vyřízení vlastního uzavřeného případu')
    async def rate(i:discord.Interaction,hvezdy:app_commands.Range[int,1,5]):
        if not local(i):return await respond(i,'Případ není dostupný.')
        await ack(i)
        async with bot.lock:
            try:g,c,actor,*_=await context(i);store.rate(c.id,actor.id,hvezdy)
            except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Případ se nepodařilo ověřit.')
        await respond(i,'Děkujeme za zpětnou vazbu. Hodnocení slouží ke zlepšení služby, není veřejné.')
    @group.command(name='overit',description='Správce ověří skutečná ACL rozpracovaného uzavření')
    async def reconcile(i:discord.Interaction):
        if not local(i):return await respond(i,'Případ není dostupný.')
        await ack(i)
        async with bot.lock:
            try:
                g,c,actor,requester,m,opened,closed,actual=await context(i)
                if not supervisor(actor,requester,m):raise ValueError('Případ ověřuje vedoucí tohoto ticketu.')
                store.reconcile(c.id,actor.id,actual);presented=await refresh_saved(c,m['kind'])
            except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Případ se nepodařilo ověřit.')
        await respond(i,saved_message('Evidence byla srovnána se skutečným ACL. Žádné oprávnění se nezměnilo.',presented))
    async def owner(i):
        if not local(i) or i.user.id!=i.guild.owner_id or i.user.is_timed_out():return False
        await ack(i)
        try:
            roles_now=await asyncio.wait_for(role_snapshot(i.guild),timeout=10)
            m=await asyncio.wait_for(current_member(i.guild,i.user.id,roles_now),timeout=10)
            fresh=await asyncio.wait_for(bot.fetch_guild(i.guild.id),timeout=10)
            return m.id==i.guild.owner_id==fresh.owner_id and fresh.id==i.guild.id and eligible_staff(m)
        except (discord.HTTPException,ValueError,asyncio.TimeoutError):return False
    @group.command(name='rozsah-nahled',description='Vlastník: nezávazný náhled změny rolí staršího ticketu')
    async def preview_scope(i:discord.Interaction,ticket:str):
        if not local(i) or not ticket.isdecimal() or not 1<=len(ticket)<=20:return await respond(i,'Náhled není dostupný.')
        await ack(i)
        async with bot.lock:
            if not await owner(i):return await respond(i,'Pouze vlastník serveru.')
            try:
                cid=int(ticket);m=store.meta(cid)
                plan=store.scope_preview(cid,roles)
                g=i.guild;fresh=await role_snapshot(g)
                if g.id in plan['target']:raise ValueError('Neplatná role týmu.')
                team=service_staff([],fresh.values(),plan['current'])
                service_staff([],fresh.values(),plan['target'])
                c=await asyncio.wait_for(bot.fetch_channel(cid),timeout=10)
                placement=store.archive_state(cid)
                parent=state.get('cases_archive' if placement['location']=='archive' else 'cases')
                if not isinstance(c,discord.TextChannel) or c.id!=cid or c.guild.id!=g.id or not parent or c.category_id!=parent or parse_ticket(c.topic)!=(int(m['owner']),m['kind']):
                    raise ValueError('Identita nebo umístění ticketu nesouhlasí.')
                requester=discord.Object(id=int(m['owner']),type=discord.Member)
                if detect_acl(c.overwrites,ticket_acl(g,requester,team,False),ticket_acl(g,requester,team,True))!=(m['phase']=='closed'):
                    raise ValueError('ACL neodpovídají evidenci.')
                if placement['location']=='archive' and m['phase']!='closed':raise ValueError('Archivovaný případ není uzavřený.')
                # No mutation, no registration, no history/message reads and no inferred consent.
                if not await owner(i):raise ValueError('Aktuální vlastnictví nelze ověřit.')
                def names(ids):
                    return ', '.join(f'{key} (`{rid}`)' for key,rid in sorted(roles.items()) if rid in ids) or 'Žádné'
                e=embed('Rozsah přístupu | Náhled',f"Ticket `{cid}` · {ROUTING[m['kind']]} · {PHASES[m['phase']]}\nPouze náhled; žádná oprávnění ani evidence se nemění.",0x313131,'CASE / SCOPE PREVIEW')
                e.add_field(name='Současné role',value=names(plan['current']),inline=False)
                e.add_field(name='Navržené role navíc',value=names(plan['added']),inline=False)
                e.add_field(name='Dříve povolení specialisté',value=names(plan['specialists']),inline=False)
                condition='Před rozšířením je nutný nový výslovný souhlas žadatele pro konkrétní role. Dřívější souhlas není souhlas s dalšími rolemi.'
                if plan['protected']:condition='Chráněný nebo bezpečnostní případ — migrace blokována.'
                if plan['consent_conflict']:
                    condition=('Migrace blokována: '+names(plan['consent_conflict'])+
                               ' by přešly z odvolatelného souhlasu do základních rolí. Odvolání souhlasu by už neodebralo jejich přístup.')
                e.add_field(name='Podmínka',value=condition,inline=False)
                e.add_field(name='Omezení',value='Role mohou zpřístupnit celou historickou konverzaci. Náhled neověřuje členství všech rolí ani nezávislé oprávnění Administrator; neexistuje zde příkaz k provedení migrace.',inline=False)
            except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error,KeyError,AttributeError) as exc:
                return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Náhled nelze ověřit.')
        await i.followup.send(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
    @group.command(name='odvolat-souhlas',description='Žadatel nebo vlastník: odebrat odbornému týmu přístup k ticketu')
    async def revoke(i:discord.Interaction,potvrdit:bool=False):
        if not local(i) or i.user.is_timed_out():return await respond(i,'Případ není dostupný.')
        await ack(i)
        async with bot.lock:
            try:
                g=i.guild;fresh=await role_snapshot(g)
                actor=await current_member(g,i.user.id,fresh)
                c=await asyncio.wait_for(bot.fetch_channel(i.channel_id),timeout=10)
                if not isinstance(c,discord.TextChannel) or c.id!=i.channel_id or c.guild.id!=g.id:
                    raise ValueError('Případ není dostupný.')
                data=parse_ticket(c.topic);m=store.meta(c.id)
                if not data or not m or m['delete_actor'] or m['channel_deleted'] or (m['owner'],m['kind'])!=(str(data[0]),data[1]) or m['phase'] not in ('open','closed'):
                    raise ValueError('Případ není ve stabilním stavu.')
                if actor.id!=data[0] and not await owner(i):raise ValueError('Pouze žadatel nebo vlastník.')
                if actor.is_timed_out():raise ValueError('Případ není dostupný.')
                placement=store.archive_state(c.id)
                expected_parent=state.get('cases_archive' if placement['location']=='archive' else 'cases')
                if placement['pending'] or not expected_parent or c.category_id!=expected_parent or (placement['location']=='archive' and m['phase']!='closed'):
                    raise ValueError('Umístění případu nelze ověřit.')
                extra=store.route(c.id,m['kind'],roles,allow_pending=True)
                if not extra:raise ValueError('Odborný tým nemá evidovaný přístup.')
                requester=actor if actor.id==data[0] else await current_member(g,data[0],fresh)
                # Use fresh role objects; only recorded specialist overwrites are removed.
                base=service_staff([],fresh.values(),case_base_ids(store,c.id,m['kind'],roles))
                prior=ticket_acl(g,requester,service_staff(base,fresh.values(),extra),m['phase']=='closed')
                target=ticket_acl(g,requester,base,m['phase']=='closed')
                current=acl_shape(c.overwrites);pending=store.route_pending(c.id)
                if current!=acl_shape(prior) and not (pending and current==acl_shape(target)):
                    raise ValueError('Neočekávaná ACL; bot je nepřepíše.')
                if not potvrdit:
                    return await respond(i,'Odebere evidované role odborného týmu a vrátí případ moderaci. Dříve přečtené nebo zkopírované informace nelze vzít zpět; správci mohou mít nezávislý přístup. Potvrď potvrdit:true. Pokud změna čeká na ověření, nejprve zkontrolujeme skutečná ACL.')
                if not pending:store.revoke_begin(c.id,actor.id,m['kind'],roles)
                # A confirmed retry is permitted only after exact readback of
                # the original ACL. If target already exists, finish locally.
                if current!=acl_shape(target):
                    try:await asyncio.wait_for(c.edit(overwrites=target,reason='CYLAB specialist consent withdrawal'),timeout=15)
                    except (discord.HTTPException,asyncio.TimeoutError,RuntimeError):
                        return await respond(i,'Odebrání nebylo ověřeno. Případ čeká na kontrolu; stejný příkaz ověří skutečná ACL před dalším výslovným potvrzením. Přístup může stále existovat.')
                checked=await asyncio.wait_for(bot.fetch_channel(c.id),timeout=10)
                if not isinstance(checked,discord.TextChannel) or checked.id!=c.id or checked.guild.id!=g.id or checked.category_id!=expected_parent or parse_ticket(checked.topic)!=data or acl_shape(checked.overwrites)!=acl_shape(target):
                    raise ValueError('Odebrání nebylo ověřeno. Případ čeká na kontrolu; přístup může stále existovat.')
                store.revoke_finish(c.id,actor.id)
                try:await refresh(checked,m['kind'])
                except (discord.HTTPException,ValueError,RuntimeError):
                    LOG.warning('Case %s panel refresh failed after verified withdrawal',c.id)
            except ValueError as exc:return await respond(i,str(exc))
            except (discord.HTTPException,asyncio.TimeoutError):return await respond(i,'Případ nelze ověřit; přístup může stále existovat.')
        await respond(i,'Evidovaná oprávnění odborného týmu odebrána a ověřena. Případ je předán zpět moderaci; předchozí kopie informací zůstávají.')
    async def archive_category(g,create=False):
        expected=ticket_acl(g,None,staff_roles(g),True)
        cid=state.get('cases_archive')
        if not cid:
            if not create:raise ValueError('Archiv zatím není aktivován.')
            if any(c.name==ARCHIVE_NAME for c in await g.fetch_channels()):raise ValueError('Existující stejnojmenný archiv vyžaduje ruční kontrolu.')
            c=await g.create_category(ARCHIVE_NAME,overwrites=expected,reason='CYLAB closed case archive')
            state.put('cases_archive',c.id)
            cid=c.id
        c=await bot.fetch_channel(cid)
        if not isinstance(c,discord.CategoryChannel) or c.id!=cid or c.guild.id!=g.id or cid==state.get('cases') or acl_shape(c.overwrites)!=acl_shape(expected):
            raise ValueError('Soukromí archivu nelze ověřit.')
        return c
    @group.command(name='archiv-aktivovat',description='Vlastník: vytvořit soukromou kategorii uzavřených ticketů')
    async def activate_archive(i:discord.Interaction,potvrdit:bool=False):
        if not await owner(i):return await respond(i,'Pouze vlastník serveru.')
        if not potvrdit:return await respond(i,'Vytvoří samostatný soukromý archiv. Nic nemaže ani automaticky nepřesouvá. Potvrď potvrdit:true.')
        async with bot.lock:
            try:await archive_category(i.guild,True)
            except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error):return await respond(i,'Archiv nelze bezpečně připravit; zkontroluj oprávnění a evidované ID.')
        await respond(i,'Archiv ověřen. Uzavřený případ přesuneš příkazem /desk archivovat uvnitř ticketu.')
    def supervisor(actor,requester,m,*,minimum=20):
        allowed=case_base_ids(store,m['id'],m['kind'],roles)|store.route(m['id'],m['kind'],roles)
        return actor.id!=requester.id and eligible_staff(actor) and desk_rank(raw_roles(actor),roles,allowed)>=minimum
    def closed_snapshot(c,m):
        return (c.id,c.guild.id,c.category_id,c.topic,acl_shape(c.overwrites),m['id'],m['owner'],m['kind'],m['staff_scope'])
    async def recheck_closed_supervisor(i,expected):
        """Re-read case and authority after awaited preflight, before intent.
        The final REST membership read is followed by local checks only.
        Discord cannot atomically lock remote role and channel resources."""
        g,c,actor,requester,m,opened,closed,actual=await context(i)
        if not actual or m['phase']!='closed' or closed_snapshot(c,m)!=expected:
            raise ValueError('Případ nebo oprávnění se během kontroly změnily.')
        fresh=await role_snapshot(g)
        allowed=case_base_ids(store,c.id,m['kind'],roles)|store.route(c.id,m['kind'],roles)
        service_staff([],fresh.values(),allowed)
        actor=await current_member(g,actor.id,fresh)
        if not supervisor(actor,requester,m) or not c.permissions_for(actor).view_channel:
            raise ValueError('Aktuální kompetenci vedoucího nelze ověřit.')
        return g,c,actor,requester,m,opened,closed,actual
    async def move(i,destination,confirmed):
        if not local(i):return await respond(i,'Případ není dostupný.')
        await ack(i)
        async with bot.lock:
            try:
                g,c,actor,requester,m,opened,closed,actual=await context(i)
                if m['phase']!='closed' or not actual:raise ValueError('Přesouvat lze pouze uzavřený případ.')
                if not supervisor(actor,requester,m):raise ValueError('Přesun vyžaduje kompetenci vedoucího tohoto ticketu.')
                if not confirmed:return await respond(i,'Přesun zachová zprávy i soukromí. Potvrď potvrdit:true.')
                expected=closed_snapshot(c,m)
                if await asyncio.wait_for(c.webhooks(),timeout=10):raise ValueError('Případ s webhookem vyžaduje ruční kontrolu.')
                archived=await asyncio.wait_for(archive_category(g),timeout=10)
                target=archived if destination=='archive' else await asyncio.wait_for(bot.fetch_channel(state.get('cases')),timeout=10)
                if not isinstance(target,discord.CategoryChannel) or target.guild.id!=g.id or target.id==c.category_id:raise ValueError('Cílová kategorie není dostupná.')
                if destination=='active' and (target.id!=state.get('cases') or acl_shape(target.overwrites)!=acl_shape(ticket_acl(g,None,staff_roles(g),False))):raise ValueError('Aktivní kategorie nemá očekávaná ACL.')
                if category_usage(await asyncio.wait_for(g.fetch_channels(),timeout=10),target.id)>=ARCHIVE_LIMIT:raise ValueError('Cílová kategorie je naplněna.')
                g,c,actor,requester,m,opened,closed,actual=await recheck_closed_supervisor(i,expected)
                store.archive_begin(c.id,actor.id,destination)
                try:
                    await c.edit(category=target,sync_permissions=False,overwrites=closed,reason='CYLAB closed case move')
                    checked=await bot.fetch_channel(c.id)
                    if not isinstance(checked,discord.TextChannel) or checked.guild.id!=g.id or checked.id!=c.id or checked.category_id!=target.id or parse_ticket(checked.topic)!=(requester.id,m['kind']) or not detect_acl(checked.overwrites,opened,closed):
                        raise ValueError('Přesun nebyl ověřen.')
                    store.archive_finish(c.id,destination)
                except Exception:
                    LOG.warning('Case %s archive move requires reconciliation',c.id)
                    return await respond(i,'Přesun nebyl ověřen. Použij /desk presun-overit; bot jej nebude opakovat naslepo.')
                presented=await refresh_saved(checked,m['kind'])
            except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Přesun nelze ověřit.')
        await respond(i,saved_message('Případ přesunut beze změny ID a historie. Zůstává pouze pro čtení.',presented))
    @group.command(name='archivovat',description='Vedoucí případu: přesunout uzavřený ticket do soukromého archivu')
    async def archive(i:discord.Interaction,potvrdit:bool=False):await move(i,'archive',potvrdit)
    @group.command(name='vratit',description='Vedoucí případu: vrátit uzavřený ticket do aktivní kategorie')
    async def restore(i:discord.Interaction,potvrdit:bool=False):await move(i,'active',potvrdit)
    @group.command(name='presun-overit',description='Vedoucí: ověřit nedokončený přesun bez změny Discordu')
    async def verify_move(i:discord.Interaction):
        if not local(i):return await respond(i,'Případ není dostupný.')
        await ack(i)
        async with bot.lock:
            try:
                g,c,actor,requester,m,opened,closed,actual=await context(i,True)
                if not supervisor(actor,requester,m):raise ValueError('Přesun ověřuje vedoucí tohoto ticketu.')
                await archive_category(g)
                if not actual:raise ValueError('Případ není uzavřený.')
                store.archive_finish(c.id,'archive' if c.category_id==state.get('cases_archive') else 'active',actor.id)
                presented=await refresh_saved(c,m['kind'])
            except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error):return await respond(i,'Přesun nelze ověřit; žádná oprávnění nebyla změněna.')
        await respond(i,saved_message('Evidence přesunu ověřena. Přístupová práva se nezměnila.',presented))
    @group.command(name='smazat',description='Vedoucí: odstranit uzavřený běžný ticket, zachovat evidenci')
    async def delete(i:discord.Interaction,duvod:str,potvrdit:bool=False):
        if not local(i):return await respond(i,'Případ není dostupný.')
        await ack(i)
        async with bot.lock:
            try:
                g,c,actor,requester,m,opened,closed,actual=await context(i)
                if not supervisor(actor,requester,m) or not actual:raise ValueError('Mazání vyžaduje vedoucího uzavřeného ticketu.')
                store.delete_candidate(c.id,moderation)
                expected=closed_snapshot(c,m)
                if await asyncio.wait_for(c.webhooks(),timeout=10):raise ValueError('Případ s webhookem vyžaduje ruční kontrolu.')
                if not potvrdit:return await respond(i,'Kanál i zprávy budou nevratně odstraněny. Evidence zůstane, přepis se nevytváří. Potvrď potvrdit:true.')
                g,c,actor,requester,m,opened,closed,actual=await recheck_closed_supervisor(i,expected)
                # delete_begin checks protection again in the write transaction.
                store.delete_begin(c.id,actor.id,duvod,moderation)
                try:
                    await asyncio.wait_for(c.delete(reason='CYLAB confirmed closed ticket deletion'),timeout=15)
                    channels=await asyncio.wait_for(g.fetch_channels(),timeout=15)
                    if any(ch.id==c.id for ch in channels):raise ValueError('Kanál stále existuje.')
                    store.delete_finish(c.id,actor.id,True)
                except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error):
                    return await respond(i,f'Mazání čeká na ověření. Použij /desk smazani-overit ticket:{c.id}. Bot nebude mazání opakovat.')
            except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:
                return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Mazání nelze ověřit.')
        await respond(i,'Kanál odstraněn. Evidence ticketu zůstala zachována.')
    @group.command(name='smazani-overit',description='Vedoucí: ověřit výsledek nedokončeného mazání ticketu')
    async def verify_delete(i:discord.Interaction,ticket:str):
        if not local(i) or not ticket.isdecimal() or len(ticket)>20:return await respond(i,'Případ není dostupný.')
        await ack(i)
        async with bot.lock:
            try:
                g=i.guild;fresh=await asyncio.wait_for(bot.fetch_guild(g.id),timeout=10)
                if fresh.id!=guild.id or fresh.owner_id!=g.owner_id:raise ValueError('Případ není dostupný.')
                actor=await current_member(g,i.user.id,await role_snapshot(g))
                cid=int(ticket);m=store.meta(cid)
                if not m or not m['delete_actor'] or m['channel_deleted']:raise ValueError('Případ nečeká na ověření.')
                allowed=case_base_ids(store,cid,m['kind'],roles)|store.route(cid,m['kind'],roles)
                if str(actor.id)==m['owner'] or not eligible_staff(actor) or desk_rank(raw_roles(actor),roles,allowed)<20:raise ValueError('Případ není dostupný.')
                channels=await asyncio.wait_for(g.fetch_channels(),timeout=15)
                absent=not any(ch.id==cid for ch in channels)
                if not absent:await context(i,case_id=cid,allow_delete=True)
                store.delete_finish(cid,actor.id,absent)
            except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error) as exc:
                return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Mazání nelze ověřit.')
        await respond(i,'Kanál odstraněn; evidence zachována.' if absent else 'Kanál stále existuje. Nové mazání vyžaduje další potvrzení.')
    @group.command(name='moderace',description='Moderace: interně propojit bezpečnostní hlášení a případ')
    async def moderation_link(i:discord.Interaction,pripad:int|None=None,odpojit:bool=False,potvrdit:bool=False):
        if moderation is None or not local(i) or i.user.is_timed_out() or (i.user.id!=i.guild.owner_id and not staff_ids&{r.id for r in i.user.roles}):
            return await respond(i,'Interní evidence není dostupná.')
        await ack(i)
        async with bot.lock:
            try:
                g,c,actor,requester,m,*_=await context(i)
                if m['kind']!='safety' or m['phase'] not in ('open','closed') or actor.id==requester.id or not staff(actor,g) or store.route(c.id,m['kind'],roles):
                    raise ValueError('Interní evidence není dostupná.')
                fresh=await asyncio.wait_for(role_snapshot(g),timeout=10)
                owner_state=await asyncio.wait_for(bot.fetch_guild(g.id),timeout=10)
                checked=await asyncio.wait_for(current_member(g,actor.id,fresh),timeout=10)
                ids=raw_roles(checked)
                if owner_state.id!=g.id or owner_state.owner_id!=g.owner_id or checked.is_timed_out():
                    raise ValueError('Aktuální oprávnění nelze ověřit.')
                if checked.id!=owner_state.owner_id:
                    bits=fresh[g.id].permissions.value
                    for rid in ids:bits|=fresh[rid].permissions.value
                    permissions=discord.Permissions(bits)
                    if not staff_ids&ids or not (permissions.moderate_members or permissions.administrator):
                        raise ValueError('Aktuální oprávnění nelze ověřit.')
                # Re-read identity and exact ACL after the final authority snapshot.
                latest=await asyncio.wait_for(bot.fetch_channel(c.id),timeout=10)
                if not isinstance(latest,discord.TextChannel) or latest.id!=c.id or latest.guild.id!=g.id or latest.category_id!=c.category_id or latest.topic!=c.topic or acl_shape(latest.overwrites)!=acl_shape(c.overwrites):
                    raise ValueError('Oprávnění nebo identita případu se změnily.')
                if pripad is None:
                    if odpojit or potvrdit:raise ValueError('Pro změnu zadej konkrétní číslo moderátorského případu.')
                    rows=[cid for cid in moderation.ticket_links(c.id) if moderation.get(cid)['target']!=str(checked.id)]
                    e=embed('Bezpečnost | Interní vazby','Pouze moderace. Vazby nejsou důkazem viny a nejsou viditelné žadateli ani dotčenému členovi.',0xAB400D,'OPERATIONS / CASE LINKS')
                    for cid in rows:
                        r=moderation.get(cid)
                        e.add_field(name=f'Případ #{cid}',value='Evidovaný zásah · '+{'warning':'varování','timeout':'timeout','kick':'kick','ban':'ban'}.get(r['kind'],'jiný evidovaný zásah'),inline=False)
                    if not rows:e.add_field(name='Vazby',value='Žádné propojené případy.',inline=False)
                    return await i.followup.send(embed=e,ephemeral=True,allowed_mentions=none)
                moderation.ticket_link_check(pripad,c.id,checked.id,requester.id,odpojit)
                if not potvrdit:
                    return await respond(i,f"Interní vazba na případ #{pripad}: {'odpojení' if odpojit else 'propojení'}. Ověř souvislost a potvrď potvrdit:true. Nejde o nový zásah ani zpřístupnění ticketu.")
                moderation.ticket_link(pripad,c.id,checked.id,requester.id,odpojit)
            except ValueError as exc:return await respond(i,str(exc))
            except (discord.HTTPException,asyncio.TimeoutError):return await respond(i,'Interní evidenci nelze ověřit.')
        await respond(i,'Interní vazba aktualizována. Oprávnění, zprávy ani sankce nebyly změněny.')
    @group.command(name='retence-ochrana',description='Vlastník: chránit místní poznámky konkrétního ticketu')
    async def notes_hold(i:discord.Interaction,zapnout:bool=True,potvrdit:bool=False):
        if not await owner(i):return await respond(i,'Pouze vlastník serveru.')
        async with bot.lock:
            try:
                g,c,actor,requester,m,*_=await asyncio.wait_for(context(i),timeout=25)
                if not await owner(i):raise ValueError('Aktuální vlastnictví nelze ověřit.')
                if not potvrdit:return await respond(i,f"Ochrana místních poznámek: {'zapnuta' if store.note_state(c.id)['hold'] else 'vypnuta'}. Změnu potvrď potvrdit:true. Nejde o ochranu zpráv nebo jiných kopií.")
                store.note_hold(c.id,actor.id,zapnout)
            except (ValueError,discord.HTTPException,asyncio.TimeoutError):return await respond(i,'Případ nebo oprávnění nelze ověřit.')
        await respond(i,'Ochrana místních poznámek aktualizována. Discord nebyl změněn.')
    @group.command(name='minimalizovat',description='Vlastník: náhled a odstranění místních poznámek starého archivovaného ticketu')
    async def minimize_notes(i:discord.Interaction,potvrdit:bool=False):
        if not await owner(i):return await respond(i,'Pouze vlastník serveru.')
        async with bot.lock:
            try:
                g,c,actor,requester,m,opened,closed,actual=await asyncio.wait_for(context(i),timeout=25)
                if not actual:raise ValueError('Případ není uzavřený.')
                await asyncio.wait_for(archive_category(g),timeout=10)
                if not await owner(i):raise ValueError('Aktuální vlastnictví nelze ověřit.')
                latest=await asyncio.wait_for(bot.fetch_channel(c.id),timeout=10)
                if not isinstance(latest,discord.TextChannel) or latest.id!=c.id or latest.guild.id!=g.id or latest.category_id!=c.category_id or latest.topic!=c.topic or acl_shape(latest.overwrites)!=acl_shape(closed):
                    raise ValueError('Identita nebo ACL případu se změnily.')
                plan=store.note_candidate(c.id,moderation)
                if not potvrdit:return await respond(i,f"Náhled: {plan['notes']} místních poznámek, důvod uzavření: {'ano' if plan['resolution'] else 'ne'}. Zachová ID, historii akcí, hodnocení, Discord zprávy i zálohy. Nevratnou změnu potvrď pouze po schválení retenční politiky: potvrdit:true.")
                store.minimize_notes(c.id,actor.id,moderation)
            except ValueError as exc:return await respond(i,str(exc))
            except (discord.HTTPException,asyncio.TimeoutError):return await respond(i,'Případ nelze ověřit.')
        await respond(i,'Místní poznámky odstraněny. Zprávy, kanál, oprávnění a zálohy se nezměnily.')
    async def personal_cases(i,uid,filter='all',page=1):
        if not local(i) or i.user.id!=uid:raise ValueError('Přehled není dostupný.')
        member=await asyncio.wait_for(i.guild.fetch_member(uid),timeout=10)
        if member.id!=uid or member.bot or member.pending:raise ValueError('Členství nelze ověřit.')
        size=5
        rows=store.by_owner(uid,size+1,offset=(page-1)*size,filter=filter)
        if not rows and page>1:
            page=1;rows=store.by_owner(uid,size+1,filter=filter)
        # An inaccessible, missing or mismapped case remains a record, not a clickable channel.
        channels={}
        try:
            channels={c.id:c for c in await asyncio.wait_for(i.guild.fetch_channels(),timeout=10)}
        except (discord.HTTPException,asyncio.TimeoutError):pass
        view=discord.ui.LayoutView(timeout=300)
        selector=discord.ui.Select(placeholder='Filtrovat případy',options=[
            discord.SelectOption(label=label,value=key,default=key==filter)
            for key,label in (('all','Všechny'),('open','Otevřené'),('closed','Uzavřené'),('pending','Rozpracované operace'))])
        busy=False
        retired=False
        async def change(ev,new_filter,new_page):
            nonlocal busy,retired
            if ev.user.id!=uid or not local(ev):return await respond(ev,'Přehled není dostupný.')
            if busy or retired:return await respond(ev,'Přehled se právě obnovuje nebo už byl nahrazen.')
            busy=True
            try:
                # Acknowledge the component immediately; Discord REST reads may take >3s.
                await ev.response.defer(thinking=False)
                nxt=await personal_cases(ev,uid,new_filter,new_page)
                await ev.edit_original_response(view=nxt,allowed_mentions=none)
                retired=True
                view.stop()
            except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error):
                return await respond(ev,'Přehled nelze obnovit. Zkus znovu /desk moje.')
            finally:busy=False
        async def choose(ev):await change(ev,selector.values[0],1)
        selector.callback=choose
        items=[v2_text('-# CYLAB / COMMUNITY DESK\n## Moje případy\nSoukromý přehled tvých žádostí.'),discord.ui.ActionRow(selector),v2_sep()]
        for r in rows[:size]:
            cid=int(r['id']);ch=channels.get(cid)
            parent=state.get('cases_archive' if r['location']=='archive' else 'cases')
            linked=(isinstance(ch,discord.TextChannel) and ch.guild.id==i.guild.id and parent is not None
                    and ch.category_id==parent and parse_ticket(ch.topic)==(uid,r['kind']) and ch.permissions_for(member).view_channel)
            status=STATUS.get(r['status'],r['status']) if r['phase']=='open' else PHASES.get(r['phase'],r['phase'])
            loc=' · archiv' if r['location']=='archive' else ''
            destination=('Kanál odstraněn · evidence zachována' if r.get('channel_deleted') else
                         'Mazání čeká na ověření' if r.get('delete_actor') else
                         'Přesun čeká na ověření' if r['archive_pending'] else
                         'Odvolání souhlasu čeká na ověření' if r['route_pending'] else
                         'Změna čeká na ověření' if r['phase'] not in ('open','closed') else
                         ch.mention if linked else 'Kanál nedostupný nebo neověřený')
            items.append(v2_text(f"**{ROUTING.get(r['kind'],r['kind'])}** · {status}{loc}\n"
                                 f"{destination} · {PRIORITIES.get(r['priority'],r['priority'])}\n"
                                 f"-# Aktualizováno <t:{r['updated']}:R>"))
        if not rows:
            items.append(v2_text('V tomto výběru nejsou žádné případy.'))
        items.extend([v2_sep(),v2_text(command_links('Novou žádost otevři přes **/ticket**.',getattr(bot,'command_ids',{})))])
        prev=discord.ui.Button(label='Předchozí',disabled=page==1)
        next_btn=discord.ui.Button(label='Další',disabled=len(rows)<=size or page>=2000)
        refresh=discord.ui.Button(label='Obnovit',style=discord.ButtonStyle.primary)
        async def back(ev):await change(ev,filter,max(1,page-1))
        async def forward(ev):await change(ev,filter,page+1)
        async def reload(ev):await change(ev,filter,page)
        prev.callback=back;next_btn.callback=forward;refresh.callback=reload
        items.extend([v2_text(f'-# Strana {page}'),discord.ui.ActionRow(prev,next_btn,refresh)])
        view.add_item(v2_container(*items,accent=SIGNAL_ORANGE))
        return view

    @group.command(name='moje',description='Soukromý přehled vlastních ticketů a jejich aktuálního stavu')
    async def mine(i:discord.Interaction):
        if not local(i):return await respond(i,'Služba není dostupná.')
        await ack(i)
        try:view=await personal_cases(i,i.user.id)
        except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error):
            return await respond(i,'Přehled nelze ověřit.')
        await i.followup.send(view=view,ephemeral=True,allowed_mentions=none)
    @group.command(name='prehled',description='Provozní přehled evidence Community Desk')
    async def metrics(i:discord.Interaction):
        if not local(i):return await respond(i,'Přehled není dostupný.')
        await ack(i)
        try:actor=await current_member(i.guild,i.user.id,await role_snapshot(i.guild))
        except (ValueError,discord.HTTPException,asyncio.TimeoutError,sqlite3.Error):return await respond(i,'Přehled není dostupný.')
        if not staff(actor,i.guild):return await respond(i,'Přehled není dostupný.')
        counts,n,avg=store.metrics()
        wl=store.workload()
        e=embed('Community Desk | Provoz','Souhrn evidovaných případů. Starší dosud neevidované tickety nejsou zahrnuty. Nejde o garantovanou dostupnost služby.',0x313131,'OPERATIONS / DESK')
        for k,v in PHASES.items():e.add_field(name=v,value=str(counts.get(k,0)))
        e.add_field(name='Zpětná vazba',value=f'{avg:.1f}/5 · {n} hodnocení' if n else 'Zatím bez hodnocení',inline=False)
        wl_lines=[f"Nepřidělené otevřené: **{wl['unassigned']}**"]
        for uid,cnt in wl['by_staff'][:6]:wl_lines.append(f'<@{uid}>: {cnt}')
        e.add_field(name='Vytížení týmu',value='\n'.join(wl_lines),inline=False)
        # Capacity counts every category child, including the metadata log.
        # Only the owner sees actual capacity and inventory discrepancies.
        if actor.id==i.guild.owner_id and await owner(i):
            try:
                current=await asyncio.wait_for(i.guild.fetch_channels(),timeout=10)
                by_id={c.id:c for c in current}
                for key,label in [('cases','Aktivní kategorie'),('cases_archive','Archiv')]:
                    cid=state.get(key)
                    if cid is None:e.add_field(name=label,value='Neaktivováno',inline=False);continue
                    category=by_id.get(cid)
                    if not isinstance(category,discord.CategoryChannel) or category.guild.id!=i.guild.id or acl_shape(category.overwrites)!=acl_shape(ticket_acl(i.guild,None,staff_roles(i.guild),key=='cases_archive')):
                        e.add_field(name=label,value='Nelze ověřit identitu nebo ACL',inline=False);continue
                    used=category_usage(current,cid)
                    e.add_field(name=label,value=f'{used}/{CATEGORY_LIMIT} kanálů · {max(0,CATEGORY_LIMIT-used)} volných míst',inline=False)
                missing_cases=0;pending_cases=0
                for row in store.db.execute('SELECT id,owner,kind,phase,channel_deleted,delete_actor FROM desk_cases'):
                    if row['channel_deleted']:continue
                    if row['delete_actor']:pending_cases+=1;continue
                    placement=store.archive_state(row['id'])
                    if placement['pending'] or store.route_pending(row['id']) or row['phase'] not in ('open','closed'):pending_cases+=1;continue
                    ch=by_id.get(int(row['id']))
                    expected=state.get('cases_archive' if placement['location']=='archive' else 'cases')
                    if not isinstance(ch,discord.TextChannel) or ch.guild.id!=i.guild.id or not expected or ch.category_id!=expected or parse_ticket(ch.topic)!=(int(row['owner']),row['kind']):missing_cases+=1
                pending_intakes=store.db.execute('SELECT COUNT(*) FROM desk_intake_pending').fetchone()[0]
                e.add_field(name='Evidence k prověření',value=f'{pending_cases} rozpracovaných operací · {missing_cases} nesrovnalostí identity nebo umístění · {pending_intakes} neověřených vytvoření. Nejde o úplný audit ACL.',inline=False)
                if wl['pending_ops']:
                    e.add_field(name='Rozpracované případy',value='\n'.join(f"<#{op['id']}> · {op['reason']}" for op in wl['pending_ops'][:8]),inline=False)
            except (discord.HTTPException,asyncio.TimeoutError,ValueError,TypeError,AttributeError):e.add_field(name='Kapacita',value='Aktuální obsazenost nelze ověřit.',inline=False)
        await i.followup.send(embed=validate_embed(e),ephemeral=True,allowed_mentions=none)
    bot.tree.add_command(group,guild=guild)
    return group
