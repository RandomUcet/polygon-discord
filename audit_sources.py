"""Privacy-minimal optional audit adapters. No invite codes, URLs, text or raw errors."""
import logging,sqlite3
import discord
LOG=logging.getLogger('polygon.audit.sources')

def emit(audit,stream,event,**kwargs):
    if audit is None:return
    try:audit.record(stream,event,**kwargs)
    except sqlite3.Error:
        # Supplemental audit failure must not undo the committed domain operation.
        LOG.warning('Supplemental audit record unavailable: %s',stream)

class Sources:
    def __init__(self,audit,service,guild):
        self.audit,self.service,self.guild=audit,service,guild
        self.last={}
    def active(self):return self.service.active() and self.service.bot.installed
    def invite(self,invite,event):
        if not self.active() or event not in ('invite_created','invite_deleted'):return
        g=getattr(invite,'guild',None);c=getattr(invite,'channel',None)
        if g is None or g.id!=self.guild.id or c is None:return
        # Invite payload can be a partial channel. Resolve only configured public text channels.
        ch=self.service.bot.get_channel(c.id)
        if self.service.visible_public(ch):emit(self.audit,'invites',event,object_id=c.id)
    def role(self,before,after):
        if not self.active() or after.guild.id!=self.guild.id:return
        if before.permissions.value!=after.permissions.value:
            emit(self.audit,'permissions','role_permissions_changed',object_id=after.id)
    def channel(self,before,after):
        if not self.active() or after.guild.id!=self.guild.id:return
        # No private ticket or internal project metadata. Log drift for public mapped channels
        # even if they have just become private; store only their already configured ID.
        if after.id not in self.service.public:return
        from audit_stream_ui import pairs
        if pairs(before.overwrites)!=pairs(after.overwrites):
            emit(self.audit,'permissions','channel_permissions_changed',object_id=after.id)
    def reset(self):self.last.clear()
    def transition(self,stream,key,state,initial=False):
        if not self.active():
            self.last.clear();return
        previous=self.last.get((stream,key))
        self.last[(stream,key)]=state
        if previous==state or (previous is None and not initial):return
        emit(self.audit,stream,'state_'+state,object_id=key)
    def poll(self,gateway,health,workers,notices):
        if not self.active():self.reset();return
        for key,r in gateway.report().items():
            if r.state in ('disabled','pending'):continue
            self.transition('infrastructure',key,r.state,initial=True)
        for key,r in health.report({k:w.is_running() for k,w in workers.items()}).items():
            if key=='audit':continue # avoid recursive audit-health feedback
            state=r['state']
            if state in ('disabled','pending','running'):continue
            self.transition('health',key,state,initial=state in ('failed','stale','stopped','interrupted'))
        # Only aggregate delivery problem state, no recipient or event IDs.
        counts=notices.counts()
        self.transition('automation','event_dm','attention' if counts.get('uncertain',0) or counts.get('unavailable',0) else 'clear',initial=bool(counts.get('uncertain',0) or counts.get('unavailable',0)))
