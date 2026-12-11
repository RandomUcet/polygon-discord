"""Single owner action for the existing CYLAB public entry. Only mapped public ACLs."""
import asyncio,copy
import discord
from core import MODERATION_STAFF,PUBLISH
from role_names import matches_role_name
from topology_migration import KEEP,_norm_overwrites,_build_discord_overwrites,effective_bits,_fetch_onboarding_safe,_plan_onboarding,_edit_onboarding,PROTECTED_ROLES
from verification_grant import GrantPolicy,VIEW,MEMBER_BITS,check_channel_acl,raw_ids,COMMUNITY_GLOBAL_BITS,COMMUNITY_CHANNEL_BITS,public_clone,safe_public_channel,community_row

NONE=discord.AllowedMentions.none()
READ=discord.Permissions(read_message_history=True,use_application_commands=True).value
ENTRY_WRITE=discord.Permissions(send_messages=True,send_messages_in_threads=True,create_public_threads=True,create_private_threads=True,add_reactions=True).value
PUBLISH_BOT=discord.Permissions(view_channel=True,send_messages=True,read_message_history=True,embed_links=True,attach_files=True).value
TEXT_MEMBER=MEMBER_BITS & ~discord.Permissions(connect=True,speak=True,stream=True,use_voice_activation=True).value
VOICE_MEMBER=discord.Permissions(view_channel=True,connect=True,speak=True,stream=True,use_voice_activation=True,read_message_history=True,use_application_commands=True).value
READ_ONLY={'directory',*PUBLISH}
PUBLISH_WRITE=discord.Permissions(send_messages=True,embed_links=True,attach_files=True,send_messages_in_threads=True,create_public_threads=True,create_private_threads=True,add_reactions=True).value

# Only these channel-level member operations are available on managed public
# surfaces. Administrative global permissions remain separately role-scoped.
PUBLIC_USAGE=MEMBER_BITS|discord.Permissions(create_private_threads=True,create_instant_invite=True).value
VOICE_BOT=discord.Permissions(view_channel=True,connect=True,move_members=True,manage_channels=True).value

def static_public_rows(gid,rm,key,bot_id,before,*,lab_enabled=False):
    """Exact static role ACLs. Preserve explicit individual DENIES, never hidden grants."""
    cid=rm['Community']
    staff={rm[k] for k in (*MODERATION_STAFF,'Founder','Directorate') if k in rm}
    entry=key=='welcome';always=key in ('rules','panel');paused=key=='labaccess' and not lab_enabled
    def row(typ,id,allow=0,deny=0):return dict(type=typ,id=id,allow=allow,deny=deny)
    if key in ('voice_category','voice_entry'):
        # Match DynamicVoice.base_acl exactly: CONNECT is controlled by room
        # mode using the guild member baseline, not a Community allow.
        if any(x['id'] not in {gid,cid,bot_id} for x in before):
            raise ValueError('Dynamic Voice obsahuje vlastní ACL; nejprve ověř konfiguraci vstupu.')
        rows=[row('role',gid,deny=VIEW),row('role',cid,allow=VIEW),row('member',bot_id,allow=VOICE_BOT)]
        return sorted(rows,key=lambda x:(x['type'],x['id']))
    readonly=key in READ_ONLY or entry or always
    use=VIEW|READ if readonly else VOICE_MEMBER if key=='lobby' else TEXT_MEMBER
    baseline=VIEW|READ if entry or always else 0
    # On writable public channels, CREATE_INSTANT_INVITE is inherited from
    # the owner's live global role setting. Do not pin an allow that survives
    # later role revocation. Read-only and private surfaces remain restricted.
    invite=discord.Permissions(create_instant_invite=True).value
    usage=PUBLIC_USAGE if readonly or paused or key=='lobby' else PUBLIC_USAGE&~invite
    rows=[row('role',gid,allow=baseline,deny=usage&~baseline)]
    if entry:rows.append(row('role',cid,deny=VIEW))
    elif not always and not paused:rows.append(row('role',cid,allow=use))
    # Staff exemption matches member_verified. It is not owner authorization.
    role_allows={}
    if paused:
        if 'Administrator' in rm:role_allows[rm['Administrator']]=VIEW|READ
    else:
        for rid in staff:role_allows[rid]=use
        if key in PUBLISH:
            for role in PUBLISH[key][2]:
                if role in rm:
                    rid=rm[role]
                    role_allows[rid]=role_allows.get(rid,0)|(PUBLISH_BOT&~VIEW)
        rows.append(row('member',bot_id,allow=(PUBLISH_BOT|READ|(VOICE_MEMBER if key=='lobby' else 0))))
    for rid,bits in role_allows.items():
        if rid not in (gid,cid):rows.append(row('role',rid,allow=bits))
    for x in before:
        if x['type']=='member' and x['id']!=bot_id and x['deny']:
            rows.append(row('member',x['id'],deny=x['deny']))
    return sorted(rows,key=lambda x:(x['type'],x['id']))

def public_plan(gid,owner,rm,cm,sm,roles,channels,bot_id,*,voice_rooms=(),lab_enabled=False,previous_policy=None):
    cid=rm.get('Community')
    role=roles.get(cid)
    if not role or role.managed or role.permissions.value&~COMMUNITY_GLOBAL_BITS or role.position<=0 or gid not in roles or roles[gid].permissions.administrator:
        raise ValueError('Role Community nebo @everyone není bezpečná.')
    if len(set(rm.values()))!=len(rm) or gid in rm.values():raise ValueError('Nejednoznačná mapa rolí.')
    policy_keys={'Community',*MODERATION_STAFF,'Founder','Directorate',*(k for v in PUBLISH.values() for k in v[2])}
    for key in policy_keys:
        if key in rm and (rm[key] not in roles or getattr(roles[rm[key]],'managed',False) or (hasattr(roles[rm[key]],'name') and not matches_role_name(key,roles[rm[key]].name))):raise ValueError('Neplatná role veřejné brány: '+key)
    targets={k:cm.get(k) for k in sorted(KEEP)}
    targets['panel']=sm.get('panel')
    vc,ve=sm.get('voice_category'),sm.get('voice_entry')
    if vc or ve:
        if not vc or not ve:raise ValueError('Dynamic Voice nemá úplnou mapu.')
        targets.update(voice_category=vc,voice_entry=ve)
    if any(v is None or v not in channels for v in targets.values()) or len(set(targets.values()))!=len(targets):
        raise ValueError('Chybí mapovaný veřejný kanál.')
    if any(ch.guild.id!=gid or ch.id!=id or getattr(ch,'_overwrites',None) is None for id,ch in channels.items()):
        raise ValueError('Neúplný seznam kanálů.')
    if vc and (not isinstance(channels[vc],discord.CategoryChannel) or not isinstance(channels[ve],discord.VoiceChannel) or channels[ve].category_id!=vc):
        raise ValueError('Mapa Dynamic Voice nesouhlasí.')
    if any(isinstance(channels[v],discord.CategoryChannel) for k,v in targets.items() if k!='voice_category'):
        raise ValueError('Mapa veřejného kanálu nesmí odkazovat na kategorii.')
    # Never edit audit, internal or ticket channels (nor public categories other than the managed voice category).
    known=set(targets.values())
    changes=[];acl=[];expected={}
    def row_change(rows,typ,id,allow=0,deny=0,clear=VIEW):
        row=next((x for x in rows if x['type']==typ and x['id']==id),None)
        if row is None:
            row={'type':typ,'id':id,'allow':0,'deny':0};rows.append(row)
        row['allow']=(row['allow']&~clear)|allow
        row['deny']=(row['deny']&~clear)|deny
    for key,id in targets.items():
        ch=channels[id];before=_norm_overwrites(ch)
        after=static_public_rows(gid,rm,key,bot_id,before,lab_enabled=lab_enabled)
        entry=key=='welcome';always=key in ('rules','panel');paused=key=='labaccess' and not lab_enabled
        expected[id]=(entry or always,always or (not entry and not paused))
        if before!=after:changes.append((id,before,after))
        for x in after:
            if x['type']=='role' and x['id']==cid:acl.append((id,x['allow'],x['deny']))
    # Current managed temporary rooms keep their private/locked mode.
    for id in voice_rooms:
        if id not in channels or id in known or not vc or not isinstance(channels[id],discord.VoiceChannel) or channels[id].category_id!=vc:
            raise ValueError('Nesouhlasí evidence dočasné hlasové místnosti.')
        known.add(id);before=_norm_overwrites(channels[id]);after=copy.deepcopy(before)
        private=any(x['type']=='role' and x['id']==gid and x['deny']&VIEW for x in before) and not any(x['type']=='role' and x['id']==cid and x['allow']&VIEW for x in before)
        row_change(after,'role',gid,deny=VIEW)
        if not private:row_change(after,'role',cid,allow=VIEW)
        after=sorted([x for x in after if x['allow'] or x['deny']],key=lambda x:(x['type'],x['id']))
        if before!=after:changes.append((id,before,after))
    # Preserve safe copies and explicitly approved custom channels. No edits to them.
    existing_policy=previous_policy or GrantPolicy(gid,owner,cid,frozenset({targets['welcome']}),tuple(sorted(acl)),vc)
    custom_categories={getattr(channels[v],'category_id',None) for k,v in targets.items() if k in KEEP-{'welcome','rules','labaccess'}}
    # Do not silently grant access outside the explicit public set.
    for id,ch in channels.items():
        if id in known:continue
        rows=_norm_overwrites(ch)
        if any(x['type']=='role' and x['id']==cid for x in rows):
            previously_approved=(id in existing_policy.checked_acl() and id not in existing_policy.entry_channels and getattr(ch,'category_id',None) is not None and ch.category_id in custom_categories and id not in cm.values() and id not in sm.values() and isinstance(ch,(discord.TextChannel,discord.ForumChannel)))
            if safe_public_channel(ch,existing_policy) and (previously_approved or (id not in cm.values() and id not in sm.values() and public_clone(ch,list(channels.values()),existing_policy))):
                a,d=community_row(ch,existing_policy);acl.append((id,a,d));continue
            raise ValueError('Community má oprávnění mimo veřejné kanály: '+ch.name+'; použij /overeni kanal.')
        if not isinstance(ch,discord.CategoryChannel) and any(discord.Permissions(effective_bits(gid,ids,roles,rows)).view_channel for ids in (set(),{cid})):
            raise ValueError('Další veřejný kanál mimo známou mapu: '+ch.name)
    policy=GrantPolicy(gid,owner,cid,frozenset({targets['welcome']}),tuple(sorted(acl)),vc,frozenset(id for id,_,_ in acl if id not in targets.values()))
    policy.checked_acl()
    for id,before,after in changes:
        if id in expected:
            pair=tuple(discord.Permissions(effective_bits(gid,ids,roles,after)).view_channel for ids in (set(),{cid}))
            if pair!=expected[id]:raise ValueError('Přístup nelze nastavit: '+channels[id].name)
    return policy,changes,expected

async def ensure_panel(s,ch):
    from verification_service import verification_panel_embed
    mid=s.state.get('verification_panel')
    e=verification_panel_embed(s.channels.get('rules'),s.state.get('panel'))
    if mid:
        try:m=await ch.fetch_message(mid)
        except discord.NotFound:m=None
        if m is not None:
            if m.author.id!=s.bot.user.id or m.webhook_id is not None or len(m.embeds)!=1 or not (m.embeds[0].footer.text or '').startswith('CYLAB / OVĚŘENÍ PŘÍSTUPU'):
                raise ValueError('Evidovaný panel nepatří ověřování.')
            await m.edit(embed=e,view=s.panel_view(),allowed_mentions=NONE)
            return m
    m=await ch.send(embed=e,view=s.panel_view(),allowed_mentions=NONE)
    s.state.put('verification_panel',m.id)
    return m

async def launch(s,i,*,reconcile=False):
    g=await s.bot.fetch_guild(s.guild_id)
    if g.id!=s.guild_id or g.owner_id!=i.user.id:raise ValueError('Nesouhlasí vlastník serveru.')
    owner=await g.fetch_member(i.user.id)
    if owner.id!=i.user.id or owner.bot or owner.pending or owner.is_timed_out():raise ValueError('Vlastník není dostupný.')
    role_rows=await g.fetch_roles();channel_rows=await g.fetch_channels()
    roles={r.id:r for r in role_rows};channels={c.id:c for c in channel_rows}
    if len(roles)!=len(role_rows) or len(channels)!=len(channel_rows):raise ValueError('Neúplný seznam rolí nebo kanálů.')
    me=await g.fetch_member(s.bot.user.id)
    from verification_service import bot_grant_findings
    findings=bot_grant_findings(g.id,s.roles,roles,me,s.bot.user.id)
    if findings:raise ValueError(findings[0])
    sm=s.state.data['objects']
    voice_ids=[int(r['channel']) for r in s.voice.store.all() if r['channel']] if s.voice else []
    policy,changes,expected=public_plan(g.id,g.owner_id,s.roles,s.channels,sm,roles,channels,s.bot.user.id,voice_rooms=voice_ids,lab_enabled=bool(s.lab_enabled()),previous_policy=s.store.load_policy())
    raw=await _fetch_onboarding_safe(g,timeout=90)
    ob=_plan_onboarding(raw,s.roles,s.channels,sm)
    if not ob['available']:raise ValueError('Discord Onboarding nelze načíst.')
    # Disable the native wizard, but keep safe prompts and existing metadata. Rules screening is independent.
    original=ob['before'];desired=copy.deepcopy(original);desired['enabled']=False
    protected={s.roles[k] for k in PROTECTED_ROLES if k in s.roles}
    for prompt in desired['prompts']:
        for option in prompt['options']:
            option['role_ids']=[rid for rid in option['role_ids'] if rid not in protected]
        prompt['options']=[o for o in prompt['options'] if o['role_ids'] or o['channel_ids']]
    desired['prompts']=[p for p in desired['prompts'] if p['options']]
    old_mode=s.store.state();old_policy=s.store.load_policy()
    if reconcile:
        if not old_mode['enabled'] or old_policy is None:raise ValueError('Aktivní ověřovací politika chybí.')
        if desired!=original:raise ValueError('Nativní onboarding se změnil. Použij /overeni spustit.')
    else:await ensure_panel(s,channels[s.channels['welcome']])
    applied=[];onboarding_changed=False
    try:
        if desired!=original:
            onboarding_changed=True
            await _edit_onboarding(g,desired,'CYLAB: jednotný vstup přes ověřovací panel')
        check=_plan_onboarding(await _fetch_onboarding_safe(g,timeout=90),s.roles,s.channels,sm)
        if not check['available'] or check['enabled'] or check['protected_role_bypasses']:
            raise ValueError('Nativní onboarding se nepodařilo vypnout.')
        # Publish access before enabling commands. A failed operation restores only changed ACLs.
        for id,before,after in changes:
            current=await g.fetch_channel(id)
            if _norm_overwrites(current)==after:continue
            if _norm_overwrites(current)!=before:raise ValueError('Oprávnění kanálu se mezitím změnila: '+current.name)
            applied.append((id,before,after))
            await current.edit(overwrites=_build_discord_overwrites(g,after,roles,g.id),reason='CYLAB: komunitní ověření')
        fresh={c.id:c for c in await g.fetch_channels()}
        check_channel_acl(fresh.values(),policy)
        for id,before,after in changes:
            if id not in fresh or _norm_overwrites(fresh[id])!=after:raise ValueError('ACL nebyla potvrzena: '+str(id))
        for id,pair in expected.items():
            if id not in fresh or tuple(discord.Permissions(effective_bits(g.id,ids,roles,_norm_overwrites(fresh[id]))).view_channel for ids in (set(),{policy.role_id}))!=pair:
                raise ValueError('Přístup nebyl potvrzen: '+str(id))
        s.store.save_policy(policy,i.user.id)
        s.store.set_mode(i.user.id,enabled=True,enforce_commands=bool(old_mode['enforce_commands']) if reconcile else True)
    except Exception:
        # Keep the existing mode and restore known changes only. Do not retry uncertain writes.
        failures=[]
        for id,before,after in reversed(applied):
            try:
                current=await g.fetch_channel(id)
                if _norm_overwrites(current)==after:await current.edit(overwrites=_build_discord_overwrites(g,before,roles,g.id),reason='CYLAB: návrat vstupního nastavení')
                elif _norm_overwrites(current)!=before:failures.append(id)
            except Exception:failures.append(id)
        if onboarding_changed:
            try:await _edit_onboarding(g,original,'CYLAB: návrat onboardingu')
            except Exception:failures.append('onboarding')
        if old_policy is not None:s.store.save_policy(old_policy,i.user.id)
        s.store.set_mode(i.user.id,enabled=bool(old_mode['enabled']),enforce_commands=bool(old_mode['enforce_commands']))
        if failures:raise ValueError('Změna se nezdařila a některé návraty nelze potvrdit. Zkontroluj vstupní kanál a Desk.')
        raise
    return {'welcome':s.channels['welcome'],'changed':len(changes)}
