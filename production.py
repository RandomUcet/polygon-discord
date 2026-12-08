"""Explicit existing-guild live acceptance entrypoint. Never runs installer.

Not a stable release approval. A verified backup, successful offline rehearsal,
fresh REST preflight and typed owner/operator confirmation are mandatory.
"""
import argparse,asyncio,getpass,logging,os,sys
from pathlib import Path
from core import GUILD,snowflake
from recovery import verify,validate_state,validate_installer,digest,read_json,DATABASES
from runtime_lock import exclusive_runtime

PUBLISH_KEYS={'brief','security','journal','events','news','labaccess'}
PUBLISH_MISSING={'send_messages','embed_links','attach_files'}

def validate_target(guild,confirmation,installer,data,snapshot,rehearsal):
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
    validate_installer(installer,guild);validate_state(data/'state.json',guild)
    for name in (f'{guild}.json',f'{guild}-server.json'):
        if digest(installer/'state'/name)!=manifest['files']['installer/state/'+name]:
            raise ValueError('Instalační mapy se od zálohy změnily.')
    original=read_json(snapshot/'runtime'/'state.json')['objects']
    live=read_json(data/'state.json')['objects']
    if not {'live','members','online','cases','ticketlog','panel','panel_message'}<=original.keys():
        raise ValueError('Záloha neobsahuje úplné původní identity panelu a provozních kanálů.')
    if any(live.get(k)!=v for k,v in original.items()):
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
            or (area=='panel' and key=='ticket' and issues=={'vlastní obsah nebo neznámý formát; zachovat při migraci'})
            or (area=='globální práva' and key=='Administrator' and issues=={'stále přidělen; neodebírat bez živého testu'})
            or (area=='volitelná služba' and key=='audit' and issues=={'dosud neaktivováno; doručování neověřeno'})
        )
        if not allowed:result.append(f)
    return result

def main():
    p=argparse.ArgumentParser(description='Polygon 3.0 – kontrolované živé ověření existujícího serveru')
    for key in ('installer','data','snapshot','rehearsal'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--guild',type=int,required=True);p.add_argument('--confirm-guild',type=int,required=True)
    a=p.parse_args()
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    try:
        args=(a.guild,a.confirm_guild,a.installer,a.data,a.snapshot,a.rehearsal)
        gid,installer,data,snapshot=validate_target(*args)
        if input(f'Potvrď živý upgrade {gid} (zadej ID): ').strip()!=str(gid):raise ValueError('Zrušeno.')
        token=os.environ.get('DISCORD_TOKEN','').strip() or getpass.getpass('Polygon Bot token (hidden): ').strip()
        if not token:raise ValueError('Chybí token.')
        from preflight import check
        with exclusive_runtime(data):
            validate_target(*args)
            report=asyncio.run(check(snapshot,gid,token))
            blocked=blocking_findings(report)
            if blocked:
                for f in blocked:print(f"{f['area']} / {f['object']}: {', '.join(f['issues'])}",file=sys.stderr)
                raise ValueError('Živá kontrola našla nové překážky. Bot nebyl spuštěn.')
            print('Živá kontrola prošla; známé nálezy zůstávají k ověření.',flush=True)
            os.environ.update(POLYGON_GUILD=str(gid),POLYGON_INSTALLER=str(installer),POLYGON_DATA=str(data),
                              POLYGON_CYRIS_ORIGIN='',POLYGON_INTRANET_ORIGIN='',POLYGON_GITHUB_RELEASE='0')
            from bot import bot,CASES,ARTICLES,KNOWLEDGE,MODERATION,CULTURE,VOICE_ROOMS,EVENTS,CHALLENGES
            try:bot.run(token,log_handler=None)
            finally:
                for store in (CASES,ARTICLES,KNOWLEDGE,MODERATION,CULTURE,VOICE_ROOMS,EVENTS,CHALLENGES):store.db.close()
    except (ValueError,RuntimeError,OSError,KeyError,TypeError) as exc:
        p.exit(1,'LIVE START FAILED: '+str(exc)+'\n')

if __name__=='__main__':main()
