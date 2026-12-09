"""Owner-managed reconciliation of existing roles and selected private channel ACLs.

No role creation/deletion, no member reassignment, no changes to audit channels,
ticket cases, dynamic rooms, category ACLs, or unrelated channel overrides.
"""
import asyncio,logging
import discord
from community_roles import COMPACT_ALLOWED
from core import MODERATION_STAFF
from role_names import matches_role_name
from staff_appointments import MODERATOR_BITS,MANAGER_BITS
from topology_migration import _norm_overwrites,_build_discord_overwrites
from launch_gate import launch

LOG=logging.getLogger('cylab.role_permissions')
NONE=discord.AllowedMentions.none()
# Discord API bit 30: MANAGE_GUILD_EXPRESSIONS (discord.py alias varies).
ADMIN_BITS=MANAGER_BITS|discord.Permissions(manage_channels=True,manage_guild=True,manage_roles=True,manage_webhooks=True).value|(1<<30)
GLOBAL_POLICY={k:0 for k in (*COMPACT_ALLOWED,'Founder','Directorate','Education Team','Events Team','Infrastructure','Honorary Member','Mentor','Contributor','Community','ACL · Editorial','ACL · Internal','ACL · CYLAB','ACL · CYRIS','ACL · EXCON','ACL · Beta Testing')}
GLOBAL_POLICY.update(Administrator=ADMIN_BITS,Moderator=MODERATOR_BITS,**{'Community Manager':MANAGER_BITS})
PRIVATE_ACCESS={
    'staff-chat':MODERATION_STAFF,
    'staffvoice':MODERATION_STAFF,
    'editorial':(*MODERATION_STAFF,'ACL · Editorial'),
    'internal-chat':('Administrator','ACL · Internal'),
    'cylab':('Administrator','ACL · CYLAB'),
    'cyris':('Administrator','ACL · CYRIS'),
    'excon':('Administrator','ACL · EXCON'),
    'beta':('Administrator','ACL · Beta Testing'),
}
TEXT=discord.Permissions(view_channel=True,read_message_history=True,send_messages=True,send_messages_in_threads=True,create_public_threads=True,add_reactions=True,embed_links=True,attach_files=True,use_application_commands=True).value
VOICE=discord.Permissions(view_channel=True,connect=True,speak=True,stream=True,use_voice_activation=True,read_message_history=True,send_messages=True,use_application_commands=True).value
VIEW=discord.Permissions(view_channel=True).value

def role_plan(gid,mapped,roles,bot_ids):
    if gid not in roles or not (set(bot_ids)|{gid})<=roles.keys():raise ValueError('Chybí role bota.')
    rank=lambda r:(r.position,-r.id)
    top=max((roles[x] for x in set(bot_ids)|{gid}),key=rank)
    rights=0
    for rid in set(bot_ids)|{gid}:rights|=roles[rid].permissions.value
    p=discord.Permissions(rights)
    changes=[];blocked=[]
    for key,desired in sorted(GLOBAL_POLICY.items()):
        rid=mapped.get(key);r=roles.get(rid)
        if r is None or rid==gid or list(mapped.values()).count(rid)!=1 or r.managed or r.position<=0 or not matches_role_name(key,r.name):
            blocked.append(key+' — chybí nebo nesouhlasí identita');continue
        if r.permissions.value==desired:continue
        if not (p.administrator or p.manage_roles) or rank(r)>=rank(top) or (not p.administrator and desired&~rights):
            blocked.append(key+' — hierarchie nebo práva bota');continue
        changes.append((key,r,r.permissions.value,desired))
    return changes,blocked

def private_plan(gid,mapped,channels,live,roles,state,bot_id):
    changes=[];notes=[]
    # Only the named channel IDs. Exclude every runtime object, including audit,
    # even if a corrupted install map points to one of them.
    protected=set(state.values())
    if len(set(channels.values()))!=len(channels):raise ValueError('Nejednoznačná mapa kanálů.')
    if len(set(mapped.values()))!=len(mapped):raise ValueError('Nejednoznačná mapa rolí.')
    known={mapped[k] for k in GLOBAL_POLICY if k in mapped}
    for key,allowed in PRIVATE_ACCESS.items():
        cid=channels.get(key);ch=live.get(cid)
        if cid is None:continue
        if cid in protected or ch is None or ch.guild.id!=gid or ch.id!=cid or not isinstance(ch,discord.VoiceChannel if key=='staffvoice' else discord.TextChannel):
            raise ValueError('Nesouhlasí identita soukromého kanálu: '+key)
        ids={mapped[k] for k in allowed if k in mapped}
        if len(ids)!=len(allowed) or not ids<=roles.keys():raise ValueError('Chybí role soukromého kanálu: '+key)
        if any(roles[mapped[k]].managed or not matches_role_name(k,roles[mapped[k]].name) for k in allowed):raise ValueError('Nesouhlasí identita přístupové role: '+key)
        before=_norm_overwrites(ch)
        mask=VOICE if key=='staffvoice' else TEXT
        after=[]
        # Preserve member-specific exceptions and noncanonical role ACLs.
        # Report them explicitly rather than silently deleting someone else's access.
        for x in before:
            if x['type']=='role' and x['id'] in known|{gid}:continue
            if x['type']=='member' and x['id']==bot_id:continue
            after.append(dict(x))
            if x['allow']&VIEW:notes.append(key+' — dodatečný individuální nebo historický přístup zachován')
        after.append(dict(type='role',id=gid,allow=0,deny=mask))
        for rid in ids:after.append(dict(type='role',id=rid,allow=mask,deny=0))
        after.append(dict(type='member',id=bot_id,allow=mask,deny=0))
        after.sort(key=lambda x:(x['type'],x['id']))
        if before!=after:changes.append((key,ch,before,after))
    return changes,notes

def register(bot,guild,mapped,channels,state,verification,respond):
    group=bot.tree.get_command('system',guild=guild)
    if group is None:raise RuntimeError('System group missing')
    lock=asyncio.Lock()
    @group.command(name='role-prava',description='Vlastník: sjednotit oprávnění stávajících rolí a kanálů')
    async def sync(i:discord.Interaction,potvrdit:bool=False):
        if i.guild is None or i.guild.id!=guild.id or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():
            return await respond(i,'Pouze vlastník serveru.')
        await i.response.defer(ephemeral=True,thinking=True)
        async with lock:
            done=[];fail=[]
            try:
                g=await bot.fetch_guild(guild.id)
                if g.id!=guild.id or g.owner_id!=i.user.id:raise ValueError('Vlastnictví se změnilo.')
                owner=await g.fetch_member(i.user.id);me=await g.fetch_member(bot.user.id)
                if owner.id!=g.owner_id or owner.bot or owner.pending or owner.is_timed_out() or me.id!=bot.user.id or not me.bot or getattr(me,'_roles',None) is None:
                    raise ValueError('Členství nelze ověřit.')
                rr=await g.fetch_roles();cc=await g.fetch_channels()
                roles={r.id:r for r in rr};live={c.id:c for c in cc}
                if len(roles)!=len(rr) or len(live)!=len(cc):raise ValueError('Nejednoznačná inventura.')
                rchanges,blocked=role_plan(g.id,mapped,roles,me._roles)
                cchanges,notes=private_plan(g.id,mapped,channels,live,roles,state.data['objects'],me.id)
                # An identity mismatch is not a permission problem that can be auto-repaired.
                invalid=[x for x in blocked if 'identita' in x and x.split(' — ')[0] in mapped]
                if invalid:raise ValueError('Nesouhlasí identity mapovaných rolí: '+', '.join(x.split(' — ')[0] for x in invalid))
                summary=f'**Globální práva:** {len(rchanges)} rolí ke změně · {len(blocked)} nedostupných\\n**Interní kanály:** {len(cchanges)} změn\\n**Community:** '+('aktivní brána bude aktualizována' if verification.is_enabled() else 'brána zůstane vypnutá')
                detail='\\n'.join([*('• '+k for k,*_ in rchanges),*('• #'+k for k,*_ in cchanges),*('• '+x for x in blocked+notes)])[:1000]
                if not potvrdit:
                    return await i.followup.send(summary+'\\n'+detail+'\\nPotvrď přes /system role-prava potvrdit:True. Audit, tickety, existující členství a kategorie se nemění.',ephemeral=True,allowed_mentions=NONE)
                for key,r,before,desired in rchanges:
                    try:
                        await r.edit(permissions=discord.Permissions(desired),reason='CYLAB: sjednocení role potvrzené vlastníkem')
                        done.append(key)
                    except (discord.HTTPException,asyncio.TimeoutError):fail.append(key+' — nelze nastavit')
                fresh={r.id:r for r in await g.fetch_roles()}
                for key,r,before,desired in rchanges:
                    if key in done and (r.id not in fresh or fresh[r.id].permissions.value!=desired):
                        done.remove(key);fail.append(key+' — změna nepotvrzena')
                for key,ch,before,after in cchanges:
                    try:
                        current=await g.fetch_channel(ch.id)
                        if _norm_overwrites(current)!=before:raise ValueError('ACL se změnila.')
                        await current.edit(overwrites=_build_discord_overwrites(g,after,fresh,g.id),reason='CYLAB: sjednocení přístupu potvrzené vlastníkem')
                        checked=await g.fetch_channel(ch.id)
                        if _norm_overwrites(checked)!=after:raise ValueError('ACL nepotvrzena.')
                        done.append('#'+key)
                    except (discord.HTTPException,asyncio.TimeoutError,ValueError):fail.append('#'+key+' — změna nepotvrzena')
                if verification.is_enabled():
                    try:
                        async with verification.launch_lock:
                            async with verification.grant_adapter.lock:
                                if verification.voice:
                                    async with verification.voice.lock:await launch(verification,i)
                                else:await launch(verification,i)
                        done.append('Community / veřejné kanály')
                    except (discord.HTTPException,asyncio.TimeoutError,ValueError,RuntimeError,AttributeError,KeyError) as exc:
                        fail.append('Community — '+(str(exc)[:180] if isinstance(exc,ValueError) else type(exc).__name__))
                msg=f'**Role a oprávnění CYLAB**\\nPotvrzené změny: {len(done)}.\\n'+('\\n'.join(done) if done else 'Žádné změny nebyly potřeba.')
                if blocked or fail or notes:msg+='\\n**K ověření:**\\n'+'\\n'.join(blocked+fail+notes)
                await i.followup.send(msg[:1900],ephemeral=True,allowed_mentions=NONE)
            except (discord.HTTPException,asyncio.TimeoutError,ValueError,RuntimeError,AttributeError,KeyError) as exc:
                LOG.warning('Role permissions reconciliation stopped: %s',type(exc).__name__)
                await i.followup.send('Oprávnění nelze dokončit: '+(str(exc)[:180] if isinstance(exc,ValueError) else type(exc).__name__)+'. Potvrzené změny: '+', '.join(done)[:1000],ephemeral=True,allowed_mentions=NONE)
