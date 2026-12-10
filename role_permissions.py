"""Owner-managed reconciliation of existing roles and selected private channel ACLs.

No role creation/deletion, no member reassignment, no changes to audit channels,
ticket cases, dynamic rooms, category ACLs, or unrelated channel overrides.
"""
import asyncio,logging,csv,io
import discord
from community_roles import COMPACT_ALLOWED
from core import MODERATION_STAFF,PUBLISH
from role_names import matches_role_name,STYLE_NAMES
from staff_appointments import MODERATOR_BITS,MANAGER_BITS
from topology_migration import _norm_overwrites,_build_discord_overwrites,effective_bits
from types import SimpleNamespace
from launch_gate import launch,static_public_rows
from verification_grant import COMMUNITY_GLOBAL_BITS
from topology_migration import KEEP
from permission_audit import Role,Overwrite,effective

LOG=logging.getLogger('cylab.role_permissions')
NONE=discord.AllowedMentions.none()
# Discord API bit 30: MANAGE_GUILD_EXPRESSIONS (discord.py alias varies).
ADMIN_BITS=MANAGER_BITS|discord.Permissions(manage_channels=True,manage_guild=True,manage_roles=True,manage_webhooks=True).value|(1<<30)
GLOBAL_POLICY={k:0 for k in (*COMPACT_ALLOWED,'Founder','Directorate','Education Team','Events Team','Infrastructure','Honorary Member','Mentor','Contributor','Community','ACL · Editorial','ACL · Internal','ACL · CYLAB','ACL · CYRIS','ACL · EXCON','ACL · Beta Testing')}
GLOBAL_POLICY.update(Administrator=ADMIN_BITS,Moderator=MODERATOR_BITS,**{'Community Manager':MANAGER_BITS})
# Exact public baseline from installer/roles.json (Discord API v10 bits).
EVERYONE_BITS=sum(1<<b for b in (6,9,10,11,14,15,16,18,20,21,25,26,31,32,35,37,38))

def global_target(mapped):
    # Known retired/marker roles have no independent global privileges.
    # Never infer the function of an unmapped role from its display name.
    return {**{k:0 for k in mapped if k in STYLE_NAMES and k not in GLOBAL_POLICY},**GLOBAL_POLICY}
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
    for key,desired in sorted(global_target(mapped).items()):
        rid=mapped.get(key);r=roles.get(rid)
        if r is None or rid==gid or list(mapped.values()).count(rid)!=1 or r.managed or r.position<=0 or not matches_role_name(key,r.name):
            blocked.append(key+' — chybí nebo nesouhlasí identita');continue
        if key=='Community':desired|=r.permissions.value&COMMUNITY_GLOBAL_BITS
        if r.permissions.value==desired:continue
        if not (p.administrator or p.manage_roles) or rank(r)>=rank(top) or (not p.administrator and desired&~rights):
            blocked.append(key+' — hierarchie nebo práva bota');continue
        changes.append((key,r,r.permissions.value,desired))
    return changes,blocked

def default_role_plan(gid,roles,bot_ids,live,managed_ids):
    r=roles[gid]
    if r.permissions.value==EVERYONE_BITS:return None,None
    rights=0
    for rid in set(bot_ids)|{gid}:rights|=roles[rid].permissions.value
    p=discord.Permissions(rights)
    if r.name!='@everyone' or r.managed or not (p.administrator or p.manage_roles) or (not p.administrator and EVERYONE_BITS&~rights):
        return None,'@everyone — základní oprávnění nelze bezpečně upravit'
    projected=dict(roles)
    projected[gid]=SimpleNamespace(permissions=discord.Permissions(EVERYONE_BITS))
    for ch in live.values():
        if ch.id in managed_ids:continue
        rows=_norm_overwrites(ch)
        before=discord.Permissions(effective_bits(gid,set(),roles,rows)).view_channel
        after=discord.Permissions(effective_bits(gid,set(),projected,rows)).view_channel
        if after and not before:
            return None,'@everyone — změna by zpřístupnila chráněný nebo nespravovaný kanál '+ch.name
    return ('@everyone',r,r.permissions.value,EVERYONE_BITS),None

def private_plan(gid,mapped,channels,live,roles,state,bot_id):
    changes=[];notes=[]
    # Only the named channel IDs. Exclude every runtime object, including audit,
    # even if a corrupted install map points to one of them.
    protected=set(state.values())
    if len(set(channels.values()))!=len(channels):raise ValueError('Nejednoznačná mapa kanálů.')
    if len(set(mapped.values()))!=len(mapped):raise ValueError('Nejednoznačná mapa rolí.')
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
        # No historical or individual grants in these named private channels.
        # Individual moderation denials remain intact. Protected channels are never targeted.
        for x in before:
            if x['type']=='member' and x['id']!=bot_id and x['deny']:
                after.append(dict(type='member',id=x['id'],allow=0,deny=x['deny']))
            if x['allow']&VIEW and not ((x['type']=='role' and x['id'] in ids) or (x['type']=='member' and x['id']==bot_id)):
                notes.append(key+' — odebrán nekanonický přístup ('+x['type']+')')
        after.append(dict(type='role',id=gid,allow=0,deny=mask))
        for rid in ids:after.append(dict(type='role',id=rid,allow=mask,deny=0))
        after.append(dict(type='member',id=bot_id,allow=mask,deny=0))
        after.sort(key=lambda x:(x['type'],x['id']))
        if before!=after:changes.append((key,ch,before,after))
    return changes,notes

def matrix_report(gid,mapped,channels,live,roles,state,bot_id,*,gate_enabled,lab_enabled,private_changes=()):
    """One CSV row for every live role × channel; actual and intended raw ACL,
    and projected effective rights for a member with that role + Community.
    No individual member identities, no message content; protected channels read-only.
    """
    aliases={rid:key for key,rid in mapped.items()}
    keys={rid:key for key,rid in channels.items()}
    targets={rid:key for key,rid in channels.items() if key in KEEP}
    for key in ('panel','voice_category','voice_entry'):
        if state.get(key):targets[state[key]]=key
    private_targets={ch.id:after for _,ch,_,after in private_changes}
    canonical={ch.id for key in PRIVATE_ACCESS if (ch:=live.get(channels.get(key))) is not None}
    facts={rid:Role(rid,r.position,r.permissions.value,r.managed) for rid,r in roles.items()}
    policy=global_target(mapped)
    community_role=roles.get(mapped.get('Community'))
    if community_role is not None:policy['Community']|=community_role.permissions.value&COMMUNITY_GLOBAL_BITS
    intended={rid:Role(rid,r.position,EVERYONE_BITS if rid==gid else policy.get(aliases.get(rid),r.permissions.value),r.managed) for rid,r in roles.items()}
    def safe(v):
        v=str(v)
        return "'"+v if v[:1] in ('=','+','-','@','\t','\r') else v
    def names(bits):return ', '.join(k for k,v in discord.Permissions(bits) if v)
    def ow(rows):return [Overwrite(x['type'],x['id'],x['allow'],x['deny']) for x in rows]
    def direct(rows,rid):
        x=next((x for x in rows if x['type']=='role' and x['id']==rid),None)
        return (x['allow'],x['deny']) if x else (0,0)
    def practical(bits,ch):
        p=discord.Permissions(bits)
        if not p.view_channel:return 'hidden'
        if isinstance(ch,discord.CategoryChannel):return 'view-category'
        voice=isinstance(ch,(discord.VoiceChannel,discord.StageChannel))
        forum=isinstance(ch,discord.ForumChannel)
        return '|'.join(k for k,v in (('view',True),('read',p.read_message_history),('create-post' if forum else 'send',p.send_messages),('create-thread',not voice and not forum and p.create_public_threads and p.send_messages),('thread',not voice and p.send_messages_in_threads),('voice',voice and p.connect),('speak',voice and p.connect and p.speak),('moderate',p.manage_messages),('manage-channel',p.manage_channels)) if v)
    out=io.StringIO(newline='');w=csv.writer(out)
    w.writerow(['role_id','role','canonical_key','role_position','managed_by_integration','global_actual','global_target','global_actual_names','global_target_names','channel_id','channel','channel_key','channel_type','scope','actual_allow','actual_deny','target_allow','target_deny','actual_allow_names','actual_deny_names','target_allow_names','target_deny_names','actual_role_only_mask','target_role_only_mask','actual_plus_community_mask','target_plus_community_mask','actual_role_only','target_role_only','actual_plus_community','target_plus_community','individual_overwrite_count'])
    community=mapped.get('Community')
    for ch in sorted(live.values(),key=lambda c:c.id):
        before=_norm_overwrites(ch);after=before;scope='protected-or-unmanaged/read-only'
        if gate_enabled and ch.id in targets:
            scope='managed-public'
            try:after=static_public_rows(gid,mapped,targets[ch.id],bot_id,before,lab_enabled=lab_enabled,community_bits=policy.get('Community',0))
            except ValueError:scope='managed-public/needs-review';after=before
        elif ch.id in canonical:
            scope='managed-private';after=private_targets.get(ch.id,before)
        for rid,r in sorted(roles.items()):
            # @everyone is implicit, not a selectable role.
            alone=set() if rid==gid else {rid}
            plus=alone|({community} if community in roles else set())
            values=[];masks=[]
            for fs,rows,ids in ((facts,before,alone),(intended,after,alone),(facts,before,plus),(intended,after,plus)):
                try:
                    bits=effective(fs,gid,ids,-1,ow(rows),strip_admin=False)
                    masks.append(bits);values.append(practical(bits,ch))
                except (ValueError,KeyError):masks.append('unknown');values.append('unknown')
            a,d=direct(before,rid);ta,td=direct(after,rid)
            w.writerow([rid,safe(r.name),safe(aliases.get(rid,'@everyone' if rid==gid else 'unmapped')),r.position,r.managed,r.permissions.value,intended[rid].bits,names(r.permissions.value),names(intended[rid].bits),ch.id,safe(ch.name),safe(keys.get(ch.id,targets.get(ch.id,''))),str(getattr(ch,'type','unknown')),scope,a,d,ta,td,names(a),names(d),names(ta),names(td),*masks,*values,sum(x['type']=='member' for x in before)])
    return discord.File(io.BytesIO(out.getvalue().encode('utf-8-sig')),filename='CYLAB-role-channel-matrix.csv')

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
                managed={channels[k] for k in PRIVATE_ACCESS if k in channels}
                if verification.is_enabled():
                    managed.update(channels[k] for k in KEEP if k in channels)
                    managed.update(state.data['objects'][k] for k in ('panel','voice_category','voice_entry') if k in state.data['objects'])
                default,reason=default_role_plan(g.id,roles,me._roles,live,managed)
                if default:rchanges.insert(0,default)
                if reason:blocked.append(reason)
                notes.extend('Chybí mapovaný kanál: '+key for key in PRIVATE_ACCESS if key not in channels)
                notes.extend('Nespravovaná role s globálními právy: '+r.name for rid,r in roles.items() if rid!=g.id and rid not in mapped.values() and not r.managed and r.permissions.value)
                # An identity mismatch is not a permission problem that can be auto-repaired.
                invalid=[x for x in blocked if 'identita' in x and x.split(' — ')[0] in mapped]
                if invalid and potvrdit:raise ValueError('Nesouhlasí identity mapovaných rolí: '+', '.join(x.split(' — ')[0] for x in invalid))
                matrix=await asyncio.to_thread(matrix_report,g.id,mapped,channels,live,roles,state.data['objects'],me.id,gate_enabled=verification.is_enabled(),lab_enabled=bool(verification.lab_enabled()),private_changes=cchanges)
                summary=f'**Globální práva:** {len(rchanges)} rolí ke změně · {len(blocked)} nedostupných\n**Interní kanály:** {len(cchanges)} změn\n**Community:** '+('aktivní brána bude aktualizována' if verification.is_enabled() else 'brána zůstane vypnutá')
                detail='\n'.join([*('• '+k for k,*_ in rchanges),*('• #'+k for k,*_ in cchanges),*('• '+x for x in blocked+notes)])[:1000]
                if not potvrdit:
                    return await i.followup.send(summary+'\n'+detail+'\nPotvrď přes /system role-prava potvrdit:True. Přesná statická ACL; historická povolení v těchto kanálech budou odstraněna. Audit, tickety, členství a ostatní kategorie se nemění.',file=matrix,ephemeral=True,allowed_mentions=NONE)
                matrix.close()
                for key,r,before,desired in rchanges:
                    try:
                        current=next((x for x in await g.fetch_roles() if x.id==r.id),None)
                        if current is None or current.permissions.value!=before or current.name!=r.name or current.position!=r.position:
                            fail.append(key+' — role se mezitím změnila');continue
                        await current.edit(permissions=discord.Permissions(desired),reason='CYLAB: sjednocení role potvrzené vlastníkem')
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
                                    async with verification.voice.lock:await launch(verification,i,reconcile=True)
                                else:await launch(verification,i,reconcile=True)
                        done.append('Community / veřejné kanály')
                    except (discord.HTTPException,asyncio.TimeoutError,ValueError,RuntimeError,AttributeError,KeyError) as exc:
                        fail.append('Community — '+(str(exc)[:180] if isinstance(exc,ValueError) else type(exc).__name__))
                msg=f'**Role a oprávnění CYLAB**\nPotvrzené změny: {len(done)}.\n'+('\n'.join(done) if done else 'Žádné změny nebyly potřeba.')
                if blocked or fail or notes:msg+='\n**K ověření:**\n'+'\n'.join(blocked+fail+notes)
                live_after={c.id:c for c in await g.fetch_channels()}
                roles_after={r.id:r for r in await g.fetch_roles()}
                pending,_=private_plan(g.id,mapped,channels,live_after,roles_after,state.data['objects'],me.id)
                final_matrix=await asyncio.to_thread(matrix_report,g.id,mapped,channels,live_after,roles_after,state.data['objects'],me.id,gate_enabled=verification.is_enabled(),lab_enabled=bool(verification.lab_enabled()),private_changes=pending)
                await i.followup.send(msg[:1900],file=final_matrix,ephemeral=True,allowed_mentions=NONE)
            except (discord.HTTPException,asyncio.TimeoutError,ValueError,RuntimeError,AttributeError,KeyError) as exc:
                LOG.warning('Role permissions reconciliation stopped: %s',type(exc).__name__)
                await i.followup.send('Oprávnění nelze dokončit: '+(str(exc)[:180] if isinstance(exc,ValueError) else type(exc).__name__)+'. Potvrzené změny: '+', '.join(done)[:1000],ephemeral=True,allowed_mentions=NONE)
