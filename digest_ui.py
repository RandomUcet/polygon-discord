"""Private opt-in digests to the current guild owner only."""
import asyncio,logging
import discord
from discord import app_commands
from intelligence_ui import AGG,OPS,LIMITS
LOG=logging.getLogger('polygon.digests')
NAMES={'weekly':'Týdenní provozní souhrn','monthly':'Měsíční komunitní souhrn'}
STATES={'sending':'Odesílá se','sent':'Odesláno','uncertain':'Neověřeno','unavailable':'DM nedostupná'}
class DigestService:
    def __init__(self,bot,guild,store,intelligence,embed,respond,check_guild):
        self.bot,self.guild,self.store,self.intelligence=bot,guild,store,intelligence
        self.embed,self.respond,self.check_guild=embed,respond,check_guild
        self.lock=asyncio.Lock()
    def available(self,g):
        return self.bot.installed and self.bot.is_ready() and g.id==self.guild.id and not g.unavailable
    def snapshot(self,kind,start,end):
        metrics=self.intelligence.aggregate(start,end)
        result={'metrics':{k:int(metrics[k]) for k in AGG}}
        if kind=='weekly':
            ops=self.intelligence.operations()
            result['operations']={k:int(ops[k]) for k in OPS}
        return result
    def render(self,kind,start,end,payload):
        e=self.embed('Polygon | '+NAMES[kind],f'<t:{start}:D> až <t:{end-1}:D> · kalendář UTC\n'+LIMITS,0xE15C19,'INTELLIGENCE / DIGEST')
        for k,label in AGG.items():e.add_field(name=label,value=str(payload['metrics'][k]),inline=True)
        for k,n in payload.get('operations',{}).items():e.add_field(name='Nyní · '+OPS[k],value=str(n),inline=True)
        e.add_field(name='Nastavení',value='Automatické souhrny můžeš vypnout přes /prehledy digest. Provozní fronty jsou aktuální při výpočtu, nikoli historické.')
        return e
    async def collect(self,g):
        if not self.available(g) or self.lock.locked():return
        async with self.lock:
            owner=g.owner_id
            for kind,start,end in list(self.store.due(owner)):
                if not self.available(g) or g.owner_id!=owner:break
                try:
                    fresh=await asyncio.wait_for(self.bot.fetch_guild(g.id),timeout=15)
                    if fresh.owner_id!=owner:break
                    member=await asyncio.wait_for(g.fetch_member(owner),timeout=15)
                    if member.id!=owner or member.bot or member.pending or member.is_timed_out():continue
                except (discord.HTTPException,asyncio.TimeoutError,OSError):continue
                if not self.available(g) or g.owner_id!=owner:break
                payload=self.snapshot(kind,start,end)
                e=self.render(kind,start,end,payload)
                if not self.store.claim(kind,start,end,owner,payload):continue
                try:await asyncio.wait_for(member.send(embed=e,allowed_mentions=discord.AllowedMentions.none()),timeout=20)
                except asyncio.CancelledError:self.store.finish(kind,end,'uncertain');raise
                except discord.Forbidden:self.store.finish(kind,end,'unavailable')
                except (discord.HTTPException,asyncio.TimeoutError,OSError):self.store.finish(kind,end,'uncertain')
                else:self.store.finish(kind,end,'sent')
    def register(self):
        group=self.bot.tree.get_command('prehledy',guild=self.guild)
        @group.command(name='digest',description='Vlastník: dobrovolné týdenní a měsíční souhrny do DM')
        @app_commands.choices(typ=[app_commands.Choice(name=v,value=k) for k,v in NAMES.items()])
        async def config(i:discord.Interaction,typ:app_commands.Choice[str]|None=None,zapnout:bool|None=None,potvrdit:bool=False):
            if not self.check_guild(i) or not self.bot.installed or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():
                return await self.respond(i,'Pouze vlastník serveru.')
            await i.response.defer(ephemeral=True,thinking=True)
            try:
                fresh=await self.bot.fetch_guild(i.guild.id)
                member=await i.guild.fetch_member(i.user.id)
                if fresh.owner_id!=i.user.id or i.guild.owner_id!=i.user.id or member.id!=i.user.id or member.bot or member.pending or member.is_timed_out():raise ValueError()
            except (discord.HTTPException,ValueError):return await self.respond(i,'Aktuální oprávnění nelze ověřit.')
            async with self.lock:
                if i.guild.owner_id!=i.user.id:return await self.respond(i,'Oprávnění již není dostupné.')
                if zapnout is not None:
                    if typ is None or not potvrdit:return await self.respond(i,'Vyber typ a potvrď potvrdit:true. Souhrny obsahují neveřejné agregované provozní údaje a chodí do tvých DM. Bez zpětného rozesílání.')
                    self.store.configure(typ.value,i.user.id,zapnout)
                e=self.embed('Polygon | Automatické souhrny','Týden: pondělí UTC. Měsíc: první den UTC. První souhrn až po příštím začátku období; doručovací okno 48 hodin. Neověřený pokus se neopakuje.',0xE15C19,'INTELLIGENCE / DIGEST')
                for k,p in self.store.policies().items():
                    e.add_field(name=NAMES[k],value='Zapnuto' if p['enabled'] and p['owner']==str(i.user.id) else 'Vypnuto',inline=False)
                for r in self.store.history(i.user.id):
                    e.add_field(name=NAMES[r['kind']]+f" · <t:{r['end']}:D>",value=STATES[r['state']],inline=False)
            await i.followup.send(embed=e,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
        return group
