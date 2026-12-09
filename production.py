"""Explicit existing-guild live acceptance entrypoint. Never runs installer.

Not a stable release approval. A verified backup, successful offline rehearsal,
fresh REST preflight and typed owner/operator confirmation are mandatory.
"""
import argparse,asyncio,getpass,logging,os,sys,signal,subprocess,re,tempfile,time
import discord
from pathlib import Path
from core import GUILD,PUBLISH,snowflake
from recovery import verify,validate_state,validate_installer,digest,read_json,DATABASES
from runtime_lock import exclusive_runtime
from prepare_upgrade import verify_candidate

PUBLISH_KEYS=set(PUBLISH)
PUBLISH_MISSING={'view_channel','send_messages','read_message_history','embed_links','attach_files'}
# These findings are a projection with Administrator stripped, not current
# access. Only the existing explicitly mapped publishing destinations qualify;
# missing objects, privacy, role hierarchy and other findings remain blocking.
PAUSED_LAB_MISSING={'view_channel','send_messages','read_message_history','embed_links','attach_files'}

# CYLAB LIVE stats channels (live/members/online) are retired in favor of Identity & Presence.
FOUNDATION={'cases','ticketlog','panel','panel_message'}

def validate_target(guild,confirmation,installer,data,snapshot,rehearsal,service=False):
    guild=snowflake(guild)
    if guild!=GUILD or snowflake(confirmation)!=guild:raise ValueError('Potvrzení existujícího serveru nesouhlasí.')
    installer=Path(installer).resolve();data=Path(data).resolve()
    snapshot=Path(snapshot).resolve();rehearsal=Path(rehearsal).resolve()
    roots=(installer,data,snapshot,rehearsal)
    if any(a==b or a.is_relative_to(b) or b.is_relative_to(a) for i,a in enumerate(roots) for b in roots[i+1:]):
        raise ValueError('Runtime, instalační mapy, záloha a zkouška migrace musí být oddělené.')
    if (data.parent/'manifest.json').exists() or (data.parent/'upgrade-report.json').exists():
        raise ValueError('Nelze spustit přímo zálohu ani zkušební kopii.')
    manifest=verify(snapshot,guild)
    report=read_json(rehearsal/'upgrade-report.json')
    if report.get('guild')!=guild or report.get('source_manifest')!=manifest or report.get('offline_only') is not True or report.get('discord_mutations') is not False or set(report.get('after_counts',{}))!=set(DATABASES):
        raise ValueError('Zkouška migrace neodpovídá ověřené záloze.')
    verify_candidate(report)
    validate_installer(installer,guild);validate_state(data/'state.json',guild)
    for name in (f'{guild}.json',f'{guild}-server.json'):
        if digest(installer/'state'/name)!=manifest['files']['installer/state/'+name]:
            raise ValueError('Instalační mapy se od zálohy změnily.')
    original=read_json(snapshot/'runtime'/'state.json')['objects']
    live=read_json(data/'state.json')['objects']
    if not FOUNDATION<=original.keys():
        raise ValueError('Záloha neobsahuje úplné původní identity panelu a provozních kanálů.')
    # A service restart may contain later, authorized dynamic object changes.
    checked={k:original[k] for k in FOUNDATION} if service else original
    if any(live.get(k)!=v for k,v in checked.items()):
        raise ValueError('Původní identity runtime se změnily.')
    return guild,installer,data,snapshot

def blocking_findings(report):
    result=[]
    admin=report.get('administrator') is True
    for f in report['findings']:
        area,key,issues=f['area'],f['object'],set(f['issues'])
        allowed=(
            (admin and area=='globální práva' and key=='Základní provoz' and issues=={'create_private_threads'})
            or (admin and area=='kanály' and key in PUBLISH_KEYS and bool(issues) and issues<=PUBLISH_MISSING)
            or (report.get('lab_paused') is True and area=='kanály' and key=='labaccess' and bool(issues) and issues<=PAUSED_LAB_MISSING)
            or (area=='panel' and key=='ticket' and issues=={'vlastní obsah nebo neznámý formát; zachovat při migraci'})
            or (area=='globální práva' and key=='Administrator' and issues=={'stále přidělen; neodebírat bez živého testu'})
            or (area=='volitelná služba' and key=='audit' and issues=={'dosud neaktivováno; doručování neověřeno'})
        )
        if not allowed:result.append(f)
    return result

def verify_revision(expected,root=None):
    if not expected or not re.fullmatch(r'[0-9a-f]{40}',expected):
        raise ValueError('Pro službu je nutný schválený úplný Git commit.')
    root=Path(root or Path(__file__).resolve().parent)
    def git(*args):
        return subprocess.run(['git','-C',str(root),*args],check=True,capture_output=True,text=True,timeout=10).stdout.strip()
    if git('rev-parse','HEAD')!=expected or git('status','--porcelain','--untracked-files=no'):
        raise ValueError('Verze služby neodpovídá schválenému čistému commitu.')

async def serve(bot,token):
    """Handle systemd SIGTERM and terminal SIGINT with normal Discord shutdown."""
    loop=asyncio.get_running_loop()
    stop=asyncio.Event()
    signals=[]
    for sig in (signal.SIGTERM,signal.SIGINT):
        try:loop.add_signal_handler(sig,stop.set);signals.append(sig)
        except (NotImplementedError,RuntimeError):pass
    try:
        async with bot:
            running=asyncio.create_task(bot.start(token))
            requested=asyncio.create_task(stop.wait())
            try:
                await asyncio.wait((running,requested),return_when=asyncio.FIRST_COMPLETED)
                if stop.is_set() and not running.done():
                    await bot.close()
                await running
                if not stop.is_set():raise RuntimeError('Discord runtime ukončen bez požadavku na zastavení.')
            finally:
                requested.cancel()
                if not running.done():running.cancel()
                await asyncio.gather(running,requested,return_exceptions=True)
    finally:
        for sig in signals:loop.remove_signal_handler(sig)

def prepare_once(installer,data,guild,work):
    """One durable backup; disposable rehearsal lives in the caller's temp directory."""
    from recovery import backup
    from prepare_upgrade import prepare
    installer,data=Path(installer).resolve(),Path(data).resolve()
    if snowflake(guild)!=GUILD:raise ValueError('Nesprávný produkční server.')
    validate_installer(installer,guild);validate_state(data/'state.json',guild)
    root=data.parent/'backups'
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    snapshot=root/('upgrade-'+time.strftime('%Y%m%d-%H%M%S')+'-'+str(os.getpid()))
    rehearsal=Path(work)/'rehearsal'
    backup(data,installer,guild,snapshot)
    prepare(snapshot,rehearsal,guild)
    print('Záloha: '+str(snapshot),flush=True)
    return snapshot,rehearsal

def main():
    p=argparse.ArgumentParser(description='CYLAB – kontrolované živé ověření existujícího serveru')
    for key in ('installer','data'):p.add_argument('--'+key,type=Path,required=True)
    for key in ('snapshot','rehearsal'):p.add_argument('--'+key,type=Path)
    p.add_argument('--upgrade',action='store_true',help='Automaticky připraví jedinou zálohu a dočasnou offline zkoušku.')
    p.add_argument('--guild',type=int,required=True);p.add_argument('--confirm-guild',type=int,required=True)
    p.add_argument('--service',action='store_true',help='Výslovně schválený provoz bez interaktivního zadání; vyžaduje token z prostředí.')
    p.add_argument('--approved-commit',help='Úplný schválený Git SHA pro provoz služby.')
    a=p.parse_args()
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    temporary=None
    try:
        if a.upgrade:
            if a.snapshot or a.rehearsal or a.guild!=GUILD or a.confirm_guild!=GUILD:raise ValueError('Upgrade vyžaduje správné potvrzení serveru a žádné ruční snapshot/rehearsal parametry.')
            if a.service:verify_revision(a.approved_commit)
            temporary=tempfile.TemporaryDirectory(prefix='cylab-rehearsal-')
            a.snapshot,a.rehearsal=prepare_once(a.installer,a.data,a.guild,temporary.name)
        elif not a.snapshot or not a.rehearsal:raise ValueError('Použij --upgrade nebo existující snapshot a rehearsal.')
        args=(a.guild,a.confirm_guild,a.installer,a.data,a.snapshot,a.rehearsal,a.service)
        gid,installer,data,snapshot=validate_target(*args)
        if a.service:
            verify_revision(a.approved_commit)
            token=os.environ.get('DISCORD_TOKEN','').strip()
        else:
            if input(f'Potvrď živý upgrade {gid} (zadej ID): ').strip()!=str(gid):raise ValueError('Zrušeno.')
            token=os.environ.get('DISCORD_TOKEN','').strip() or getpass.getpass('CYLAB Bot token (hidden): ').strip()
        if not token:raise ValueError('Chybí token.')
        from preflight import check_runtime
        with exclusive_runtime(data):
            validate_target(*args)
            if a.service:verify_revision(a.approved_commit)
            report=asyncio.run(check_runtime(installer,data,gid,token))
            blocked=blocking_findings(report)
            if blocked:
                for f in blocked:print(f"{f['area']} / {f['object']}: {', '.join(f['issues'])}",file=sys.stderr)
                raise ValueError('Živá kontrola našla nové překážky. Bot nebyl spuštěn.')
            print('Živá kontrola prošla; známé nálezy zůstávají k ověření.',flush=True)
            os.environ.update(POLYGON_GUILD=str(gid),POLYGON_INSTALLER=str(installer),POLYGON_DATA=str(data),
                              POLYGON_CYRIS_ORIGIN='',POLYGON_INTRANET_ORIGIN='',POLYGON_GITHUB_RELEASE='0')
            from bot import bot,CASES,ARTICLES,KNOWLEDGE,MODERATION,CULTURE,VOICE_ROOMS,EVENTS,CHALLENGES
            try:asyncio.run(serve(bot,token))
            finally:
                for store in (CASES,ARTICLES,KNOWLEDGE,MODERATION,CULTURE,VOICE_ROOMS,EVENTS,CHALLENGES):store.db.close()
    except (discord.DiscordException,asyncio.TimeoutError,subprocess.SubprocessError) as exc:
        p.exit(1,'LIVE START FAILED: '+type(exc).__name__+'\n')
    except (ValueError,RuntimeError,OSError,KeyError,TypeError) as exc:
        p.exit(1,'LIVE START FAILED: '+str(exc)+'\n')

    finally:
        if temporary is not None:temporary.cleanup()

if __name__=='__main__':main()
