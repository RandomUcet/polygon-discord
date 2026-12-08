"""Owner-approved, backup-first visual identity migration for existing Discord guilds.

Follows CYLAB Graphic Manual v1.0 (09.2026) palette without recreating or deleting
roles, channels, permissions, or member assignments. Every apply writes an exact
pre-change backup to allow deterministic rollback.
"""
import asyncio,json,os,tempfile
from datetime import datetime,timezone
from pathlib import Path
import discord
from design import SIGNAL_ORANGE,DARK_ORANGE,GRAPHITE,SLATE

# Role color mapping strictly within the CYLAB Graphic Manual v1.0 palette.
# Existing role IDs, positions, permissions and member assignments are untouched.
BRAND_ROLE_COLORS={
    'Founder':SIGNAL_ORANGE,
    'Directorate':DARK_ORANGE,
    'Administrator':DARK_ORANGE,
    'Community Manager':SIGNAL_ORANGE,
    'Moderator':GRAPHITE,
    'Core Team':GRAPHITE,
    'Community Staff':SLATE,
    'Polygon Fellow':SIGNAL_ORANGE,
    'Honorary Member':DARK_ORANGE,
    'Mentor':SLATE,
    'Contributor':SLATE,
}

# Additive forum tags only (never deletes existing tags or posts).
BRAND_FORUM_TAGS={
    'archive':('Kyberbezpečnost','Sítě','Linux','Vývoj','Data a AI','Kariéra'),
    'challenges':('Začátečník','Pokročilý','Sítě','Forenzika','Vývoj'),
    'suggestions':('Komunita','Vzdělávání','Laboratoř','Akce','Platforma'),
}

def _write_private(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.brand-backup-')
    try:
        os.chmod(tmp,0o600)
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump(data,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

async def preview(guild,bot_id,roles_map,channels_map):
    """Read-only preview of planned brand color and additive forum tag updates."""
    fresh_roles={r.id:r for r in await asyncio.wait_for(guild.fetch_roles(),timeout=15)}
    fresh_channels={c.id:c for c in await asyncio.wait_for(guild.fetch_channels(),timeout=15)}
    me=await asyncio.wait_for(guild.fetch_member(bot_id),timeout=10)
    raw=getattr(me,'_roles',None) or ()
    bot_roles=[fresh_roles[rid] for rid in raw if rid in fresh_roles]
    top_pos=max((r.position for r in bot_roles),default=0)
    role_changes=[];skipped_roles=[]
    for name,target_hex in BRAND_ROLE_COLORS.items():
        rid=roles_map.get(name)
        r=fresh_roles.get(rid)
        if r is None or r.managed or r.is_default():continue
        if r.color.value==target_hex:continue
        if r.position>=top_pos:
            skipped_roles.append(f'{name} (role je nad pozicí bota)')
            continue
        role_changes.append({'id':r.id,'name':name,'before':r.color.value,'after':target_hex})
    tag_changes=[]
    for key,wanted in BRAND_FORUM_TAGS.items():
        cid=channels_map.get(key)
        ch=fresh_channels.get(cid)
        if not isinstance(ch,discord.ForumChannel):continue
        existing={t.name.casefold() for t in ch.available_tags}
        missing=[t for t in wanted if t.casefold() not in existing]
        if missing and len(ch.available_tags)+len(missing)<=20:
            tag_changes.append({'id':ch.id,'key':key,'name':ch.name,'add':missing})
    return {'roles':role_changes,'skipped_roles':skipped_roles,'forum_tags':tag_changes}

async def apply(guild,bot_id,roles_map,channels_map,backup_path):
    """Apply previewed visual updates after recording exact pre-change state for rollback."""
    plan=await preview(guild,bot_id,roles_map,channels_map)
    if not plan['roles'] and not plan['forum_tags']:
        return {'applied_roles':0,'applied_tags':0,'skipped_roles':plan['skipped_roles'],'backup':None}
    backup={
        'guild':guild.id,
        'created':datetime.now(timezone.utc).isoformat(),
        'roles':plan['roles'],
        'forum_tags':plan['forum_tags'],
    }
    _write_private(backup_path,backup)
    fresh_roles={r.id:r for r in await asyncio.wait_for(guild.fetch_roles(),timeout=15)}
    fresh_channels={c.id:c for c in await asyncio.wait_for(guild.fetch_channels(),timeout=15)}
    applied_roles=0;applied_tags=0
    for item in plan['roles']:
        r=fresh_roles.get(item['id'])
        if r is None:continue
        await asyncio.wait_for(r.edit(color=discord.Color(item['after']),reason='CYLAB visual identity v1.0'),timeout=15)
        applied_roles+=1
    for item in plan['forum_tags']:
        ch=fresh_channels.get(item['id'])
        if not isinstance(ch,discord.ForumChannel):continue
        tags=list(ch.available_tags)+[discord.ForumTag(name=t) for t in item['add']]
        await asyncio.wait_for(ch.edit(available_tags=tags[:20],reason='CYLAB visual identity forum tags'),timeout=15)
        applied_tags+=1
    return {'applied_roles':applied_roles,'applied_tags':applied_tags,'skipped_roles':plan['skipped_roles'],'backup':str(backup_path)}

async def rollback(guild,backup_path):
    """Restore role colors from the last saved brand migration backup (never deletes posts)."""
    p=Path(backup_path)
    if not p.is_file() or p.is_symlink():raise ValueError('Záloha vizuální migrace nebyla nalezena.')
    data=json.loads(p.read_text(encoding='utf-8'))
    if data.get('guild')!=guild.id:raise ValueError('Záloha patří jinému serveru.')
    fresh_roles={r.id:r for r in await asyncio.wait_for(guild.fetch_roles(),timeout=15)}
    restored=0
    for item in data.get('roles',()):
        r=fresh_roles.get(item['id'])
        if r is None or r.managed or r.is_default():continue
        await asyncio.wait_for(r.edit(color=discord.Color(int(item['before'])),reason='CYLAB visual identity rollback'),timeout=15)
        restored+=1
    return {'restored_roles':restored}

# Only known existing names on exact mapped objects; no global string replacement.
CHANNEL_RENAMES={
    'info':{'00 / POLYGON':'00 / CYLAB','01 ━ POLYGON':'01 ━ CYLAB'},
    'brief':{'polygon-brief':'cylab-brief'},
    'internal-chat':{'polygon-team':'cylab-team'},
    'live':{'━━・📊 POLYGON LIVE・━━':'━━・📊 CYLAB LIVE・━━'},
}
async def preview_names(guild,bot_id,roles_map,channels_map,state):
    roles={r.id:r for r in await asyncio.wait_for(guild.fetch_roles(),timeout=15)}
    channels={c.id:c for c in await asyncio.wait_for(guild.fetch_channels(),timeout=15)}
    member=await asyncio.wait_for(guild.fetch_member(bot_id),timeout=10)
    top=max((roles[r].position for r in getattr(member,'_roles',()) if r in roles),default=0)
    plan=[]
    r=roles.get(roles_map.get('Polygon Fellow'))
    if r and r.name=='Polygon Fellow' and not r.managed and not r.is_default() and r.position<top:
        if not any(x.name=='CYLAB Fellow' and x.id!=r.id for x in roles.values()):
            plan.append({'kind':'role','id':r.id,'before':r.name,'after':'CYLAB Fellow'})
    for key,names in CHANNEL_RENAMES.items():
        c=channels.get(state.get('live') if key=='live' else channels_map.get(key))
        if c and c.name in names:
            plan.append({'kind':'channel','id':c.id,'before':c.name,'after':names[c.name]})
    if guild.name in ('POLYGON','Polygon','polygon'):
        plan.append({'kind':'guild','id':guild.id,'before':guild.name,'after':'CYLAB'})
    if member.nick in (None,'POLYGON','Polygon','Polygon Bot') and member.display_name!='CYLAB':
        plan.append({'kind':'nickname','id':bot_id,'before':member.nick,'after':'CYLAB'})
    return plan

async def apply_names(guild,bot_id,roles_map,channels_map,state,plan,backup_dir):
    fresh=await preview_names(guild,bot_id,roles_map,channels_map,state)
    if fresh!=plan:raise ValueError('Názvy se od náhledu změnily. Otevři nový náhled.')
    if not plan:return []
    backup=Path(backup_dir)/('cylab-names-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')+'.json')
    _write_private(backup,{'guild':guild.id,'changes':plan})
    results=[]
    for item in plan:
        try:
            if item['kind']=='role':
                obj=next(r for r in await guild.fetch_roles() if r.id==item['id'])
                if obj.name!=item['before']:raise ValueError('Role se změnila.')
                await obj.edit(name=item['after'],reason='CYLAB: schválené přejmenování')
            elif item['kind']=='channel':
                obj=await guild.fetch_channel(item['id'])
                if obj.name!=item['before'] or obj.guild.id!=guild.id:raise ValueError('Kanál se změnil.')
                await obj.edit(name=item['after'],reason='CYLAB: schválené přejmenování')
            elif item['kind']=='guild':
                if guild.id!=item['id'] or guild.name!=item['before']:raise ValueError('Server se změnil.')
                await guild.edit(name=item['after'],reason='CYLAB: schválené přejmenování')
            elif item['kind']=='nickname':
                obj=await guild.fetch_member(bot_id)
                if obj.nick!=item['before']:raise ValueError('Přezdívka se změnila.')
                await obj.edit(nick=item['after'],reason='CYLAB: schválené přejmenování')
            results.append(item['after']+' — upraveno')
        except (discord.HTTPException,ValueError,StopIteration,asyncio.TimeoutError):
            results.append(item['after']+' — neověřeno')
    return results
