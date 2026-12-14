"""Read-only live Discord preflight from a verified offline snapshot.

No bot runtime import, gateway connection, command tree, setup or mutation.
The only live calls are authenticated REST reads through discord.py.
"""
import argparse,asyncio,getpass,json,logging,os,sqlite3
from pathlib import Path
from datetime import datetime,timezone
import discord
from core import load_install,snowflake,CHANNEL_KEYS,PUBLISH,parse_ticket
from recovery import verify,write_json,validate_installer,validate_state,check_db,DATABASES,digest
from permission_audit_ui import audit
from discord_channel_compat import install_channel_compat

class ReadOnlyDesk:
    def __init__(self,path,immutable=True):
        self.rows={}
        self.ids=set();self.placements={};self.routes={};self.pending_routes=set()
        self.metadata={};self.intakes=[]
        if not path.exists():return
        db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro'+('&immutable=1' if immutable else ''),uri=True)
        try:
            self.ids={r[0] for r in db.execute('SELECT id FROM cases')}
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_cases'").fetchone():
                cols={r[1] for r in db.execute('PRAGMA table_info(desk_cases)')}
                fields=('id','owner','kind','phase','staff_scope','delete_actor','channel_deleted','created','updated','closed','pending_actor','pending_reason')
                defaults={'staff_scope':'1','delete_actor':'NULL','channel_deleted':'NULL'}
                # Only absent legacy columns default; a stored invalid value never does.
                query=','.join(k if k in cols or k not in defaults else defaults[k]+' AS '+k for k in fields)
                for row in db.execute('SELECT '+query+' FROM desk_cases'):
                    meta=dict(zip(fields,row));key=meta['id']
                    self.metadata[key]=meta
                    self.rows[key]=(meta['owner'],meta['kind'],meta['phase'])
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_intake_pending'").fetchone():
                self.intakes=list(db.execute('SELECT owner,lane,kind,created,channel_id FROM desk_intake_pending'))
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_archive'").fetchone():
                self.placements={r[0]:{'location':r[1],'pending':r[2]} for r in db.execute('SELECT id,location,pending FROM desk_archive')}
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='desk_routing'").fetchone():
                for key,consent,raw in db.execute('SELECT id,consent,role_ids FROM desk_routing'):
                    ids=json.loads(raw)
                    if type(consent) is not int or consent!=1 or not isinstance(ids,list) or not ids or any(type(x) is not int or x<=0 for x in ids) or len(set(ids))!=len(ids):
                        raise ValueError('Neplatná evidence souhlasu.')
                    self.routes[key]=set(ids)
                if 'revoking' in {r[1] for r in db.execute('PRAGMA table_info(desk_routing)')}:
                    for key,revoking in db.execute('SELECT id,revoking FROM desk_routing'):
                        if type(revoking) is not int or revoking not in (0,1):raise ValueError('Neplatná evidence souhlasu.')
                        if revoking:self.pending_routes.add(key)
        finally:db.close()
    def route(self,cid,kind,mapped):
        from desk import route_ids
        if str(cid) in self.pending_routes:raise ValueError('Odvolání souhlasu čeká na ověření.')
        ids=self.routes.get(str(cid),set())
        if ids and ids!=route_ids(kind,mapped,True):raise ValueError('Směrování nesouhlasí.')
        return ids
    def meta(self,cid):return self.metadata.get(str(cid))
    def archive_state(self,cid):return self.placements.get(str(cid),{'location':'active','pending':None})
    def phase(self,cid):
        key=str(cid)
        if key not in self.ids:return 'unknown'
        return self.rows.get(key,(None,None,'open'))[2]

def lab_is_paused(data,*,immutable=False):
    """Only explicit persisted disabled policy qualifies; missing policy is active."""
    path=Path(data)/'challenges.sqlite3'
    if not path.is_file():return False
    db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro'+('&immutable=1' if immutable else ''),uri=True)
    try:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lab_service_policy'").fetchone():return False
        row=db.execute('SELECT enabled FROM lab_service_policy WHERE id=1').fetchone()
        return row is not None and type(row[0]) is int and row[0]==0
    finally:db.close()

class GuildSnapshot:
    """One bounded REST snapshot reused by the existing projection."""
    def __init__(self,g,roles,channels,member):
        self.id,self.owner_id=g.id,g.owner_id
        self.roles,self.channels,self.member=roles,channels,member
    async def fetch_roles(self):return self.roles
    async def fetch_channels(self):return self.channels
    async def fetch_member(self,uid):
        if uid!=self.member.id:raise ValueError('Unexpected member request.')
        return self.member

async def inspect(client,guild,mapped,channels,state,desk,*,lab_paused=False):
    install_channel_compat()
    if not client.user or not client.user.bot:raise ValueError('Bot account required.')
    g=await client.fetch_guild(guild)
    if g.id!=guild:raise ValueError('Guild identity mismatch.')
    roles=await g.fetch_roles()
    current=await g.fetch_channels()
    me=await g.fetch_member(client.user.id)
    if me.id!=client.user.id or not me.bot:raise ValueError('Bot membership mismatch.')
    snapshot=GuildSnapshot(g,roles,current,me)
    report=await audit(snapshot,me.id,mapped,channels,state,desk)
    findings=report['findings']
    def finding(area,key,issue):
        findings.append({'area':area,'object':str(key),'issues':[issue]})
    by_id={c.id:c for c in current}
    role_ids={r.id for r in roles}
    for key,rid in mapped.items():
        if rid not in role_ids:finding('instalační mapa / role',key,'ID již neexistuje')
    for key,cid in channels.items():
        c=by_id.get(cid)
        if c is None:
            finding('instalační mapa / kanály',key,'ID již neexistuje')
        elif key in CHANNEL_KEYS:
            expected=discord.CategoryChannel if key=='feedback' else discord.TextChannel if key in PUBLISH else (discord.TextChannel,discord.ForumChannel)
            if not isinstance(c,expected):finding('instalační mapa / kanály',key,'nesprávný typ')
    parents={state.get('cases'),state.get('cases_archive')}-{None}
    for c in current:
        if isinstance(c,discord.TextChannel) and c.category_id in parents and c.id!=state.get('ticketlog'):
            row=desk.rows.get(str(c.id));data=parse_ticket(c.topic)
            if row and (not data or (row[0],row[1])!=(str(data[0]),data[1])):
                finding('evidence případů',c.id,'identita žadatele nebo služby neodpovídá snímku')
    from permission_audit_ui import case_record_issues
    for key in set(desk.metadata)|set(desk.placements)|set(desk.routes):
        if key not in desk.ids:finding('evidence případů',key,'chybí původní záznam případu')
        elif key not in desk.metadata and (key in desk.placements or key in desk.routes):
            finding('evidence případů',key,'směrování nebo přesun nemá evidovanou identitu případu')
    for key in desk.ids:
        c=by_id.get(int(key))
        meta=desk.meta(key)
        placement=desk.archive_state(key)
        issues=case_record_issues(meta,placement)
        for issue in issues:finding('evidence případů',key,issue)
        if key in desk.pending_routes:finding('evidence případů',key,'odvolání souhlasu čeká na ověření')
        if meta and meta['channel_deleted'] is not None:
            # Only a consistent, confirmed tombstone can explain absence.
            if c is not None:finding('evidence případů',key,'kanál potvrzeně odstraněného případu stále existuje')
            if not issues and key not in desk.pending_routes:continue
            finding('evidence případů',key,'odstranění kanálu nelze potvrdit')
            continue
        if meta and meta['delete_actor'] is not None:
            finding('evidence případů',key,'mazání čeká na ověření')
        expected=state.get('cases_archive' if placement['location']=='archive' else 'cases')
        if placement['pending'] or not expected or not isinstance(c,discord.TextChannel) or c.category_id!=expected:
            finding('evidence případů',key,'kanál chybí, je přesunut nebo čeká na ověření')
    # Uncertainty alone is not evidence of a privacy violation. Keep the
    # warning separate from blocking findings; existing channel checks remain.
    warnings=[]
    seen_intakes=set()
    for owner,lane,kind,created,cid in desk.intakes:
        try:
            snowflake(owner)
            if kind not in ('support','safety','collab','lab') or lane!=('safety' if kind=='safety' else 'routine') or type(created) is not int or created<=0:
                raise ValueError()
            if cid is not None:
                snowflake(cid)
                if cid in desk.ids or cid in seen_intakes:raise ValueError()
                seen_intakes.add(cid)
                observed=by_id.get(int(cid))
                if observed is not None and (not isinstance(observed,discord.TextChannel) or observed.category_id!=state.get('cases') or parse_ticket(observed.topic)!=(int(owner),kind)):
                    raise ValueError()
        except (ValueError,TypeError):
            finding('evidence případů','intake','rozporná evidence vytvoření ticketu')
    if desk.intakes:
        warnings.append({'area':'evidence případů','object':'intake','count':len(desk.intakes),'issues':['neověřená vytvoření čekají na ruční kontrolu; bez automatického opakování']})
        logging.getLogger('polygon.preflight').warning('Desk: %s unresolved intake reservations require manual review',len(desk.intakes))
    report['warnings']=warnings
    panel=by_id.get(state.get('panel'))
    pid=state.get('panel_message')
    if not isinstance(panel,discord.TextChannel) or not pid:
        finding('panel','ticket','chybí evidovaný panel nebo zpráva')
    else:
        try:
            m=await asyncio.wait_for(panel.fetch_message(pid),timeout=10)
            if m.id!=pid or m.author.id!=me.id or m.webhook_id is not None:
                finding('panel','ticket','identitu zprávy nelze potvrdit')
            else:
                from navigator_ui import safe_ticket_panel
                if not safe_ticket_panel(m,me.id):finding('panel','ticket','vlastní obsah nebo neznámý formát; zachovat při migraci')
        except (discord.HTTPException,asyncio.TimeoutError):
            finding('panel','ticket','zprávu nelze načíst')
    if report['administrator']:finding('globální práva','Administrator','stále přidělen; neodebírat bez živého testu')
    if not state.get('audit_category'):
        finding('volitelná služba','audit','dosud neaktivováno; doručování neověřeno')
    report.update({'guild':guild,'bot_id':me.id,'checked_at':datetime.now(timezone.utc).isoformat(),
                   'read_only':True,'gateway_connected':False,'production_ready':False,
                   'mapped_roles':len(mapped),'mapped_channels':len(channels),
                   'live_workflows_verified':False,'lab_paused':lab_paused is True})
    return report

async def check(root,guild,token,client_factory=discord.Client):
    before=verify(root,guild)
    mapped,channels=load_install(root/'installer',guild)
    state=json.loads((root/'runtime'/'state.json').read_text())['objects']
    state={k:snowflake(v) for k,v in state.items()}
    desk=ReadOnlyDesk(root/'runtime'/'cases.sqlite3')
    async with client_factory(intents=discord.Intents.none()) as client:
        await asyncio.wait_for(client.login(token),timeout=20)
        report=await asyncio.wait_for(inspect(client,guild,mapped,channels,state,desk,lab_paused=lab_is_paused(root/'runtime',immutable=True)),timeout=180)
    if verify(root,guild)!=before:raise ValueError('Snapshot changed during check.')
    report['snapshot_created']=before['created']
    return report

async def check_runtime(installer,data,guild,token,client_factory=discord.Client):
    """Read the actual stopped runtime under its caller's exclusive lock.
    Unlike a snapshot, SQLite WAL pages must be visible to this reader.
    """
    installer,data=Path(installer),Path(data)
    validate_installer(installer,guild);validate_state(data/'state.json',guild)
    for name,table in DATABASES.items():
        path=data/name
        if path.exists() or path.is_symlink():check_db(path,table)
    before=digest(data/'state.json')
    mapped,channels=load_install(installer,guild)
    state={k:snowflake(v) for k,v in json.loads((data/'state.json').read_text())['objects'].items()}
    desk=ReadOnlyDesk(data/'cases.sqlite3',immutable=False)
    async with client_factory(intents=discord.Intents.none()) as client:
        await asyncio.wait_for(client.login(token),timeout=20)
        report=await asyncio.wait_for(inspect(client,guild,mapped,channels,state,desk,lab_paused=lab_is_paused(data)),timeout=180)
    if digest(data/'state.json')!=before:raise ValueError('Runtime se během kontroly změnil.')
    return report

def main():
    p=argparse.ArgumentParser(description='Polygon preflight: pouze čtení Discord REST API, bez spuštění bota')
    p.add_argument('--snapshot',type=Path,required=True)
    p.add_argument('--guild',type=int,required=True)
    p.add_argument('--confirm-guild',type=int,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    try:
        g=snowflake(a.guild)
        if g!=a.confirm_guild:raise ValueError('Potvrzení serveru nesouhlasí.')
        root=a.snapshot.resolve()
        if a.out.resolve().is_relative_to(root) or a.out.exists() or a.out.is_symlink():raise ValueError('Report musí být nový soubor mimo zálohu.')
        verify(root,g)
        token=os.environ.get('DISCORD_TOKEN','').strip() or getpass.getpass('Polygon Bot token (hidden): ').strip()
        if not token:raise ValueError('Token missing.')
        report=asyncio.run(check(root,g,token))
        write_json(a.out,report)
        print(f"Preflight: {len(report['findings'])} nálezů · živé pracovní postupy NEOVĚŘENY")
        print('Report je soukromý; před sdílením zkontroluj identifikátory.')
    except (ValueError,TypeError,KeyError,AttributeError,OSError,sqlite3.Error,discord.DiscordException,asyncio.TimeoutError) as exc:
        # Never output HTTP response bodies or arbitrary exception messages (credentials).
        import traceback
        frames=traceback.extract_tb(exc.__traceback__)
        location=' > '.join(f'{Path(frame.filename).name}:{frame.lineno}:{frame.name}' for frame in frames[-5:])
        safe_messages={'Neznámý typ ACL.','Neplatný původní záznam ACL.','Nejednoznačné ACL.','ACL odkazuje na neznámou roli.','Neúplný snímek rolí.','Nelze ověřit úplná ID rolí bota.','Role člena není ve snímku.','Token missing.'}
        detail=f' ({exc})' if isinstance(exc,ValueError) and str(exc) in safe_messages else ''
        p.exit(1,'PREFLIGHT FAILED: '+type(exc).__name__+detail+'; žádné změny Discordu nebyly požadovány.\n'+location+'\n')
if __name__=='__main__':main()
