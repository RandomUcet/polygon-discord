"""Offline upgrade rehearsal from verified snapshot; never launches a Discord session."""
import argparse,asyncio,hashlib,os,sqlite3,subprocess,sys,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from core import GUILD,snowflake
from recovery import DATABASES,verify,restore,new_target,stage_for,publish,validate_files,digest,write_json
from runtime_lock import exclusive_runtime

ROOT=Path(__file__).resolve().parent
def candidate_fingerprint(root=ROOT):
    """Bind the rehearsal to the local runtime source and dependency manifest.

    Works in a Git checkout or unpacked candidate. No secrets, DBs, test code,
    user configuration or Git metadata enter the digest. This is a consistency
    check, not a signature against a malicious local operator.
    """
    root=Path(root)
    files=sorted(p for p in root.glob('*.py') if not p.name.startswith('test_'))
    files.append(root/'requirements.txt')
    if not (root/'bot.py').is_file():raise ValueError('Chybí zdrojový kód kandidáta.')
    h=hashlib.sha256(b'CYLAB-runtime-fingerprint-v1\0')
    for path in files:
        if path.is_symlink() or not path.is_file():raise ValueError('Neúplný nebo neplatný zdroj kandidáta.')
        h.update(path.name.encode('utf-8')+b'\0'+hashlib.sha256(path.read_bytes()).hexdigest().encode('ascii')+b'\0')
    return h.hexdigest()

def verify_candidate(report,root=ROOT):
    if report.get('candidate_fingerprint')!=candidate_fingerprint(root):
        raise ValueError('Offline zkouška neodpovídá aktuálnímu kódu. Vytvoř novou zálohu a zkoušku migrace.')

def inventory(data):
    result={}
    for name in DATABASES:
        path=data/name
        if not path.exists():continue
        db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)
        try:
            tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            result[name]={t:db.execute('SELECT COUNT(*) FROM "'+t.replace('"','""')+'"').fetchone()[0] for t in tables}
        finally:db.close()
    return result

async def initialize(root,guild):
    # Separate subprocess, explicit copied state and no token or optional integrations.
    os.environ.update(POLYGON_DATA=str(root/'runtime'),POLYGON_INSTALLER=str(root/'installer'),POLYGON_GUILD=str(guild))
    with exclusive_runtime(root/'runtime'):
        import bot
        stores=(bot.CASES,bot.ARTICLES,bot.KNOWLEDGE,bot.MODERATION,bot.CULTURE,bot.VOICE_ROOMS,bot.EVENTS,bot.CHALLENGES)
        try:
            commands=bot.bot.tree.get_commands(guild=bot.GUILD_OBJ)
            if bot.GUILD_ID!=guild or not commands or bot.bot.intents.members or bot.bot.intents.message_content:
                raise RuntimeError('Offline konfigurace není bezpečná.')
            # Deliberately never call setup_hook, login, start, sync or on_ready.
        finally:
            await bot.bot.close()
            for s in stores:s.db.close()

def prepare(snapshot,target,guild=GUILD):
    guild=snowflake(guild);snapshot=Path(snapshot).resolve();target=new_target(target)
    if target.resolve().is_relative_to(snapshot):raise ValueError('Cíl musí být mimo zálohu.')
    m=verify(snapshot,guild)
    revision=candidate_fingerprint()
    stage=stage_for(target)
    try:
        copy=stage/'candidate'
        restore(snapshot,guild,copy)
        before=inventory(copy/'runtime')
        env={k:v for k,v in os.environ.items() if k in ('PATH','HOME','SYSTEMROOT','WINDIR','TEMP','TMP','TMPDIR','LANG','LC_ALL')}
        env['PYTHONDONTWRITEBYTECODE']='1'
        result=subprocess.run([sys.executable,'-I',str(ROOT/'prepare_upgrade.py'),'--internal-initialize',str(copy),'--guild',str(guild)],env=env,cwd=ROOT,timeout=120,capture_output=True,text=True)
        if result.returncode:raise RuntimeError('Offline inicializace kandidáta selhala. Zdrojová záloha nebyla změněna.')
        validate_files(copy,guild)
        after=inventory(copy/'runtime')
        if set(after)!=set(DATABASES):raise ValueError('Neúplná sada databází.')
        for name,tables in before.items():
            for table,count in tables.items():
                if after[name].get(table,-1)<count:raise ValueError('Migrace odstranila původní záznamy.')
        for key,value in m['files'].items():
            if not key.endswith('.sqlite3') and digest(copy/key)!=value:raise ValueError('Migrace změnila mapu identit.')
        if verify(snapshot,guild)!=m:raise ValueError('Zdrojová záloha se mezitím změnila.')
        if candidate_fingerprint()!=revision:raise ValueError('Kód kandidáta se během zkoušky změnil.')
        # The old manifest describes pre-migration bytes, not the migrated copy.
        (copy/'manifest.json').unlink()
        write_json(copy/'upgrade-report.json',{'guild':guild,'source_manifest':m,'before_counts':before,'after_counts':after,
             'candidate_fingerprint':revision,'offline_only':True,'discord_mutations':False,'ready_for_production':False})
        publish(copy,target)
        return {'databases':len(after),'previous_databases':len(before),'guild':guild}
    finally:shutil.rmtree(stage,ignore_errors=True)

def main():
    p=argparse.ArgumentParser(description='Offline příprava migrace CYLAB (bez tokenu a připojení)')
    p.add_argument('--guild',type=int,default=GUILD)
    p.add_argument('--snapshot');p.add_argument('--out');p.add_argument('--internal-initialize',help=argparse.SUPPRESS)
    a=p.parse_args()
    try:
        if a.internal_initialize:
            # Even direct internal invocation cannot target a live directory: require
            # a valid snapshot layout and no token before importing candidate code.
            root=Path(a.internal_initialize)
            if os.environ.get('DISCORD_TOKEN') or any(k.startswith('POLYGON_') for k in os.environ):raise ValueError('Nepovolené prostředí.')
            if root.name!='candidate' or not root.parent.name.startswith('.polygon-stage-'):
                raise ValueError('Interní inicializace vyžaduje pracovní kopii.')
            verify(root,a.guild)
            asyncio.run(initialize(root,a.guild));return
        if not a.snapshot or not a.out:p.error('Vyžaduje --snapshot a --out.')
        r=prepare(a.snapshot,a.out,a.guild)
        print(f"OK: offline kandidát · {r['databases']} databází · žádné připojení k Discordu")
    except (ValueError,RuntimeError,OSError,sqlite3.Error,KeyError,TypeError,subprocess.TimeoutExpired) as exc:p.exit(1,'UPGRADE CHECK FAILED: '+str(exc)+'\n')

if __name__=='__main__':main()
