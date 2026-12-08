"""Verified real recurring student, competition, discount and open-source opportunities.

Every URL was verified live on 2026-12-08. No fabricated dates, sponsors or jobs.
Recurring / year-round programs are explicitly marked ongoing=1 with clear eligibility.
"""
import time
from core import snowflake
from opportunities import OPP_KINDS,public_link

PACK='opportunities-2026-12'

# (slug, kind, title, body, organizer, url, location, eligibility, cost)
ITEMS=(
    ('kybersoutez','competition','Kybersoutěž — Národní soutěž v kybernetické bezpečnosti',
     'Celostátní soutěž v kybernetické bezpečnosti pro žáky a studenty v ČR (ZŠ, SŠ, VŠ). Osvětové, výběrové a finálové kolo s praktickými úlohami; cesta do národního týmu ECSC.',
     'AFCEA / Národní centrum kybernetické bezpečnosti','https://www.kybersoutez.cz/',
     'Online + prezenční finále v ČR','Žáci a studenti v ČR (dle ročníku a věkových kategorií)','Zdarma'),
    ('ecsc','ctf','European Cybersecurity Challenge (ECSC)',
     'Evropská soutěž národních studentských týmů v kybernetické bezpečnosti koordinovaná ENISA. Česká reprezentace se kvalifikuje přes národní soutěž.',
     'ENISA & národní organizátoři','https://ecsc.eu/',
     'Evropa (každoroční hostitelská země)','Mladí talenti a studenti z členských zemí (14–25 let)','Zdarma (kvalifikace přes národní kolo)'),
    ('picoctf','ctf','picoCTF — Mezinárodní vzdělávací CTF soutěž a celoroční gym',
     'Bezplatná online CTF soutěž pro středoškoláky i vysokoškoláky pořádaná Carnegie Mellon University, doplněná celoroční tréninkovou platformou.',
     'Carnegie Mellon University','https://picoctf.org/',
     'Online (celosvětově)','Středoškoláci, vysokoškoláci i samouci','Zdarma'),
    ('github-student-pack','student_program','GitHub Student Developer Pack',
     'Ověřený balík bezplatných vývojářských nástrojů, cloudových kreditů, domén a vzdělávacích licencí pro studenty s platným potvrzením o studiu.',
     'GitHub Education','https://education.github.com/pack',
     'Online','Studenti (13+ let, platný školní e-mail nebo doklad o studiu)','Zdarma po ověření studia'),
    ('jetbrains-student-pack','discount','JetBrains Educational — Bezplatné IDE licence pro studenty a učitele',
     'Bezplatný nekomerční přístup k profesionálním vývojovým prostředím JetBrains (PyCharm, IntelliJ IDEA, CLion, WebStorm aj.) po dobu studia nebo výuky.',
     'JetBrains','https://www.jetbrains.com/academy/student-pack/',
     'Online','Studenti a vyučující akreditovaných škol (školní e-mail / ISIC)','Zdarma po ověření studia'),
    ('gsoc','opensource','Google Summer of Code (GSoC)',
     'Mezinárodní program pro nové přispěvatele do open-source projektů s mentorováním a stipendiem od vybraných open-source organizací.',
     'Google Open Source','https://summerofcode.withgoogle.com/',
     'Online (mezinárodní)','Noví přispěvatelé do open-source (18+ let, dle pravidel ročníku)','Zdarma (stipendijní program)'),
    ('redhat-academy','inter_school','Red Hat Academy — Meziškolní program Linuxu a cloudu',
     'Partnerský akademický program pro střední a vysoké školy poskytující výukové materiály a laboratoře RHEL a OpenShift. Zapojení probíhá přes školu.',
     'Red Hat','https://www.redhat.com/en/services/training/red-hat-academy',
     'Partnerské školy (online / prezenčně)','Školy, vyučující a jejich studenti','Bezplatný program pro zapojené školy'),
    ('czechitas-events','workshop','Czechitas — Workshopy, komunitní setkání a kariérní akce',
     'Aktuální přehled českých workshopů, webinářů a komunitních akcí zaměřených na programování, data, testování a kyberbezpečnost.',
     'Czechitas','https://www.czechitas.cz/',
     'ČR (Praha, Brno, Ostrava aj.) i online','Veřejnost a zájemci o IT (dle podmínek akce)','Kombinace bezplatných akcí a placených kurzů'),
    ('nukib-osveta','student_program','NÚKIB Osvěta — Bezplatné kurzy a materiály pro školy',
     'Oficiální české vzdělávací kurzy a metodiky kyberbezpečnosti pro studenty, pedagogy a veřejnost připravené Národním úřadem pro kybernetickou a informační bezpečnost.',
     'NÚKIB','https://osveta.nukib.gov.cz/course/index.php',
     'Online (ČR)','Studenti, učitelé a veřejnost','Zdarma'),
    ('owasp-opensource','volunteer','OWASP — Zapojení do otevřených bezpečnostních projektů',
     'Možnost přispívat kódem, dokumentací nebo překlady do světových open-source projektů webové bezpečnosti (OWASP Juice Shop, Top 10, Cheat Sheets).',
     'OWASP Foundation','https://owasp.org/projects/juice-shop',
     'Online (open source)','Vývojáři, studenti a zájemci o bezpečnost','Zdarma (dobrovolnický open source)'),
)

def preview():
    lines=[f'Polygon Příležitosti — ověřený startovní katalog ({len(ITEMS)} programů a soutěží)\n']
    for idx,(_,kind,title,_,org,url,loc,elig,cost) in enumerate(ITEMS,1):
        lines.append(f'{idx}. {title} [{OPP_KINDS[kind]}]')
        lines.append(f'   Pořadatel: {org} | Místo: {loc} | Podmínky: {cost}')
        lines.append(f'   Pro koho: {elig} | Odkaz: {url}')
    return '\n'.join(lines)

def install(store,author,reviewer):
    """Atomic, idempotent owner-approved installation of verified starter opportunities."""
    author_s,reviewer_s=str(snowflake(author)),str(snowflake(reviewer))
    if author_s==reviewer_s:raise ValueError('Autor a schvalující musí být odlišní.')
    now=int(time.time())
    db=store.db
    try:
        db.execute('BEGIN IMMEDIATE')
        known={r[0]:r[1] for r in db.execute('SELECT slug,opportunity_id FROM opportunities_catalog WHERE pack=?',(PACK,))}
        inserted=0
        for slug,kind,title,body,org,url,loc,elig,cost in ITEMS:
            if slug in known:continue
            if kind not in OPP_KINDS:raise ValueError('Neplatný typ příležitosti.')
            u=public_link(url)
            existing=db.execute('SELECT id FROM opportunities WHERE url=? AND starts=0',(u,)).fetchone()
            if existing:
                db.execute('INSERT OR IGNORE INTO opportunities_catalog VALUES(?,?,?)',(PACK,slug,existing[0]))
                continue
            cur=db.execute("""INSERT INTO opportunities
              (author,kind,title,body,organizer,url,starts,deadline,created,status,reviewer,reviewed,note,location,eligibility,cost,ongoing)
              VALUES(?,?,?,?,?,?,0,0,?,'published',?,?,'Ověřený startovní katalog Polygonu',?,?,?,1)""",
              (author_s,kind,title,body,org,u,now,reviewer_s,now,loc,elig,cost))
            db.execute('INSERT INTO opportunities_catalog VALUES(?,?,?)',(PACK,slug,cur.lastrowid))
            inserted+=1
        db.commit()
        return inserted
    except Exception:
        db.rollback();raise
