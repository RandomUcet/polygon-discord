"""Production entry point; no state/database access before acquiring process lock."""
import logging, os, sys
from runtime_lock import exclusive_runtime

def main():
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(name)s: %(message)s')
    token=os.environ.get('DISCORD_TOKEN','').strip()
    if not token:sys.exit('Chybí DISCORD_TOKEN. Spusť start.py.')
    try:
        with exclusive_runtime(os.environ.get('POLYGON_DATA','data')):
            from bot import bot, CASES, ARTICLES, KNOWLEDGE, MODERATION, CULTURE, VOICE_ROOMS, EVENTS, CHALLENGES
            try:bot.run(token,log_handler=None)
            finally:
                for store in (CASES,ARTICLES,KNOWLEDGE,MODERATION,CULTURE,VOICE_ROOMS,EVENTS,CHALLENGES):store.db.close()
    except RuntimeError as e:sys.exit('START FAILED: '+str(e))

if __name__=='__main__':main()
