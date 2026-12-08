"""Explicit owner-controlled, per-channel raid containment. Never changes ACLs."""
import asyncio,time,logging
import discord
from discord import app_commands
from core import snowflake
LOG=logging.getLogger('polygon.guard.containment')
ACTIVE=('applying','active','restoring','uncertain_apply','uncertain_restore')
CONTAINMENT_STATES={
    'applying':'Probíhá omezení',
    'active':'Aktivní omezení',
    'restoring':'Probíhá obnova',
    'restored':'Obnoveno',
    'uncertain_apply':'Neověřené omezení — nutná kontrola',
    'uncertain_restore':'Neověřená obnova — nutná kontrola',
    'not_applied':'Neprovedeno',
    'external_change':'Ukončeno (externí změna)',
}
class Containment:
    def __init__(self,guard):
        self.guard=guard;self.db=guard.db
        self.db.execute("""CREATE TABLE IF NOT EXISTS guard_containment(
          id INTEGER PRIMARY KEY AUTOINCREMENT, incident INTEGER NOT NULL REFERENCES guard_incidents(id),
          channel TEXT NOT NULL, owner TEXT NOT NULL, before_delay INTEGER NOT NULL,
          after_delay INTEGER NOT NULL, state TEXT NOT NULL, created INTEGER NOT NULL,
          changed INTEGER NOT NULL)""")
        self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS guard_containment_active ON guard_containment(channel) WHERE state IN ('applying','active','restoring','uncertain_apply','uncertain_restore')")
        if 'external_delay' not in {r['name'] for r in self.db.execute('PRAGMA table_info(guard_containment)')}:
            self.db.execute('ALTER TABLE guard_containment ADD COLUMN external_delay INTEGER')
        with self.db:
            self.db.execute("UPDATE guard_containment SET state='uncertain_'||CASE state WHEN 'applying' THEN 'apply' ELSE 'restore' END WHERE state IN ('applying','restoring')")
    def get(self,cid):
        row=self.db.execute('SELECT * FROM guard_containment WHERE id=?',(cid,)).fetchone()
        if not row:raise ValueError('Opatření není dostupné.')
        return dict(row)
    def pending(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM guard_containment WHERE state IN ('applying','active','restoring','uncertain_apply','uncertain_restore') ORDER BY id LIMIT 20")]
    def begin(self,incident,channel,owner,before,after):
        r=self.guard.get(incident);now=int(self.guard.clock())
        if not self.guard.audit.ready() or r['rule']!='raid' or r['state']!='confirmed' or not 0<=now-r['created']<=3600:
            raise ValueError('Vyžaduje potvrzený raid incident z poslední hodiny a aktivní audit.')
        if type(before) is not int or type(after) is not int or not 0<=before<after<=120:
            raise ValueError('Zpomalení musí být vyšší než aktuální hodnota, nejvýše 120 sekund.')
        channel,owner=str(snowflake(channel)),str(snowflake(owner))
        with self.db:
            if len(self.pending())>=5 or any(r['channel']==channel for r in self.pending()):
                raise ValueError('Nejprve vyřeš existující opatření; nejvýše pět kanálů.')
            cid=self.db.execute("INSERT INTO guard_containment(incident,channel,owner,before_delay,after_delay,state,created,changed) VALUES(?,?,?,?,?,'applying',?,?)",(incident,channel,owner,before,after,now,now)).lastrowid
            self.guard.audit._record('incidents','containment_requested',channel,cid,owner)
        return cid
    def transition(self,cid,expected,new,actor):
        allowed={('applying','active'),('applying','uncertain_apply'),('active','restoring'),('restoring','restored'),('restoring','uncertain_restore'),('uncertain_apply','active'),('uncertain_apply','not_applied'),('uncertain_restore','active'),('uncertain_restore','restored')}
        if (expected,new) not in allowed:raise ValueError('Neplatná změna opatření.')
        with self.db:
            r=self.get(cid)
            if r['state']!=expected:raise ValueError('Opatření se změnilo.')
            self.db.execute('UPDATE guard_containment SET state=?,changed=? WHERE id=?',(new,int(self.guard.clock()),cid))
            if self.guard.audit.ready():self.guard.audit._record('incidents','containment_'+new,r['channel'],cid,actor)
    def accept_external(self,cid,observed,actor):
        """Close a drifted measure without ever editing the Discord channel."""
        actor=snowflake(actor)
        if type(observed) is not int or not 0<=observed<=21600:
            raise ValueError('Neplatná ověřená hodnota.')
        with self.db:
            r=self.get(cid)
            if r['state'] not in ('active','uncertain_apply','uncertain_restore') or observed==r['after_delay']:
                raise ValueError('Opatření nelze takto uzavřít; použij běžné ověření nebo obnovu.')
            if r['state']!='active' and observed==r['before_delay']:
                raise ValueError('Původní hodnota odpovídá běžnému ověření.')
            self.db.execute("UPDATE guard_containment SET state='external_change',external_delay=?,changed=? WHERE id=? AND state=?",
                (observed,int(self.guard.clock()),cid,r['state']))
            if self.guard.audit.ready():self.guard.audit._record('incidents','containment_external_change',r['channel'],cid,actor)
        return 'external_change'
    def reconcile(self,cid,observed,actor):
        r=self.get(cid);state=r['state']
        if state not in ('uncertain_apply','uncertain_restore'):raise ValueError('Opatření nečeká na ověření.')
        if observed==r['after_delay']:new='active'
        elif observed==r['before_delay']:new='not_applied' if state=='uncertain_apply' else 'restored'
        else:raise ValueError('Kanál má jinou hodnotu. Ruční kontrola je nutná; bot nic nepřepíše.')
        self.transition(cid,state,new,actor);return new

class ContainmentService:
    def __init__(self,bot,guild,audit,store):
        self.bot,self.guild,self.audit,self.store=bot,guild,audit,store
        self.lock=asyncio.Lock()
    async def channel(self,g,cid):
        if not self.bot.installed or not self.bot.is_ready() or g.id!=self.guild.id or g.unavailable:
            raise ValueError('Server není dostupný.')
        c=await asyncio.wait_for(self.bot.fetch_channel(cid),timeout=10)
        if not isinstance(c,discord.TextChannel) or c.id!=cid or not self.audit.visible_public(c) or c.guild.id!=g.id:
            raise ValueError('Pouze spravovaný veřejný textový kanál.')
        return c
    async def owner(self,g,uid):
        fresh=await asyncio.wait_for(self.bot.fetch_guild(g.id),timeout=10)
        m=await asyncio.wait_for(g.fetch_member(uid),timeout=10)
        if fresh.id!=g.id or uid!=g.owner_id or uid!=fresh.owner_id or m.id!=uid or m.bot or m.pending or m.is_timed_out():
            raise ValueError('Oprávnění vlastníka nelze ověřit.')
    async def accept_external(self,g,cid,uid):
        r=self.store.get(cid)
        await self.owner(g,uid)
        c=await self.channel(g,int(r['channel']))
        return self.store.accept_external(cid,c.slowmode_delay,uid)
    async def mutate(self,g,cid,uid,restore=False):
        r=self.store.get(cid)
        old,new,expected,working,done,uncertain=(r['after_delay'],r['before_delay'],'active','restoring','restored','uncertain_restore') if restore else (r['before_delay'],r['after_delay'],'applying','applying','active','uncertain_apply')
        if r['state']!=expected:raise ValueError('Opatření není v očekávaném stavu.')
        try:
            c=await self.channel(g,int(r['channel']))
            await self.owner(g,uid)
            if c.slowmode_delay!=old:raise ValueError('Hodnota se změnila. Bot ji nepřepíše.')
            if not restore and (not self.audit.active() or self.store.guard.excluded([],c.id)):raise ValueError('Audit nebo pravidlo se změnilo.')
            if restore:self.store.transition(cid,expected,working,uid)
            await asyncio.wait_for(c.edit(slowmode_delay=new,reason=f'POLYGON Guard containment #{cid}'),timeout=15)
            checked=await self.channel(g,c.id)
            if checked.slowmode_delay!=new:raise ValueError('Změna nebyla ověřena.')
            self.store.transition(cid,working,done,uid);return done
        except asyncio.CancelledError:
            if self.store.get(cid)['state']==working:self.store.transition(cid,working,uncertain,uid)
            raise
        except Exception as exc:
            if self.store.get(cid)['state']==working:self.store.transition(cid,working,uncertain,uid)
            LOG.warning('Containment %s not verified: %s',cid,type(exc).__name__)
            return self.store.get(cid)['state']
    def register(self,embed,respond,check_guild):
        group=self.bot.tree.get_command('guard',guild=self.guild)
        async def auth(i):
            if not check_guild(i) or not self.bot.installed or i.user.id!=i.guild.owner_id:
                await respond(i,'Pouze vlastník serveru.');return False
            await i.response.defer(ephemeral=True,thinking=True)
            try:await self.owner(i.guild,i.user.id);return True
            except (ValueError,discord.HTTPException,asyncio.TimeoutError):
                await respond(i,'Oprávnění nelze ověřit.');return False
        @group.command(name='zpomalit',description='Vlastník: omezit tempo veřejného kanálu při potvrzeném raidu')
        async def start(i:discord.Interaction,incident:int,kanal:discord.TextChannel,sekundy:app_commands.Range[int,5,120],potvrdit:bool=False):
            if not await auth(i):return
            async with self.lock:
                try:
                    c=await self.channel(i.guild,kanal.id)
                    if not potvrdit:return await respond(i,f'Nyní {c.slowmode_delay} s, požadováno {sekundy} s. Změna platí do ruční obnovy. Ověř incident a potvrď potvrdit:true.')
                    if not self.audit.active():raise ValueError('Audit není aktivní.')
                    if self.store.guard.excluded([],c.id):raise ValueError('Kanál je ve výjimkách Guard.')
                    await self.owner(i.guild,i.user.id)
                    cid=self.store.begin(incident,c.id,i.user.id,c.slowmode_delay,sekundy)
                    result=await self.mutate(i.guild,cid,i.user.id)
                except (ValueError,discord.HTTPException,asyncio.TimeoutError) as exc:return await respond(i,str(exc) if isinstance(exc,ValueError) else 'Změnu nelze ověřit.')
            await respond(i,f"Opatření #{cid}: {CONTAINMENT_STATES.get(result,result)}. Použij /guard omezeni a po odeznění incidentu /guard obnovit.")
        @group.command(name='obnovit',description='Vlastník: obnovit původní tempo bez přepsání cizí změny')
        async def restore(i:discord.Interaction,cislo:int,potvrdit:bool=False):
            if not await auth(i):return
            if not potvrdit:return await respond(i,'Obnoví pouze původní hodnotu ověřeného opatření. Potvrď potvrdit:true.')
            async with self.lock:
                try:result=await self.mutate(i.guild,cislo,i.user.id,True)
                except ValueError as exc:return await respond(i,str(exc))
            await respond(i,f"Opatření #{cislo}: {CONTAINMENT_STATES.get(result,result)}. Neověřený stav vyžaduje /guard omezeni-overit.")
        @group.command(name='omezeni-overit',description='Vlastník: ověřit nejasnou změnu tempa bez změny Discordu')
        async def reconcile(i:discord.Interaction,cislo:int,potvrdit:bool=False,ponechat:bool=False):
            if not await auth(i):return
            async with self.lock:
                try:
                    r=self.store.get(cislo);c=await self.channel(i.guild,int(r['channel']))
                    if not potvrdit:return await respond(i,f"Evidováno {r['before_delay']} → {r['after_delay']} s, skutečnost {c.slowmode_delay} s. Potvrď potvrdit:true po kontrole. Pokud chceš výslovně ponechat odlišné ruční nastavení a ukončit správu opatření, zvol ponechat:true.")
                    if ponechat:result=await self.accept_external(i.guild,cislo,i.user.id)
                    else:
                        await self.owner(i.guild,i.user.id)
                        c=await self.channel(i.guild,int(r['channel']))
                        result=self.store.reconcile(cislo,c.slowmode_delay,i.user.id)
                except (ValueError,discord.HTTPException,asyncio.TimeoutError):return await respond(i,'Stav nelze ověřit. Discord nebyl změněn.')
            if result=='external_change':return await respond(i,f'Opatření #{cislo}: správa ukončena, současné nastavení ponecháno. Discord nebyl změněn.')
            await respond(i,f"Opatření #{cislo}: {CONTAINMENT_STATES.get(result,result)}. Discord nebyl změněn.")
        @group.command(name='omezeni',description='Vlastník: přehled aktivních nebo neověřených omezení')
        async def listing(i:discord.Interaction):
            if not await auth(i):return
            e=embed('Guard | Omezující opatření','Ruční obnovení po odeznění incidentu. Žádné automatické zásahy do oprávnění.',0xE18484,'OPERATIONS / GUARD')
            for r in self.store.pending():e.add_field(name=f"#{r['id']} · {CONTAINMENT_STATES.get(r['state'],r['state'])}",value=f"<#{r['channel']}> · {r['before_delay']} → {r['after_delay']} s · incident #{r['incident']}",inline=False)
            if not e.fields:e.add_field(name='Opatření',value='Žádná aktivní.')
            await i.followup.send(embed=e,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
        return group
