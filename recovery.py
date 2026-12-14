"""Offline, guild-bound state snapshots. Never contacts Discord or reads the token."""
import argparse,hashlib,json,os,re,shutil,sqlite3,tempfile
from pathlib import Path
from datetime import datetime,timezone
from core import GUILD,load_install,snowflake
from runtime_lock import exclusive_runtime

FORMAT=1
DATABASES={
    'cases.sqlite3':'cases','editorial.sqlite3':'articles','knowledge.sqlite3':'knowledge',
    'moderation.sqlite3':'sanctions','culture.sqlite3':'proposals','voice.sqlite3':'voice_rooms',
    'events.sqlite3':'events','challenges.sqlite3':'challenges',
}
MAX_MANIFEST=65536
MAX_JSON=4*1024*1024

def regular(p):
    if p.is_symlink() or not p.is_file():raise ValueError('Chybí běžný soubor: '+p.name)
    return p

def read_json(p,limit=MAX_JSON):
    regular(p)
    if p.stat().st_size>limit:raise ValueError('JSON překročil limit: '+p.name)
    return json.loads(p.read_text(encoding='utf-8'))

def write_json(p,value):
    with p.open('x',encoding='utf-8') as out:
        os.chmod(p,0o600);json.dump(value,out,indent=2,ensure_ascii=False);out.flush();os.fsync(out.fileno())

def digest(p):
    regular(p);h=hashlib.sha256()
    with p.open('rb') as src:
        for chunk in iter(lambda:src.read(1024*1024),b''):h.update(chunk)
    return {'size':p.stat().st_size,'sha256':h.hexdigest()}

def private_copy(src,dst):
    regular(src)
    with src.open('rb') as a,dst.open('xb') as b:
        os.chmod(dst,0o600);shutil.copyfileobj(a,b);b.flush();os.fsync(b.fileno())

def check_db(p,table):
    regular(p)
    db=sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True)
    try:
        if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:raise ValueError('Poškozená databáze: '+p.name)
        if db.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Porušené vazby: '+p.name)
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
            raise ValueError('Chybí očekávaná tabulka: '+p.name)
    finally:db.close()

def validate_state(p,guild):
    state=read_json(p)
    if not isinstance(state,dict) or set(state)!={'guild','objects'} or state['guild']!=guild or not isinstance(state['objects'],dict):
        raise ValueError('Runtime stav neodpovídá serveru.')
    for key,v in state['objects'].items():
        if not re.fullmatch(r'[a-z][a-z0-9_]*',key):raise ValueError('Neočekávaný klíč stavu.')
        snowflake(v)

def installer_names(guild):
    return [f'{guild}.json',f'{guild}-server.json']

def validate_installer(root,guild):
    root=Path(root)
    if (root/'state').is_symlink():raise ValueError('Instalační stav nesmí být symlink.')
    for name in installer_names(guild):regular(root/'state'/name)
    roles=read_json(root/'state'/installer_names(guild)[0])
    server=read_json(root/'state'/installer_names(guild)[1])
    if not isinstance(roles,dict) or not isinstance(server,dict) or set(server)-{'channels','hooks','messages','forums','archived'}:
        raise ValueError('Neočekávaná struktura instalačního stavu; nebudeme kopírovat neznámá data.')
    for key,vals in server.items():
        if key=='archived':
            if not isinstance(vals,list):raise ValueError('Neplatný archiv.')
            ids=vals
        else:
            if not isinstance(vals,dict):raise ValueError('Neplatná mapa ID.')
            ids=vals.values()
        for v in ids:snowflake(v)
    load_install(root,guild)

def validate_files(root,guild):
    validate_state(root/'runtime'/'state.json',guild)
    validate_installer(root/'installer',guild)
    for name,table in DATABASES.items():
        p=root/'runtime'/name
        if p.exists():check_db(p,table)

def snapshot_db(src,dst):
    regular(src)
    with dst.open('xb'):os.chmod(dst,0o600)
    a=sqlite3.connect(src.resolve().as_uri()+'?mode=ro',uri=True)
    b=sqlite3.connect(dst)
    try:
        a.backup(b);b.commit()
        if b.execute('PRAGMA journal_mode=DELETE').fetchone()[0].lower()!='delete':
            raise ValueError('Nepodařilo se vytvořit samostatnou databázi: '+dst.name)
    finally:b.close();a.close()
    with dst.open('rb') as fd:os.fsync(fd.fileno())

def layout(guild):
    return {'runtime/state.json',*(f'runtime/{n}' for n in DATABASES),*(f'installer/state/{n}' for n in installer_names(guild))}

def new_target(path):
    path=Path(path).absolute()
    if path.exists() or path.is_symlink():raise ValueError('Cíl již existuje. Nebude přepsán.')
    if not path.parent.is_dir():raise ValueError('Rodičovský adresář musí existovat.')
    return path

def stage_for(target):
    return Path(tempfile.mkdtemp(prefix='.polygon-stage-',dir=target.parent))

def publish(stage,target):
    # Local operator must control the parent directory. No overwrite of an existing target.
    if target.exists() or target.is_symlink():raise ValueError('Cíl mezitím vznikl; nebude přepsán.')
    os.rename(stage,target)
    if os.name!='nt':
        fd=os.open(target.parent,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)

def backup(data,installer,guild,target):
    guild=snowflake(guild);data=Path(data).absolute();installer=Path(installer).absolute()
    target=new_target(target)
    if not data.is_dir() or data.is_symlink():raise ValueError('Runtime adresář není dostupný.')
    if target.resolve().is_relative_to(data.resolve()) or target.resolve().is_relative_to((installer/'state').resolve()):
        raise ValueError('Záloha musí být mimo runtime a instalační stav.')
    with exclusive_runtime(data):
        validate_state(data/'state.json',guild);validate_installer(installer,guild)
        for p in data.iterdir():
            if p.name.endswith(('.sqlite3','.db','.sqlite','.sqlite3-wal','.sqlite3-shm','.sqlite3-journal')) and p.name not in DATABASES and not any(p.name==n+s for n in DATABASES for s in ('-wal','-shm','-journal')):
                raise ValueError('Neznámá databáze: '+p.name)
        stage=stage_for(target)
        try:
            (stage/'runtime').mkdir(mode=0o700)
            (stage/'installer'/'state').mkdir(parents=True,mode=0o700)
            private_copy(data/'state.json',stage/'runtime'/'state.json')
            for name in DATABASES:
                src=data/name
                if src.exists() or src.is_symlink():
                    for suffix in ('-wal','-shm','-journal'):
                        if (data/(name+suffix)).is_symlink():raise ValueError('Databázový sidecar je symlink.')
                    snapshot_db(src,stage/'runtime'/name)
            for name in installer_names(guild):private_copy(installer/'state'/name,stage/'installer'/'state'/name)
            validate_files(stage,guild)
            files={p.relative_to(stage).as_posix():digest(p) for p in stage.rglob('*') if p.is_file()}
            manifest={'format':FORMAT,'guild':guild,'created':datetime.now(timezone.utc).isoformat(),'files':files,'missing_databases':sorted(set(DATABASES)-{Path(p).name for p in files})}
            write_json(stage/'manifest.json',manifest)
            verify(stage,guild)
            publish(stage,target)
            return manifest
        finally:
            if stage.exists():shutil.rmtree(stage)

def verify(root,guild):
    guild=snowflake(guild);root=Path(root)
    if not root.is_dir() or root.is_symlink():raise ValueError('Neplatný adresář zálohy.')
    m=read_json(root/'manifest.json',MAX_MANIFEST)
    if not isinstance(m,dict) or set(m)!={'format','guild','created','files','missing_databases'} or m['format']!=FORMAT or m['guild']!=guild:
        raise ValueError('Formát nebo server zálohy nesouhlasí.')
    files=m['files']
    required={'runtime/state.json',*(f'installer/state/{n}' for n in installer_names(guild))}
    if not isinstance(files,dict) or not required<=set(files) or not set(files)<=layout(guild):
        raise ValueError('Neplatný seznam souborů zálohy.')
    if not isinstance(m['created'],str):raise ValueError('Neplatný čas zálohy.')
    if m['missing_databases']!=sorted(set(DATABASES)-{Path(p).name for p in files}):
        raise ValueError('Seznam chybějících databází nesouhlasí.')
    found=set()
    for p in root.rglob('*'):
        if p.is_symlink():raise ValueError('Záloha nesmí obsahovat symlinky.')
        if p.is_file():found.add(p.relative_to(root).as_posix())
        elif not p.is_dir():raise ValueError('Neočekávaný typ souboru.')
    if found!=set(files)|{'manifest.json'}:raise ValueError('Záloha obsahuje chybějící nebo neočekávané soubory.')
    for path,expected in files.items():
        if digest(root/path)!=expected:raise ValueError('Kontrolní součet nesouhlasí: '+path)
    validate_files(root,guild)
    return m

def restore(root,guild,target):
    guild=snowflake(guild);root=Path(root);target=new_target(target)
    if target.resolve().is_relative_to(root.resolve()):raise ValueError('Cíl musí být mimo zálohu.')
    m=verify(root,guild);stage=stage_for(target)
    try:
        # Prepare independent restored runtime and installer directories. Never overwrite live state.
        for path in m['files']:
            dst=stage/path;dst.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
            private_copy(root/path,dst)
        private_copy(root/'manifest.json',stage/'manifest.json')
        verify(stage,guild);publish(stage,target);return m
    finally:
        if stage.exists():shutil.rmtree(stage)

# Fixed table/age-column allowlist. Age is descriptive, not permission to erase.
INVENTORY={
    'cases.sqlite3':{'cases':None,'desk_cases':'updated','desk_events':'created','desk_routing':None,'desk_archive':None,'desk_note_retention':'minimized','desk_intake_pending':'created'},
    'editorial.sqlite3':{'articles':'created','article_revisions':'changed','article_reconciliation':'verified','observatory_items':'published','observatory_digests':'created','observatory_health':'checked','observatory_config':'changed','observatory_feed_settings':'changed','radar_subscriptions':None,'spark_settings':'updated','spark_enrichments':'created','spark_index':'updated','spark_jobs':'updated','spark_calls':'created','spark_digests':'created','spark_insights':'updated'},
    'knowledge.sqlite3':{'knowledge':'updated','knowledge_catalog':None},
    'moderation.sqlite3':{'sanctions':'updated','appeals':'created','moderation_events':'created','moderation_ticket_links':'changed','moderation_remedies':'created',
        'audit_outbox':'finished','guard_incidents':'resolved','guard_containment':'changed','guard_rules':'changed','guard_domains':None,'guard_exemptions':None,'audit_cursor':None,'audit_metrics':None,'audit_retention_policy':'changed','verification_policy':'updated','verification_audit':'created'},
    'culture.sqlite3':{'proposals':'updated','proposal_votes':None,'proposal_events':'created','highlights':'created','highlight_votes':'created','digest_policy':'changed','digests':'finished'},
    'voice.sqlite3':{'voice_rooms':'created','voice_pending':'created','voice_access':None},
    'events.sqlite3':{'events':'ends','event_regs':None,'event_notice_preferences':None,'event_notices':'finished','opportunities':'deadline','opportunity_reports':'created','opportunities_catalog':None,'identity_policy':'changed','identity_audit':'created'},
    'challenges.sqlite3':{'challenges':'created','attempts':'created','leaderboard_members':None,'lab_requests':'created','lab_service_policy':'changed','learning_resources':'updated','learning_progress':'updated','learning_catalog':None,'challenge_catalog':None,'learning_practice':'updated','learning_drills':'updated','learning_preferences':'updated','challenge_forum':None,'challenge_review_claims':'expires'},
}

def inventory(root,guild):
    """Read verified snapshot only; no row values, IDs, paths or private content."""
    root=Path(root);manifest=verify(root,guild)
    try:
        captured=datetime.fromisoformat(manifest['created'])
        if captured.tzinfo is None or captured.utcoffset() is None:raise ValueError()
        now=int(captured.timestamp())
        if now<=0:raise ValueError()
    except (ValueError,TypeError,OverflowError,OSError):
        raise ValueError('Čas zálohy nelze ověřit.') from None
    result={'format':1,'snapshot_created':manifest['created'],'read_only':True,
        'deletion_authorized':False,'discord_copies_inspected':False,'databases':{}}
    for name in DATABASES:
        if name in manifest['missing_databases']:
            result['databases'][name]={'status':'missing'};continue
        db=sqlite3.connect((root/'runtime'/name).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
        try:
            db.execute('PRAGMA query_only=ON')
            actual={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
            known=INVENTORY[name];rows={}
            for table,column in known.items():
                if table not in actual:
                    rows[table]={'status':'missing'};continue
                total=db.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
                record={'status':'present','rows':total,'age_column':column}
                cols={r[1] for r in db.execute(f'PRAGMA table_info("{table}")')}
                if column is not None and column in cols:
                    # Count only valid positive integer epochs no later than
                    # the snapshot. Null/future/invalid values stay unknown.
                    valid=f'typeof("{column}")=\'integer\' AND "{column}">0 AND "{column}"<=?'
                    old=[]
                    for days in (30,90,365):
                        old.append(db.execute(f'SELECT COUNT(*) FROM "{table}" WHERE '+valid+f' AND "{column}"<=?',(now,now-days*86400)).fetchone()[0])
                    n=db.execute(f'SELECT COUNT(*) FROM "{table}" WHERE '+valid,(now,)).fetchone()[0]
                    record['age_counts']={'under_30_days':n-old[0],'30_to_89_days':old[0]-old[1],'90_to_364_days':old[1]-old[2],'365_days_or_more':old[2],'unknown_or_future':total-n}
                elif column is not None:record['age_counts']=None
                rows[table]=record
            # Explicit protection counts, without returning any identity.
            protections={}
            for table,column,label in (
                ('desk_note_retention','hold','local_note_holds'),
                ('audit_outbox','retention_hold','audit_holds'),
            ):
                if table in actual and column in {r[1] for r in db.execute(f'PRAGMA table_info("{table}")')}:
                    protections[label]=db.execute(f'SELECT COUNT(*) FROM "{table}" WHERE "{column}"=1').fetchone()[0]
            result['databases'][name]={'status':'present','tables':rows,'unclassified_table_count':len(actual-set(known)),'protection_counts':protections}
        finally:db.close()
    if verify(root,guild)!=manifest:raise ValueError('Zdrojová záloha se mezitím změnila.')
    return result

def inventory_report(root,guild,out):
    root=Path(root).resolve();out=new_target(out)
    if out.resolve().is_relative_to(root):raise ValueError('Report musí být mimo zálohu.')
    result=inventory(root,guild)
    write_json(out,result)
    return result

def main():
    p=argparse.ArgumentParser(description='Offline zálohy Polygonu — bez tokenu a připojení k Discordu')
    p.add_argument('--guild',type=int,default=GUILD)
    sub=p.add_subparsers(dest='action',required=True)
    b=sub.add_parser('backup');b.add_argument('--data',required=True);b.add_argument('--installer',required=True);b.add_argument('--out',required=True)
    v=sub.add_parser('verify');v.add_argument('snapshot')
    r=sub.add_parser('restore');r.add_argument('snapshot');r.add_argument('--out',required=True)
    q=sub.add_parser('inventory');q.add_argument('snapshot');q.add_argument('--out',required=True)
    a=p.parse_args()
    try:
        if a.action=='backup':m=backup(a.data,a.installer,a.guild,a.out)
        elif a.action=='verify':m=verify(a.snapshot,a.guild)
        elif a.action=='inventory':
            inventory_report(a.snapshot,a.guild,a.out)
            print('OK: souhrnná inventura zálohy; žádné mazání ani připojení k Discordu.');return
        else:m=restore(a.snapshot,a.guild,a.out)
    except (ValueError,RuntimeError,OSError,sqlite3.Error,KeyError,TypeError) as exc:p.exit(1,'RECOVERY FAILED: '+str(exc)+'\n')
    print(f"OK: server {m['guild']} · {len(m['files'])} souborů · {len(m['missing_databases'])} dosud nevytvořených databází")
    if a.action=='restore':print('Obnovená kopie je samostatná. Produkční adresář nebyl změněn.')

if __name__=='__main__':main()
