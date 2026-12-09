"""Owner-confirmed organizational appointments, never self-assignable."""
import asyncio
import discord
from discord import app_commands

POSITIONS=('Founder','Directorate','Community Manager','Moderator','Community Staff','Core Team',
           'Infrastructure','Engineering','Research','Education Team','Events Team','Media & Design','Partnerships')
FORBIDDEN=discord.Permissions(administrator=True,manage_roles=True,manage_guild=True,manage_channels=True,manage_webhooks=True).value
NONE=discord.AllowedMentions.none()

def plan_role(role_map,position,roles,bot_ids,gid,target_ids):
    rid=role_map.get(position)
    if position not in POSITIONS or not rid or rid==gid or list(role_map.values()).count(rid)!=1:
        raise ValueError('Funkce není dostupná.')
    role=roles.get(rid)
    if role is None or role.managed or role.name!=position or role.position<=0 or role.permissions.value&FORBIDDEN:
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

class Appointments:
    def __init__(self,bot,guild,role_map):
        self.bot,self.guild,self.roles=bot,guild,dict(role_map);self.lock=asyncio.Lock()
    async def snapshot(self,i,uid,position):
        if i.guild is None or i.guild.id!=self.guild.id or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():
            raise ValueError('Pouze vlastník serveru.')
        g=await self.bot.fetch_guild(self.guild.id)
        if g.id!=self.guild.id or g.owner_id!=i.user.id:raise ValueError('Vlastnictví se změnilo.')
        owner=await g.fetch_member(i.user.id)
        member=await g.fetch_member(uid)
        me=await g.fetch_member(self.bot.user.id)
        if owner.id!=i.user.id or owner.bot or owner.pending or owner.is_timed_out() or member.id!=uid or member.bot or member.pending or member.is_timed_out() or me.id!=self.bot.user.id or not me.bot:
            raise ValueError('Členství nelze ověřit.')
        rows=await g.fetch_roles();roles={r.id:r for r in rows}
        if len(roles)!=len(rows):raise ValueError('Nejednoznačné role.')
        raw=getattr(member,'_roles',None);bot_raw=getattr(me,'_roles',None)
        if raw is None or bot_raw is None:raise ValueError('Členství nelze ověřit.')
        role=plan_role(self.roles,position,roles,bot_raw,g.id,raw)
        # Bind confirmation to exact ACL and role facts, not cached display labels.
        acls=[];seen=set()
        for c in await g.fetch_channels():
            if c.guild.id!=g.id or c.id in seen:raise ValueError('Kanály nelze ověřit.')
            seen.add(c.id)
            ows=getattr(c,'_overwrites',None)
            if ows is None:raise ValueError('ACL nelze ověřit.')
            for o in ows:
                if o.id==role.id and o.is_role():acls.append((c.id,o.allow,o.deny))
        fingerprint=(g.owner_id,uid,role.id,role.position,role.permissions.value,tuple(sorted(raw)),tuple(sorted(acls)))
        return g,member,role,fingerprint
    async def apply(self,i,uid,position,expected):
        async with self.lock:
            g,m,r,current=await self.snapshot(i,uid,position)
            if current!=expected:raise ValueError('Role nebo členství se změnily. Připrav nové potvrzení.')
            if r.id in m._roles:return 'Funkce již byla přidělena.'
            try:await asyncio.wait_for(m.add_roles(r,reason='CYLAB: jmenování potvrzené vlastníkem',atomic=True),timeout=10)
            except (discord.HTTPException,asyncio.TimeoutError):pass
            try:checked=await asyncio.wait_for(g.fetch_member(uid),timeout=8)
            except (discord.HTTPException,asyncio.TimeoutError):return 'Výsledek není ověřen. Zkontroluj členství; neopakuj akci naslepo.'
            if checked.id!=uid or r.id not in (getattr(checked,'_roles',None) or ()):
                return 'Výsledek není ověřen. Zkontroluj členství; neopakuj akci naslepo.'
            return 'Funkce byla přidělena a ověřena.'

def register(bot,guild,roles,respond):
    service=Appointments(bot,guild,roles)
    @bot.tree.command(name='jmenovat',description='Vlastník: jmenovat člena do organizační funkce',guild=guild)
    @app_commands.choices(funkce=[app_commands.Choice(name=x,value=x) for x in POSITIONS])
    async def appointment(i:discord.Interaction,clen:discord.Member,funkce:app_commands.Choice[str]):
        if i.guild is None or i.guild.id!=guild.id or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():
            return await respond(i,'Pouze vlastník serveru.')
        await i.response.defer(ephemeral=True,thinking=True)
        try:g,m,r,expected=await asyncio.wait_for(service.snapshot(i,clen.id,funkce.value),timeout=30)
        except (discord.HTTPException,asyncio.TimeoutError,ValueError,AttributeError,KeyError):
            return await i.followup.send('Funkci nelze bezpečně ověřit.',ephemeral=True,allowed_mentions=NONE)
        uid=i.user.id;target=m.id;position=funkce.value
        class Confirm(discord.ui.View):
            def __init__(self):super().__init__(timeout=180);self.used=False
            @discord.ui.button(label='Potvrdit jmenování',style=discord.ButtonStyle.primary)
            async def accept(self,j,button):
                if self.used or j.user.id!=uid:return await respond(j,'Potvrzení není dostupné.')
                self.used=True;self.stop();await j.response.defer(ephemeral=True,thinking=True)
                try:result=await asyncio.wait_for(service.apply(j,target,position,expected),timeout=50)
                except (discord.HTTPException,asyncio.TimeoutError,ValueError,AttributeError,KeyError):
                    result='Jmenování nelze ověřit. Zkontroluj členství před dalším pokusem.'
                await j.followup.send(result,ephemeral=True,allowed_mentions=NONE)
        perms=', '.join(k for k,v in r.permissions if v) or 'bez globálních práv'
        e=discord.Embed(title='CYLAB | Jmenování do funkce',description=f'Člen <@{target}> → <@&{r.id}>\nPřidá pouze tuto funkční roli. Ostatní role a ověření členství zůstávají beze změny.',color=0xE15C19)
        e.add_field(name='Globální oprávnění role',value=perms[:1024],inline=False)
        e.add_field(name='Kanálové ACL',value=f'{len(expected[-1])} evidovaných přepisů. Potvrzením získá člen přístup podle těchto existujících ACL.',inline=False)
        await i.followup.send(embed=e,view=Confirm(),ephemeral=True,allowed_mentions=NONE)
    return service
