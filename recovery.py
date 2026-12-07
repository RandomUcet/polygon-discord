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
    with sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True) as db:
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

def main():
    p=argparse.ArgumentParser(description='Offline zálohy Polygonu — bez tokenu a připojení k Discordu')
    p.add_argument('--guild',type=int,default=GUILD)
    sub=p.add_subparsers(dest='action',required=True)
    b=sub.add_parser('backup');b.add_argument('--data',required=True);b.add_argument('--installer',required=True);b.add_argument('--out',required=True)
    v=sub.add_parser('verify');v.add_argument('snapshot')
    r=sub.add_parser('restore');r.add_argument('snapshot');r.add_argument('--out',required=True)
    a=p.parse_args()
    try:
        if a.action=='backup':m=backup(a.data,a.installer,a.guild,a.out)
        elif a.action=='verify':m=verify(a.snapshot,a.guild)
        else:m=restore(a.snapshot,a.guild,a.out)
    except (ValueError,RuntimeError,OSError,sqlite3.Error,KeyError,TypeError) as exc:p.exit(1,'RECOVERY FAILED: '+str(exc)+'\n')
    print(f"OK: server {m['guild']} · {len(m['files'])} souborů · {len(m['missing_databases'])} dosud nevytvořených databází")
    if a.action=='restore':print('Obnovená kopie je samostatná. Produkční adresář nebyl změněn.')

if __name__=='__main__':main()
