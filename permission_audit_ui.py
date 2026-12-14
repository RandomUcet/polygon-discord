"""Fetch current roles/channels and project bot access with Administrator stripped."""
import io,json,logging,asyncio
import discord
from permission_audit import Role,Overwrite,base_bits,effective,missing,self_role_issues,private_issues,channel_plan,CASE,VOICE,audit_private_issues
from core import STAFF,parse_ticket,desk_parent,snowflake
from discord_channel_compat import ServerHubInventory
from desk import desk_base_ids
from community_roles import ALLOWED

LOG=logging.getLogger('polygon.permissions')
TYPES={'text':discord.TextChannel,'voice':discord.VoiceChannel,'category':discord.CategoryChannel}
def acl(ch):
    rows=[]
    # Discord REST carries the target kind even when the member/role is not
    # cached. discord.py's public overwrites mapping can lose that information.
    # Prefer the original typed records; never infer type from an ID or name.
    raw=getattr(ch,'_overwrites',None)
    if isinstance(raw,(list,tuple)):
        seen=set()
        for ow in raw:
            kind={0:'role',1:'member'}.get(ow.type)
            if kind is None or any(type(v) is not int or v<0 for v in (ow.id,ow.allow,ow.deny)):
                raise ValueError('Neplatný původní záznam ACL.')
            key=(kind,ow.id)
            if key in seen or ow.allow&ow.deny:raise ValueError('Nejednoznačné ACL.')
            seen.add(key)
            rows.append(Overwrite(kind,ow.id,ow.allow,ow.deny))
        return rows
    for target,ow in ch.overwrites.items():
        typ=target.type if isinstance(target,discord.Object) else type(target)
        if isinstance(target,discord.Role) or typ is discord.Role:kind='role'
        elif isinstance(target,(discord.Member,discord.User)) or typ in (discord.Member,discord.User):kind='member'
        else:raise ValueError('Neznámý typ ACL.')
        a,d=ow.pair();rows.append(Overwrite(kind,target.id,a.value,d.value))
    return rows

def case_record_issues(meta,placement):
    """Validate persisted identity/lifecycle, never infer authority from an ACL."""
    issues=[]
    if placement['location'] not in ('active','archive') or placement['pending'] is not None:
        issues.append('umístění nebo přesun případu vyžaduje ověření')
    if meta is None:return issues
    try:snowflake(meta['owner'])
    except (ValueError,TypeError):issues.append('neplatná identita žadatele')
    if meta['kind'] not in ('support','safety','collab','lab') or type(meta.get('staff_scope',1)) is not int or meta.get('staff_scope',1) not in (1,2):
        issues.append('neplatný rozsah nebo služba případu')
    phase=meta['phase']
    if phase not in ('open','closed') or (placement['location']=='archive' and phase!='closed'):
        issues.append('neověřená změna životního cyklu')
    if meta.get('channel_deleted') is not None:
        deleted=meta['channel_deleted'];created=meta.get('created');closed=meta.get('closed');updated=meta.get('updated')
        if (phase!='closed' or meta['kind'] not in ('support','lab','collab')
            or meta.get('delete_actor') is not None or meta.get('pending_actor') is not None or meta.get('pending_reason') is not None
            or any(type(x) is not int or x<=0 for x in (created,closed,deleted,updated))
            or not created<=closed<=deleted<=updated):
            issues.append('rozporná evidence odstranění kanálu')
    return issues

def registered_case(desk,cid):
    if hasattr(desk,'ids'):return str(cid) in desk.ids
    return desk.db.execute('SELECT 1 FROM cases WHERE id=?',(str(cid),)).fetchone() is not None

async def audit(g,bot_id,mapped,channels,state,desk):
    member=await g.fetch_member(bot_id)
    fresh_roles=await g.fetch_roles()
    fresh_channels=await g.fetch_channels()
    roles={r.id:Role(r.id,r.position,r.permissions.value,r.managed) for r in fresh_roles}
    # discord.py 2.6 stores exact REST member role IDs in _roles; public .roles
    # resolves against cached guild roles. Fail closed if exact IDs unavailable.
    raw=getattr(member,'_roles',None)
    if raw is None:raise ValueError('Nelze ověřit úplná ID rolí bota.')
    assigned=set(raw)
    if g.id not in roles or not assigned<=roles.keys():raise ValueError('Neúplný snímek rolí.')
    current=base_bits(roles,g.id,assigned,False)
    projected=base_bits(roles,g.id,assigned)
    by_id={c.id:c for c in fresh_channels}
    acls={c.id:acl(c) for c in fresh_channels}
    results=[]
    def finding(area,key,issues):
        if issues:results.append({'area':area,'object':str(key),'issues':list(issues)})
    for c in fresh_channels:
        if isinstance(c,ServerHubInventory) and (c.id in channels.values() or c.id in state.values()):
            finding('kanály',c.id,('nepodporovaný typ spravovaného kanálu',))
    from navigator import CAPABILITIES
    for label,flags in CAPABILITIES.items():
        if label=='Dynamic Voice' and not (state.get('voice_category') or state.get('voice_entry')):continue
        finding('globální práva',label,tuple(k for k in flags if not getattr(discord.Permissions(projected),k,False)))
    plan=channel_plan(channels,state)
    for key,cid,typ,flags in plan:
        c=by_id.get(cid)
        if not isinstance(c,TYPES[typ]):
            finding('kanály',key,('chybí nebo nesprávný typ',));continue
        bits=effective(roles,g.id,assigned,bot_id,acls[cid])
        finding('kanály',key,missing(bits,flags))
    # Parent identity matters: permissions on a relocated managed object are not enough.
    parent_checks=[('ticketlog','cases'),('voice_entry','voice_category')]
    if any(state.get(k) for k in ('live','members','online')):
        parent_checks.extend([('members','live'),('online','live')])
    for child,parent in parent_checks:
        c=by_id.get(state.get(child))
        if c is not None and (not state.get(parent) or c.category_id!=state.get(parent)):
            finding('kanály',child,('nesprávná rodičovská kategorie',))
    panel=by_id.get(state.get('panel'))
    if panel is not None and panel.category_id!=desk_parent(channels):
        finding('kanály','panel',('nesprávná rodičovská kategorie',))
    if state.get('voice_category'):
        for c in fresh_channels:
            if isinstance(c,discord.VoiceChannel) and c.category_id==state.get('voice_category') and c.id!=state.get('voice_entry'):
                finding('kanály',c.id,missing(effective(roles,g.id,assigned,bot_id,acls[c.id]),VOICE))
    profiles=self_role_issues(roles,g.id,assigned,mapped,acls.values())
    for key,issues in profiles.items():finding('profilové role',key,issues)
    staff_ids={mapped[k] for k in STAFF if k in mapped}
    if len(staff_ids)!=len(STAFF) or not staff_ids<=roles.keys():finding('soukromí','staff',('chybí role moderace',))
    else:
        for key in ('cases','ticketlog'):
            cid=state.get(key)
            if cid in acls:finding('soukromí',key,private_issues(acls[cid],g.id,bot_id,staff_ids))
        archive=state.get('cases_archive')
        if archive in acls:finding('soukromí','cases_archive',private_issues(acls[archive],g.id,bot_id,staff_ids,closed=True))
        parents={state.get('cases'),archive}-{None}
        for c in fresh_channels:
            if not isinstance(c,discord.TextChannel) or c.category_id not in parents or c.id==state.get('ticketlog'):continue
            data=parse_ticket(c.topic)
            if not data:
                finding('soukromí',c.id,('neevidovaný kanál v kategorii případů',));continue
            phase=desk.phase(c.id)
            placement=desk.archive_state(c.id) if hasattr(desk,'archive_state') else {'location':'active','pending':None}
            observed='archive' if c.category_id==archive else 'active'
            if placement['pending'] or placement['location']!=observed or (observed=='archive' and phase!='closed'):
                finding('soukromí',c.id,('umístění nebo přesun případu vyžaduje ověření',))
            if phase not in ('open','closed'):
                finding('soukromí',c.id,('neověřená změna životního cyklu',));continue
            try:
                if not registered_case(desk,c.id):raise ValueError('missing registration')
                meta=desk.meta(c.id)
                if case_record_issues(meta,placement) or (meta and ((meta['owner'],meta['kind'])!=(str(data[0]),data[1]) or meta.get('delete_actor') is not None or meta.get('channel_deleted') is not None)):
                    raise ValueError('invalid case evidence')
                scope=meta.get('staff_scope',1) if meta else 1
                case_staff=desk_base_ids(data[1],mapped,scope)
                extra=desk.route(c.id,data[1],mapped)
                if extra and not meta:raise ValueError('routing without identity')
                allowed=case_staff|extra
                if (scope==2 and extra and data[1]!='lab') or (extra&case_staff) or g.id in allowed or not allowed<=roles.keys() or any(type(rid) is not int or list(mapped.values()).count(rid)!=1 for rid in allowed):
                    raise ValueError('invalid case roles')
            except (ValueError,KeyError,TypeError,AttributeError):
                finding('soukromí',c.id,('rozsah, identitu nebo směrování případu nelze ověřit',));continue
            finding('soukromí',c.id,private_issues(acls[c.id],g.id,bot_id,allowed,data[0],phase=='closed'))
            finding('kanály',c.id,missing(effective(roles,g.id,assigned,bot_id,acls[c.id]),CASE))
    # Audit destinations are private, read-only for staff and use exactly one
    # bot-owned webhook. Never disclose webhook tokens or URLs.
    hook_checks=0
    if state.get('audit_category'):
        from audit_stream import STREAMS
        audit_keys=['audit_category',*('audit_'+k for k in STREAMS)]
        for key in audit_keys:
            cid=state.get(key);c=by_id.get(cid)
            if cid not in acls:continue
            if len(staff_ids)==len(STAFF) and staff_ids<=roles.keys():
                finding('audit / soukromí',key,audit_private_issues(acls[cid],g.id,bot_id,staff_ids))
            if key=='audit_category':continue
            if not isinstance(c,discord.TextChannel):continue
            if c.category_id!=state.get('audit_category'):
                finding('audit / kanály',key,('nesprávná rodičovská kategorie',))
                continue
            wid=state.get('audit_hook_'+key.removeprefix('audit_'))
            if not wid:
                finding('audit / webhooky',key,('chybí evidované ID webhooku',));continue
            try:
                hooks=await asyncio.wait_for(c.webhooks(),timeout=5)
                hook_checks+=1
                w=next((x for x in hooks if x.id==wid),None)
                if len(hooks)!=1 or w is None or w.type!=discord.WebhookType.incoming or w.guild_id!=g.id or w.channel_id!=cid or not w.user or w.user.id!=bot_id or not w.token:
                    finding('audit / webhooky',key,('identitu a vlastnictví webhooku nelze potvrdit',))
            except (discord.HTTPException,asyncio.TimeoutError,OSError):
                finding('audit / webhooky',key,('seznam webhooků nelze ověřit',))
    external=[str(r.id) for r in roles.values() if r.bits&discord.Permissions(administrator=True).value ]
    return {'administrator':discord.Permissions(current).administrator,'checked_channels':len(plan),'audit_webhook_lists_checked':hook_checks,'profile_roles_checked':len(ALLOWED),'administrator_role_ids':external,'findings':results}

def register(bot,guild,mapped,channels,state,desk,embed,respond,check_guild):
    group=bot.tree.get_command('system',guild=guild)
    if group is None:raise RuntimeError('Control Centre is not registered')
    def owner(i):
        return check_guild(i) and i.user.id==i.guild.owner_id and not i.user.bot and not i.user.pending and not i.user.is_timed_out()
    @group.command(name='opravneni',description='Vlastník: neveřejná projekce práv bota bez Administrator')
    async def permissions(i:discord.Interaction):
        if not owner(i):return await respond(i,'Tento audit je dostupný pouze vlastníkovi serveru.')
        await i.response.defer(ephemeral=True,thinking=True)
        try:
            actor=await i.guild.fetch_member(i.user.id)
            if actor.id!=i.guild.owner_id or actor.bot or actor.pending or actor.is_timed_out():return await respond(i,'Oprávnění již není dostupné.')
            report=await audit(i.guild,bot.user.id,mapped,channels,state,desk)
        except (discord.HTTPException,ValueError,TypeError,AttributeError,KeyError) as exc:
            LOG.warning('Permission audit unavailable: %s',type(exc).__name__)
            return await respond(i,'Snímek oprávnění nelze spolehlivě vyhodnotit. Žádné změny nebyly provedeny.')
        e=embed('CYLAB | Permission Audit','Projekce stávajících rolí a ACL po odebrání bitu Administrator ze všech rolí bota. Nejde o změnu serveru ani garanci funkčnosti.',0xE15C19,'SYSTEM / PERMISSIONS')
        e.add_field(name='Administrator nyní',value='Ano' if report['administrator'] else 'Ne')
        e.add_field(name='Kontrolované spravované objekty',value=str(report['checked_channels']))
        e.add_field(name='Ověřené seznamy auditních webhooků',value=str(report['audit_webhook_lists_checked']))
        e.add_field(name='Profilové role',value=str(report['profile_roles_checked']))
        e.add_field(name='Nálezy',value=str(len(report['findings'])))
        e.add_field(name='Role s Administrator',value=str(len(report['administrator_role_ids']))+' (mohou obcházet soukromí; přiřazení členům neověřeno)')
        for x in report['findings'][:8]:
            name=(x['area']+' / '+x['object'])[:256]
            e.add_field(name=name,value=', '.join(x['issues'])[:1000],inline=False)
        e.add_field(name='Další postup',value='Příloha obsahuje všechny nálezy. I při nule zbývá živé ověření operací, vláken, doručování webhooků a hierarchie cílových členů. Administrator neodebírej pouze na základě tohoto přehledu.',inline=False)
        blob=io.BytesIO(json.dumps(report,ensure_ascii=False,indent=2).encode())
        await i.followup.send(embed=e,file=discord.File(blob,filename='polygon-permission-audit.json'),ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
    return group
