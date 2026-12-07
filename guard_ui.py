"""Owner policy configuration and moderator incident review. No automatic sanctions."""
import discord
from discord import app_commands
from guard import RULES

class GuardService:
    def __init__(self,bot,guild,audit,store,roles,member_events):
        self.bot,self.guild,self.audit,self.store,self.roles,self.member_events=bot,guild,audit,store,roles,member_events
        self.staff={roles[k] for k in ('Administrator','Moderator') if k in roles}
    def message(self,m):
        if not self.audit.active() or not self.bot.installed or not self.bot.is_ready() or m.author.bot or m.webhook_id or not self.audit.visible_public(m.channel):return
        if not isinstance(m.author,discord.Member):return
        # Count distinct directly mentioned users and roles; everyone/here is a separate high-impact mention.
        count=len({x.id for x in m.mentions})+len({x.id for x in m.role_mentions})
        if m.mention_everyone:count=max(count,self.store.rules()['mentions']['threshold'])
        return self.store.message(m.author.id,m.channel.id,m.id,[r.id for r in m.author.roles],count)
    def join(self,m):
        if self.member_events and self.audit.active() and self.bot.installed and self.bot.is_ready() and m.guild.id==self.guild.id and not m.bot:
            self.store.join(m.id,[r.id for r in m.roles])
    def register(self,embed,respond,check_guild):
        group=app_commands.Group(name='guard',description='Polygon Guard: pravidla a bezpečnostní incidenty')
        none=discord.AllowedMentions.none()
        def allowed(i,owner=False):
            if not check_guild(i) or i.user.bot or i.user.pending or i.user.is_timed_out():return False
            return i.user.id==i.guild.owner_id or (not owner and bool(self.staff&{r.id for r in i.user.roles}) and i.user.guild_permissions.moderate_members)
        async def verify(i,owner=False):
            if not allowed(i,owner):
                await respond(i,'Oprávnění není dostupné.');return False
            await i.response.defer(ephemeral=True,thinking=True)
            try:
                m=await i.guild.fetch_member(i.user.id)
                if m.bot or m.pending or m.is_timed_out():raise ValueError()
                if m.id!=i.guild.owner_id:
                    if owner:raise ValueError()
                    roles={r.id:r for r in await i.guild.fetch_roles()}
                    raw=getattr(m,'_roles',None)
                    if raw is None or not set(raw)<=roles.keys() or i.guild.id not in roles or not (self.staff&set(raw)):raise ValueError()
                    bits=roles[i.guild.id].permissions.value
                    for rid in raw:bits|=roles[rid].permissions.value
                    p=discord.Permissions(bits)
                    if not (p.moderate_members or p.administrator):raise ValueError()
                return True
            except (discord.HTTPException,ValueError):
                await respond(i,'Aktuální oprávnění nelze ověřit.');return False
        @group.command(name='pravidla',description='Přehled pravidel a jejich skutečné aktivace')
        async def rules(i:discord.Interaction):
            if not await verify(i):return
            e=embed('Polygon | Guard','Pravidla generují signály. Vlastník může u zpráv výslovně povolit automatické evidované varování.',0xE18484,'OPERATIONS / GUARD')
            for k,r in self.store.rules().items():
                available=self.audit.active() and (k!='raid' or self.member_events)
                e.add_field(name=RULES[k][0],value=f"{'Povoleno' if r['enabled'] else 'Vypnuto'} · {'příjem událostí dostupný' if available else 'příjem neaktivní'}\nLimit {r['threshold']} / {r['window']} s · {r.get('reaction','signal')}",inline=False)
            e.add_field(name='Výjimky',value=str(len(self.store.exemptions())))
            await i.followup.send(embed=e,ephemeral=True,allowed_mentions=none)
        @group.command(name='nastavit',description='Vlastník: nastavit pravidlo v režimu detekce')
        @app_commands.choices(pravidlo=[app_commands.Choice(name=v[0],value=k) for k,v in RULES.items()])
        async def configure(i:discord.Interaction,pravidlo:app_commands.Choice[str],povolit:bool,limit:app_commands.Range[int,3,50],sekundy:app_commands.Range[int,1,300],potvrdit:bool=False):
            if not await verify(i,True):return
            if not potvrdit:return await respond(i,'Změna se uloží až s potvrdit:true. Reakce se nastavuje samostatně přes /guard reakce.')
            try:self.store.configure(pravidlo.value,povolit,limit,sekundy,i.user.id)
            except ValueError as exc:return await respond(i,str(exc))
            await respond(i,'Pravidlo uloženo. Pokud audit není aktivní, detekce neběží.')
        @group.command(name='reakce',description='Vlastník: nastavit signál nebo automatické evidované varování')
        @app_commands.choices(pravidlo=[app_commands.Choice(name=RULES[k][0],value=k) for k in ('flood','mentions')],rezim=[app_commands.Choice(name='Pouze signál',value='signal'),app_commands.Choice(name='Evidované varování',value='warning')])
        async def reaction(i:discord.Interaction,pravidlo:app_commands.Choice[str],rezim:app_commands.Choice[str],potvrdit:bool=False):
            if not await verify(i,True):return
            if not potvrdit:return await respond(i,'Varování bude evidováno a člen se může odvolat. Nejvýše jedno automatické varování za 24 hodin. Žádné automatické timeouty. Potvrď potvrdit:true až po živém ověření.')
            try:self.store.reaction(pravidlo.value,rezim.value,i.user.id)
            except ValueError as exc:return await respond(i,str(exc))
            await respond(i,'Reakce uložena. Změna se týká pouze nových incidentů.')
        @group.command(name='vyjimka',description='Vlastník: přidat nebo odebrat výjimku pro roli či kanál')
        async def exemption(i:discord.Interaction,povolit:bool,role:discord.Role|None=None,kanal:discord.TextChannel|None=None,potvrdit:bool=False):
            if not await verify(i,True):return
            if (role is None)==(kanal is None):return await respond(i,'Vyber právě jednu roli nebo jeden kanál.')
            if not potvrdit:return await respond(i,'Změnu potvrď parametrem potvrdit:true.')
            if role is not None and (role.guild.id!=self.guild.id or role.is_default()):return await respond(i,'Výjimka pro @everyone není povolena.')
            if kanal is not None and not self.audit.visible_public(kanal):return await respond(i,'Výjimka je možná pouze pro sledovaný veřejný kanál.')
            try:self.store.exempt('role' if role else 'channel',(role or kanal).id,povolit,i.user.id)
            except ValueError as exc:return await respond(i,str(exc))
            await respond(i,'Výjimka uložena.')
        @group.command(name='vyjimky',description='Přehled nastavených výjimek')
        async def exceptions(i:discord.Interaction):
            if not await verify(i):return
            rows=sorted(self.store.exemptions())
            e=embed('Polygon | Výjimky','Výjimky se vztahují pouze na Guard, nikoliv na oprávnění či ruční moderaci.',0xE6C57C,'OPERATIONS / GUARD')
            for kind in ('role','channel'):
                ids=[v for k,v in rows if k==kind]
                for pos in range(0,len(ids),30):e.add_field(name=kind,value='\n'.join(ids[pos:pos+30]),inline=False)
            if not rows:e.add_field(name='Výjimky',value='Žádné.')
            await i.followup.send(embed=e,ephemeral=True,allowed_mentions=none)
        @group.command(name='fronta',description='Neveřejný přehled nevyřízených incidentů')
        async def queue(i:discord.Interaction,strana:app_commands.Range[int,1,100]=1):
            if not await verify(i):return
            e=embed('Polygon | Incident Centre','Signál vyžaduje kontrolu kontextu. Není důkazem porušení pravidel.',0xE18484,'OPERATIONS / GUARD')
            for r in self.store.list(strana):
                e.add_field(name=f"#{r['id']} · {RULES[r['rule']][0]}",value=f"{r['observed']} / {r['threshold']} · <t:{r['created']}:R>",inline=False)
            if not e.fields:e.add_field(name='Fronta',value='Žádné položky na této straně.')
            await i.followup.send(embed=e,ephemeral=True,allowed_mentions=none)
        @group.command(name='detail',description='Neveřejný detail signálu bez kopie obsahu zprávy')
        async def detail(i:discord.Interaction,cislo:int):
            if not await verify(i):return
            try:r=self.store.get(cislo)
            except ValueError as exc:return await respond(i,str(exc))
            e=embed(f"Polygon | Incident #{cislo}",RULES[r['rule']][0],0xE18484,'OPERATIONS / GUARD')
            e.add_field(name='Měření',value=f"{r['observed']} / {r['threshold']} · {r['window']} s")
            e.add_field(name='Stav',value=r['state'])
            if r['subject']:e.add_field(name='Člen ID',value=r['subject'])
            if r['channel']:e.add_field(name='Kanál ID',value=r['channel'])
            if r['message']:e.add_field(name='Zpráva ID',value=r['message'])
            if r['case_id']:e.add_field(name='Moderátorský případ',value=f"#{r['case_id']}")
            e.add_field(name='Další postup',value='Ověř kontext v Discordu. Případný zásah proveď přes /moderace zasah a potom jej propoj přes /guard uzavrit.')
            await i.followup.send(embed=e,ephemeral=True,allowed_mentions=none)
        @group.command(name='uzavrit',description='Posoudit signál nebo propojit provedený moderátorský případ')
        @app_commands.choices(vysledek=[app_commands.Choice(name=n,value=k) for k,n in [('dismissed','Nepotvrzeno'),('confirmed','Potvrzeno bez sankce'),('linked','Propojit provedený zásah')]])
        async def resolve(i:discord.Interaction,cislo:int,vysledek:app_commands.Choice[str],pripad:int|None=None,potvrdit:bool=False):
            if not await verify(i):return
            if not potvrdit:return await respond(i,'Nejprve ověř kontext. Potvrď rozhodnutí parametrem potvrdit:true.')
            try:self.store.resolve(cislo,i.user.id,vysledek.value,pripad)
            except ValueError as exc:return await respond(i,str(exc))
            await respond(i,'Incident uzavřen. Tento příkaz neprovádí sankci.')
        self.bot.tree.add_command(group,guild=self.guild)
        return group
