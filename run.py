"""Development staging entry point; no database access before process lock."""
import logging, os, sys
from runtime_lock import exclusive_runtime
from core import staging_target,bind_staging_state
from pathlib import Path

def main():
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    data=Path(os.environ.get('POLYGON_DATA','data'))
    if (data.parent/'upgrade-report.json').exists():sys.exit('Offline migrační kopie není schválena k produkčnímu spuštění.')
    try:
        args=(os.environ.get('POLYGON_GUILD'),os.environ.get('POLYGON_STAGING_GUILD'),os.environ.get('POLYGON_INSTALLER'),os.environ.get('POLYGON_DATA'))
        gid,install,data=staging_target(*args)
        token=os.environ.get('DISCORD_TOKEN','').strip()
        if not token:sys.exit('Chybí DISCORD_TOKEN. Spusť start.py.')
        with exclusive_runtime(data):
            staging_target(*args)
            bind_staging_state(data,gid)
            from bot import bot, CASES, ARTICLES, KNOWLEDGE, MODERATION, CULTURE, VOICE_ROOMS, EVENTS, CHALLENGES
            try:bot.run(token,log_handler=None)
            finally:
                for store in (CASES,ARTICLES,KNOWLEDGE,MODERATION,CULTURE,VOICE_ROOMS,EVENTS,CHALLENGES):store.db.close()
    except (RuntimeError,ValueError,OSError,KeyError,TypeError) as e:sys.exit('START FAILED: '+str(e))

if __name__=='__main__':main()
