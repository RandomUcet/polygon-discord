"""Owner-confirmed organizational appointments, never self-assignable."""
import asyncio
import io
import discord
from discord import app_commands
from role_names import matches_role_name
from permission_audit import Role,Overwrite,effective,base_bits

# Coherent reduced organizational positions (zero redundant legacy team roles).
POSITIONS=('Founder','Directorate','Community Manager','Moderator','Education Team','Events Team','Infrastructure',
           'Honorary Member','Mentor','Contributor','ACL · Editorial','ACL · Internal','ACL · CYLAB',
           'ACL · CYRIS','ACL · EXCON','ACL · Beta Testing')
MODERATOR_BITS=discord.Permissions(view_audit_log=True,manage_messages=True,manage_threads=True,
    kick_members=True,ban_members=True,moderate_members=True,manage_nicknames=True,
    mute_members=True,deafen_members=True,move_members=True).value
MANAGER_BITS=MODERATOR_BITS|discord.Permissions(manage_events=True,create_events=True).value
ROLE_CEILINGS={'Moderator':MODERATOR_BITS,'Community Manager':MANAGER_BITS}
FORBIDDEN=discord.Permissions(administrator=True,manage_roles=True,manage_guild=True,manage_channels=True,manage_webhooks=True).value
NONE=discord.AllowedMentions.none()

OWNER_PROFILE=('Founder','Directorate','Administrator','Infrastructure','Community')

def owner_role_plan(role_map,roles,gid,bot_ids,owner_ids):
    """Only the five mapped owner-profile roles; no role edits or hierarchy changes."""
    if not (set(bot_ids)|set(owner_ids)|{gid})<=roles.keys():
        raise ValueError('Členství nelze ověřit.')
    rank=lambda r:(r.position,-r.id)
    top=max((roles[x] for x in set(bot_ids)|{gid}),key=rank)
    rights=discord.Permissions(0)
    for x in set(bot_ids)|{gid}:rights.value|=roles[x].permissions.value
    pending=[];blocked={}
    for key in OWNER_PROFILE:
        rid=role_map.get(key);role=roles.get(rid)
        if rid==gid or role is None or list(role_map.values()).count(rid)!=1 or role.managed or role.position<=0 or not matches_role_name(key,role.name):
            blocked[key]='Role není dostupná v instalační mapě.'
        elif rid in owner_ids:continue
        elif key=='Community' and role.permissions.value&~discord.Permissions(create_instant_invite=True,change_nickname=True).value:
            blocked[key]='Community má neočekávaná globální práva.'
        elif not (rights.manage_roles or rights.administrator) or rank(role)>=rank(top):
            blocked[key]='Role je nad botem nebo bot nemá Manage Roles.'
        else:pending.append(role)
    return pending,blocked

def plan_role(role_map,position,roles,bot_ids,gid,target_ids,*,remove=False):
    rid=role_map.get(position)
    if position not in POSITIONS or not rid or rid==gid or list(role_map.values()).count(rid)!=1:
        raise ValueError('Funkce není dostupná.')
    role=roles.get(rid)
    if role is None or role.managed or not matches_role_name(position,role.name) or role.position<=0 or (not remove and role.permissions.value&~ROLE_CEILINGS.get(position,0)):
        raise ValueError('Role má neočekávanou identitu nebo privilegia.')
    if not (set(bot_ids)|set(target_ids)|{gid})<=roles.keys():raise ValueError('Role člena nelze ověřit.')
    rank=lambda r:(r.position,-r.id)
    top=max((roles[x] for x in set(bot_ids)|{gid}),key=rank)
    bits=0
    for x in set(bot_ids)|{gid}:bits|=roles[x].permissions.value
    p=discord.Permissions(bits)
    if not (p.manage_roles or p.administrator) or rank(role)>=rank(top):
        raise ValueError('Bot nemůže bezpečně spravovat funkci.')
    return role

def access_projection(gid,uid,owner_id,roles,member_ids,role_id,channels,remove=False):
    """Compare actual aggregate role ACLs, with explicit owner/admin handling.
    Only guild channels, not private-thread memberships or pending/timeouts.
    """
    facts={rid:Role(rid,r.position,r.permissions.value,r.managed) for rid,r in roles.items()}
    before=set(member_ids);after=before-{role_id} if remove else before|{role_id}
    def bits(ids,overwrites):
        if uid==owner_id:return discord.Permissions.all().value
        return effective(facts,gid,ids,uid,overwrites,strip_admin=False)
    def visible(b):return discord.Permissions(b).view_channel
    def usable(b):
        p=discord.Permissions(b)
        if not p.view_channel:return 0
        # The projection is intentionally limited to visibility, message sending,
        # thread sending and voice connection. Other raw changes remain in the ACL attachment.
        return (int(p.send_messages)|int(p.send_messages_in_threads)<<1|int(p.connect)<<2)
    result=[]
    for cid,ows in sorted(channels):
        b,a=bits(before,ows),bits(after,ows)
        if visible(b)!=visible(a) or usable(b)!=usable(a):
            result.append((cid,visible(b),visible(a),usable(b),usable(a)))
    def global_bits(ids):
        if uid==owner_id:return discord.Permissions.all().value
        raw=base_bits(facts,gid,ids,strip_admin=False)
        return discord.Permissions.all().value if discord.Permissions(raw).administrator else raw
    return (global_bits(before),global_bits(after),tuple(result))

def projection_report(projection):
    before,after,rows=projection
    lines=['Projekce souhrnných práv člena ze všech rolí a kanálových ACL.',
           'Změny globálních práv:', '  Přidáno: '+permission_names(after&~before),
           '  Odebráno: '+permission_names(before&~after),'',
           'Viditelnost, psaní, psaní ve vláknech a připojení k hlasu.',
           'Nezahrnuje členství v soukromých vláknech ani omezení timeoutem.']
    for cid,b,a,bu,au in rows:
        def fmt(v,u):
            if not v:return 'skrytý'
            return 'viditelný'+''.join(' / '+label for bit,label in ((1,'psaní'),(2,'vlákna'),(4,'hlas')) if u&bit)
        lines.append(f'{cid}: {fmt(b,bu)} → {fmt(a,au)}')
    return '\n'.join(lines)

class Appointments:
    def __init__(self,bot,guild,role_map):
        self.bot,self.guild,self.roles=bot,guild,dict(role_map);self.lock=asyncio.Lock()
    async def owner_profile(self,i):
        if i.guild is None or i.guild.id!=self.guild.id or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():
            raise ValueError('Pouze vlastník serveru.')
        async with self.lock:
            g=await self.bot.fetch_guild(self.guild.id)
            if g.id!=self.guild.id or g.owner_id!=i.user.id:raise ValueError('Vlastnictví se změnilo.')
            owner=await g.fetch_member(i.user.id)
            me=await g.fetch_member(self.bot.user.id)
            if owner.id!=g.owner_id or owner.bot or owner.pending or owner.is_timed_out() or me.id!=self.bot.user.id or not me.bot:
                raise ValueError('Členství nelze ověřit.')
            rows=await g.fetch_roles();roles={r.id:r for r in rows}
            if len(rows)!=len(roles):raise ValueError('Nejednoznačné role.')
            raw=getattr(owner,'_roles',None);bot_raw=getattr(me,'_roles',None)
            if raw is None or bot_raw is None:raise ValueError('Členství nelze ověřit.')
            before=set(raw)
            pending,blocked=owner_role_plan(self.roles,roles,g.id,set(bot_raw),before)
            if pending:
                try:await asyncio.wait_for(owner.add_roles(*pending,atomic=True,reason='CYLAB: profil potvrzen skutečným vlastníkem'),timeout=30)
                except (discord.HTTPException,asyncio.TimeoutError):pass
                try:checked=await asyncio.wait_for(g.fetch_member(owner.id),timeout=10)
                except (discord.HTTPException,asyncio.TimeoutError):return {key:'Výsledek nelze ověřit.' for key in OWNER_PROFILE}
                if checked.id!=owner.id or getattr(checked,'_roles',None) is None:
                    return {key:'Výsledek nelze ověřit.' for key in OWNER_PROFILE}
                after=set(checked._roles)
            else:after=before
            return {key:blocked.get(key,'Ponecháno' if self.roles.get(key) in before and self.roles.get(key) in after else 'Přiděleno' if self.roles.get(key) in after else 'Nepřiděleno; zkontroluj hierarchii.') for key in OWNER_PROFILE}

    async def snapshot(self,i,uid,position,remove=False):
        if i.guild is None or i.guild.id!=self.guild.id or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():
            raise ValueError('Pouze vlastník serveru.')
        g=await self.bot.fetch_guild(self.guild.id)
        if g.id!=self.guild.id or g.owner_id!=i.user.id:raise ValueError('Vlastnictví se změnilo.')
        owner=await g.fetch_member(i.user.id)
        member=await g.fetch_member(uid)
        me=await g.fetch_member(self.bot.user.id)
        if owner.id!=i.user.id or owner.bot or owner.pending or owner.is_timed_out() or member.id!=uid or member.bot or (not remove and (member.pending or member.is_timed_out())) or me.id!=self.bot.user.id or not me.bot:
            raise ValueError('Členství nelze ověřit.')
        rows=await g.fetch_roles();roles={r.id:r for r in rows}
        if len(roles)!=len(rows):raise ValueError('Nejednoznačné role.')
        raw=getattr(member,'_roles',None);bot_raw=getattr(me,'_roles',None)
        if raw is None or bot_raw is None:raise ValueError('Členství nelze ověřit.')
        role=plan_role(self.roles,position,roles,bot_raw,g.id,raw,remove=remove)
        # Bind confirmation to exact ACL and role facts, not cached display labels.
        acls=[];seen=set();channel_facts=[]
        for c in await g.fetch_channels():
            if c.guild.id!=g.id or c.id in seen:raise ValueError('Kanály nelze ověřit.')
            seen.add(c.id)
            ows=getattr(c,'_overwrites',None)
            if ows is None:raise ValueError('ACL nelze ověřit.')
            normalized=[]
            for o in ows:
                kind='role' if o.is_role() else 'member' if o.is_member() else None
                if kind is None:raise ValueError('Neznámé ACL.')
                normalized.append(Overwrite(kind,o.id,o.allow,o.deny))
                if o.id==role.id and o.is_role():
                    if not remove and o.allow&FORBIDDEN:
                        raise ValueError('Role má neočekávaná kanálová správcovská práva.')
                    acls.append((c.id,o.allow,o.deny))
            channel_facts.append((c.id,normalized))
        projection=access_projection(g.id,uid,g.owner_id,roles,raw,role.id,channel_facts,remove)
        fingerprint=(g.owner_id,uid,role.id,role.position,role.permissions.value,projection,tuple(sorted(raw)),tuple(sorted(acls)))
        return g,member,role,fingerprint
    async def apply(self,i,uid,position,expected,remove=False):
        async with self.lock:
            g,m,r,current=await self.snapshot(i,uid,position,remove=remove)
            if current!=expected:raise ValueError('Role nebo členství se změnily. Připrav nové potvrzení.')
            if (r.id in m._roles)!=remove:
                return 'Role již je odebrána.' if remove else 'Funkce již byla přidělena.'
            operation=m.remove_roles if remove else m.add_roles
            reason='CYLAB: odvolání potvrzené vlastníkem' if remove else 'CYLAB: jmenování potvrzené vlastníkem'
            try:await asyncio.wait_for(operation(r,reason=reason,atomic=True),timeout=10)
            except (discord.HTTPException,asyncio.TimeoutError):pass
            try:checked=await asyncio.wait_for(g.fetch_member(uid),timeout=8)
            except (discord.HTTPException,asyncio.TimeoutError):return 'Výsledek není ověřen. Zkontroluj členství; neopakuj akci naslepo.'
            raw=getattr(checked,'_roles',None)
            if checked.id!=uid or raw is None or (r.id in raw)==remove:
                return 'Výsledek není ověřen. Zkontroluj členství; neopakuj akci naslepo.'
            return 'Role byla odebrána a ověřena.' if remove else 'Funkce byla přidělena a ověřena.'

def permission_names(bits):
    return ', '.join(k for k,v in discord.Permissions(bits) if v) or '—'

def acl_report(entries):
    lines=['Přímé kanálové přepisy této role (ID, povoleno, zakázáno).',
           'Nejde o výpočet výsledných práv člena ze všech jeho rolí.','']
    for cid,allow,deny in entries:
        lines.extend([f'Kanál/kategorie {cid}',f'  Povolit: {permission_names(allow)} (mask {allow})',
                      f'  Zakázat: {permission_names(deny)} (mask {deny})',''])
    return '\n'.join(lines)

def register(bot,guild,roles,respond):
    service=Appointments(bot,guild,roles)
    choices=[app_commands.Choice(name=x,value=x) for x in POSITIONS]

    async def preview(i,clen,funkce,remove=False):
        if i.guild is None or i.guild.id!=guild.id or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():
            return await respond(i,'Pouze vlastník serveru.')
        await i.response.defer(ephemeral=True,thinking=True)
        try:g,m,r,expected=await asyncio.wait_for(service.snapshot(i,clen.id,funkce.value,remove=remove),timeout=30)
        except (discord.HTTPException,asyncio.TimeoutError,ValueError,AttributeError,KeyError):
            return await i.followup.send('Funkci nelze bezpečně ověřit.',ephemeral=True,allowed_mentions=NONE)
        if (r.id in expected[-2])!=remove:
            return await i.followup.send('Člen tuto roli nemá.' if remove else 'Člen již tuto roli má.',ephemeral=True,allowed_mentions=NONE)
        uid=i.user.id;target=m.id;position=funkce.value
        class Confirm(discord.ui.View):
            def __init__(self):super().__init__(timeout=180);self.used=False
            @discord.ui.button(label='Potvrdit změnu',style=discord.ButtonStyle.danger if remove else discord.ButtonStyle.primary)
            async def accept(self,j,button):
                if self.used or j.user.id!=uid:return await respond(j,'Potvrzení není dostupné.')
                self.used=True;self.stop();await j.response.defer(ephemeral=True,thinking=True)
                try:result=await asyncio.wait_for(service.apply(j,target,position,expected,remove=remove),timeout=50)
                except (discord.HTTPException,asyncio.TimeoutError,ValueError,AttributeError,KeyError):
                    result='Změnu nelze ověřit. Zkontroluj členství před dalším pokusem.'
                await j.followup.send(result,ephemeral=True,allowed_mentions=NONE)
        operation='Odvolání' if remove else 'Jmenování'
        effect=('Odebere pouze tuto roli; jiné role mohou nadále poskytovat přístup.' if remove
                else 'Přidá pouze tuto roli. Ostatní role a ověření členství zůstávají beze změny.')
        e=discord.Embed(title=f'CYLAB | {operation}',description=f'Člen <@{target}> · <@&{r.id}>\n{effect}',color=0xE15C19)
        e.add_field(name='Globální oprávnění role',value=permission_names(r.permissions.value)[:1024],inline=False)
        acl=expected[-1]
        visible=' · '.join(f'<#{cid}>' for cid,_,_ in acl[:12]) or 'Žádné'
        if len(acl)>12:visible+=f' · dalších {len(acl)-12}'
        e.add_field(name=f'Přímé kanálové ACL ({len(acl)})',value=visible,inline=False)
        before,after,changes=expected[-3]
        added=sum(not b and a for _,b,a,_,_ in changes)
        lost=sum(b and not a for _,b,a,_,_ in changes)
        e.add_field(name='Výsledný přístup člena',value=f'Nově viditelné: {added} · skryté: {lost} · změněné kanály: {len(changes)}',inline=False)
        e.set_footer(text='Projekce přístupu a přímá ACL v příloze. Potvrzení platí 3 minuty.')
        report=discord.File(io.BytesIO((projection_report(expected[-3])+'\n\n'+acl_report(acl)).encode('utf-8')),filename='cylab-role-acl.txt')
        await i.followup.send(embed=e,view=Confirm(),file=report,ephemeral=True,allowed_mentions=NONE)

    @bot.tree.command(name='role-vlastnika',description='Vlastník: doplnit si základní role CYLAB',guild=guild)
    async def owner_profile(i:discord.Interaction):
        if i.guild is None or i.guild.id!=guild.id or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():
            return await respond(i,'Pouze vlastník serveru.')
        await i.response.defer(ephemeral=True,thinking=True)
        try:result=await asyncio.wait_for(service.owner_profile(i),timeout=90)
        except (discord.HTTPException,asyncio.TimeoutError,ValueError,AttributeError,KeyError):
            return await i.followup.send('Profil vlastníka nelze ověřit. Zkontroluj role před opakováním.',ephemeral=True,allowed_mentions=NONE)
        text='**Role vlastníka CYLAB**\\n'+'\\n'.join(f'{key} — {status}' for key,status in result.items())+'\\nOstatní role zůstaly beze změny. Zájmy a odběry nastav přes /role.'
        await i.followup.send(text,ephemeral=True,allowed_mentions=NONE)

    @bot.tree.command(name='jmenovat',description='Vlastník: přidělit organizační nebo projektovou roli',guild=guild)
    @app_commands.choices(funkce=choices)
    async def appointment(i:discord.Interaction,clen:discord.Member,funkce:app_commands.Choice[str]):
        await preview(i,clen,funkce)

    @bot.tree.command(name='odvolat',description='Vlastník: odebrat organizační nebo projektovou roli',guild=guild)
    @app_commands.choices(funkce=choices)
    async def revoke(i:discord.Interaction,clen:discord.Member,funkce:app_commands.Choice[str]):
        await preview(i,clen,funkce,remove=True)
    return service
