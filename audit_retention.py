"""Opt-in retention of audit copies only. Never scans or bulk-deletes Discord history."""
import asyncio,logging
import discord
from discord import app_commands

LOG=logging.getLogger('polygon.retention')
SENSITIVE=('warnings','reports','modlogs','tickets','incidents','permissions')
DAY=86400
class Retention:
    def __init__(self,audit):
        self.audit=audit;self.db=audit.db
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS audit_retention_policy(
          id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL,
          routine INTEGER NOT NULL, security INTEGER NOT NULL, changed INTEGER NOT NULL
        );
        INSERT OR IGNORE INTO audit_retention_policy VALUES(1,0,30,90,0);
        """)
        self.db.commit()
    def policy(self):
        return dict(self.db.execute('SELECT * FROM audit_retention_policy WHERE id=1').fetchone())
    def configure(self,enabled,routine,security):
        if not 7<=routine<=365 or not routine<=security<=365:raise ValueError('Limity 7–365 dnů; bezpečnostní nesmí být kratší.')
        with self.db:self.db.execute('UPDATE audit_retention_policy SET enabled=?,routine=?,security=?,changed=? WHERE id=1',(int(enabled),routine,security,self.audit.now()))
    def _where(self,routine,security):
        if not 7<=routine<=365 or not routine<=security<=365:raise ValueError('Neplatné období.')
        now=self.audit.now()
        placeholders=','.join('?' for _ in SENSITIVE)
        where=f"finished IS NOT NULL AND finished<=CASE WHEN stream IN ({placeholders}) THEN ? ELSE ? END"
        return where,(*SENSITIVE,now-security*DAY,now-routine*DAY)
    def preview(self,routine,security):
        where,args=self._where(routine,security)
        result={'remote':0,'local':0,'untracked':0,'uncertain':0,'held':0,'deferred':0}
        for r in self.db.execute('SELECT state,retention_hold,retention_retry,delivery_channel,delivery_hook,delivery_message FROM audit_outbox WHERE '+where,args):
            if r['state'] not in ('sent','expired','uncertain'):continue
            if r['retention_hold']:result['held']+=1
            elif r['state']=='uncertain':result['uncertain']+=1
            elif r['state']=='expired':result['local']+=1
            elif not all(r[k] for k in ('delivery_channel','delivery_hook','delivery_message')):result['untracked']+=1
            else:
                result['remote']+=1
                if r['retention_retry']>self.audit.now():result['deferred']+=1
        return result
    def hold(self,cid,enabled):
        with self.db:
            if self.db.execute('UPDATE audit_outbox SET retention_hold=? WHERE id=?',(int(enabled),cid)).rowcount!=1:raise ValueError('Auditní záznam není dostupný.')
    def eligible(self,limit=10):
        p=self.policy()
        if not p['enabled']:return []
        where,args=self._where(p['routine'],p['security'])
        return [dict(r) for r in self.db.execute("SELECT * FROM audit_outbox WHERE "+where+
            " AND retention_hold=0 AND retention_retry<=? AND (state='expired' OR (state='sent' AND delivery_channel IS NOT NULL AND delivery_hook IS NOT NULL AND delivery_message IS NOT NULL)) ORDER BY finished,id LIMIT ?",(*args,self.audit.now(),limit))]
    def defer(self,r):
        with self.db:self.db.execute('UPDATE audit_outbox SET retention_retry=? WHERE id=?',(self.audit.now()+3600,r['id']))
    def remove(self,r):
        # Recheck persisted policy and eligibility; even an incorrect caller cannot
        # remove pending, uncertain, held, untracked or not-yet-expired records.
        p=self.policy()
        if not p['enabled'] or r['state'] not in ('expired','sent'):return False
        if r['state']=='sent' and not all(r[k] for k in ('delivery_channel','delivery_hook','delivery_message')):return False
        where,args=self._where(p['routine'],p['security'])
        with self.db:
            return self.db.execute("DELETE FROM audit_outbox WHERE id=? AND state=? AND retention_hold=0 AND delivery_channel IS ? AND delivery_hook IS ? AND delivery_message IS ? AND "+where,
                (r['id'],r['state'],r['delivery_channel'],r['delivery_hook'],r['delivery_message'],*args)).rowcount==1

class RetentionService:
    def __init__(self,bot,guild,audit,store):
        self.bot,self.guild,self.audit,self.store=bot,guild,audit,store
    def available(self,g):
        return self.bot.installed and self.bot.is_ready() and g.id==self.guild.id and not g.unavailable and self.audit.active()
    async def erase(self,g,r):
        ch,w=await self.audit.objects(g,r['stream'])
        if (str(ch.id),str(w.id))!=(r['delivery_channel'],r['delivery_hook']):return False
        mid=int(r['delivery_message'])
        try:m=await asyncio.wait_for(w.fetch_message(mid),timeout=15)
        except discord.NotFound as exc:
            return exc.code==10008 # exact unknown message, not missing webhook/channel
        if m.id!=mid or m.webhook_id!=w.id or m.channel.id!=ch.id or m.pinned:return False
        if not self.available(g):return False
        try:await asyncio.wait_for(w.delete_message(mid),timeout=15)
        except discord.NotFound as exc:return exc.code==10008
        return True
    async def sweep(self,g):
        if not self.available(g) or not self.store.policy()['enabled'] or self.audit.lock.locked():return
        async with self.audit.lock:
            for r in self.store.eligible():
                if not self.available(g) or not self.store.policy()['enabled']:break
                if r['state']=='expired':
                    self.store.remove(r);continue
                try:ok=await self.erase(g,r)
                except (discord.HTTPException,ValueError,TypeError,AttributeError,OSError,asyncio.TimeoutError):
                    ok=False
                if ok:self.store.remove(r)
                else:self.store.defer(r)
    def register(self,embed,respond,check_guild):
        group=self.bot.tree.get_command('system',guild=self.guild)
        async def verify(i):
            if not check_guild(i) or i.user.id!=i.guild.owner_id or i.user.bot or i.user.pending or i.user.is_timed_out():
                await respond(i,'Pouze vlastník serveru.');return False
            await i.response.defer(ephemeral=True,thinking=True)
            try:m=await i.guild.fetch_member(i.user.id)
            except discord.HTTPException:
                await respond(i,'Oprávnění nelze ověřit.');return False
            if m.id!=i.guild.owner_id or m.bot or m.pending or m.is_timed_out():
                await respond(i,'Oprávnění již není dostupné.');return False
            return True
        @group.command(name='retence',description='Vlastník: náhled a výslovné nastavení čištění auditních kopií')
        async def configure(i:discord.Interaction,bezne:app_commands.Range[int,7,365]|None=None,bezpecnost:app_commands.Range[int,7,365]|None=None,zapnout:bool|None=None,potvrdit:bool=False):
            if not await verify(i):return
            async with self.audit.lock:
                p=self.store.policy()
                routine=p['routine'] if bezne is None else bezne
                security=p['security'] if bezpecnost is None else bezpecnost
                enabled=bool(p['enabled']) if zapnout is None else zapnout
                try:
                    rows=self.store.preview(routine,security)
                    if potvrdit and any(x is not None for x in (bezne,bezpecnost,zapnout)):
                        self.store.configure(enabled,routine,security)
                        p=self.store.policy()
                except ValueError as exc:return await respond(i,str(exc))
            e=embed('Polygon | Retence auditu','Náhled podle navržených lhůt. Bez potvrzení se nastavení nemění. Maže pouze evidované auditní kopie a nedoručené expirované záznamy; původní případy, zálohy a jiné zprávy zůstávají.',0xE6C57C,'OPERATIONS / RETENTION')
            e.add_field(name='Aktuální politika',value=f"{'Zapnuto' if p['enabled'] else 'Vypnuto'} · {p['routine']} / {p['security']} dní",inline=False)
            e.add_field(name='Navržené lhůty',value=f'{routine} / {security} dní',inline=False)
            for k,label in [('remote','Doručené s evidovaným ID'),('local','Expirované bez doručení'),('untracked','Starší kopie bez ID – ručně'),('uncertain','Neověřené doručení – ručně'),('held','Výslovně chráněné'),('deferred','Odložené ke kontrole')]:
                e.add_field(name=label,value=str(rows[k]))
            await i.followup.send(embed=e,ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
        @group.command(name='retence-ochrana',description='Vlastník: chránit konkrétní auditní záznam před čištěním')
        async def hold(i:discord.Interaction,cislo:int,chranit:bool,potvrdit:bool=False):
            if not await verify(i):return
            if not potvrdit:return await respond(i,'Změnu potvrď parametrem potvrdit:true.')
            async with self.audit.lock:
                try:self.store.hold(cislo,chranit)
                except ValueError as exc:return await respond(i,str(exc))
            await respond(i,'Ochrana záznamu nastavena. Již odstraněné zprávy nelze obnovit.')
        return group
