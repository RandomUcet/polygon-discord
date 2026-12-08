"""Personal learning portfolio computed from real educational records."""
from datetime import datetime,timezone
from core import snowflake
from challenges import PATHS
from learning_practice import QUESTIONS,progress as practice_progress
from learning_drills import DRILLS,progress as drill_progress
from challenge_catalog import PACK,ITEMS,CASE_PACK,CASE_ITEMS

PATH_DRILLS={
 'cyber_basics':('rpo',),
 'net_ops':('subnet','mask','permissions','binary','storage'),
 'dfir_lab':('log',),
 'dev_sec':('validation',),
}

def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS learning_preferences(
      member TEXT PRIMARY KEY, path TEXT NOT NULL, updated INTEGER NOT NULL)""")
    db.commit()

def set_focus(store,member,path,now=None):
    member=str(snowflake(member))
    if path is not None and path not in PATHS:raise ValueError('Neplatná studijní trasa.')
    with store.db:
        if path is None:store.db.execute('DELETE FROM learning_preferences WHERE member=?',(member,))
        else:
            now=int(datetime.now(timezone.utc).timestamp()) if now is None else now
            store.db.execute("""INSERT INTO learning_preferences VALUES(?,?,?)
                ON CONFLICT(member) DO UPDATE SET path=excluded.path,updated=excluded.updated""",(member,path,now))

def snapshot(store,member):
    member=str(snowflake(member))
    focus=store.db.execute('SELECT path FROM learning_preferences WHERE member=?',(member,)).fetchone()
    solved=store.solved_ids(member)
    practice=practice_progress(store,member);drills=drill_progress(store,member)
    passed={k for k in PATHS if practice.get(k,{}).get('best',-1)==len(QUESTIONS[k])}
    trained={k for k in DRILLS if drills.get(k,{}).get('completed',0)>0}
    catalog={r['slug']:r['challenge'] for r in store.db.execute('SELECT slug,challenge FROM challenge_catalog WHERE pack=?',(PACK,))}
    cases={r['slug']:r['challenge'] for r in store.db.execute('SELECT slug,challenge FROM challenge_catalog WHERE pack=?',(CASE_PACK,))}
    milestones=[];paths=[]
    for p in store.path_progress(member):
        k=p['key'];slugs=[r[0] for r in ITEMS if r[1]==k]
        done=sum(catalog.get(s) in solved for s in slugs)
        expected=len(slugs)
        # A retired catalog task never revokes already accepted evidence.
        if expected and done==expected:milestones.append((k,'Dokončený základ · '+p['title']))
        case_slugs=[r[0] for r in CASE_ITEMS if r[1]==k]
        case_done=sum(cases.get(s) in solved for s in case_slugs)
        if case_slugs and case_done==len(case_slugs):milestones.append(('case_'+k,'Dokončené případové studie · '+p['title']))
        paths.append({'key':k,'title':p['title'],'solved':p['solved'],'total':p['total'],
                      'catalog_done':done,'catalog_total':expected,'cases_done':case_done,'cases_total':len(case_slugs),'next':p['next'],
                      'quiz_best':practice.get(k,{}).get('best'),
                      'quiz_total':len(QUESTIONS[k]),
                      'drills_done':sum(d in trained for d in PATH_DRILLS[k]),
                      'drills_total':len(PATH_DRILLS[k])})
    if solved:milestones.insert(0,('first_solution','První uznaná praktická výzva'))
    if len(passed)==len(PATHS):milestones.append(('all_practice','Všechny znalostní trasy procvičeny bez chyby'))
    if len(trained)==len(DRILLS):milestones.append(('all_drills','Úspěšně zvládnuty všechny typy praktického tréninku'))
    counts,points,visible=store.progress(member)
    pending=store.db.execute("SELECT COUNT(*) FROM attempts WHERE member=? AND status='pending'",(member,)).fetchone()[0]
    return {'focus':focus['path'] if focus and focus['path'] in PATHS else None,'paths':paths,
            'milestones':milestones,'accepted':sum(counts.values()),'points':points,
            'pending':pending,'quiz_passed':len(passed),'drills_passed':len(trained),
            'visible':visible}

def report(data):
    lines=['POLYGON / Osobní studijní přehled',
           'Vygenerováno '+datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
           'Soukromý přehled aktivity, nikoli certifikace nebo ověření profesní způsobilosti.',
           '',f"Uznané výzvy: {data['accepted']} · Body: {data['points']} · Čeká na hodnocení: {data['pending']}"]
    for p in data['paths']:
        quiz='dosud neprocvičeno' if p['quiz_best'] is None else f"{p['quiz_best']}/{p['quiz_total']}"
        lines.extend(('',p['title'],f"Startovní výzvy: {p['catalog_done']}/{p['catalog_total']}",
                      f"Případové studie: {p['cases_done']}/{p['cases_total']}",
                      'Nejlepší znalostní výsledek: '+quiz,
                      f"Typy tréninku zvládnuté alespoň jednou: {p['drills_done']}/{p['drills_total']}"))
    lines.extend(('','Milníky',*(name for _,name in data['milestones'])))
    if not data['milestones']:lines.append('Dosud žádný dosažený milník.')
    return '\n'.join(lines)+'\n'
