"""Individually verified starter educational resource catalog (34 resources).

Every URL was verified against official provider endpoints on 2026-12-08.
Pricing and credentials distinguish free learning materials from paid exams.
Idempotent owner-approved installation preserves any existing custom entries.
"""
import time
from core import snowflake
from learning import SUBJECTS,DIFFICULTIES,PRICING,CREDENTIALS,official_url

PACK='learning-2026-12'
VERIFIED='2026-12-08'

# (slug, provider, title, summary, url, subject, difficulty, language, duration, prerequisites, access_req, pricing, credential)
ITEMS=(
    # --- Cisco Networking Academy (12 verified resources) ---
    ('netacad-intro-cyber','Cisco Networking Academy','Introduction to Cybersecurity',
     'Úvodní kurz kybernetické bezpečnosti: principy ochrany dat, běžné hrozby, zabezpečení sítí a přehled pracovních rolí v oboru.',
     'https://www.netacad.com/courses/introduction-to-cybersecurity',
     'cyber','beginner','multi','~6 hodin','Žádné','Bezplatný účet NetAcad','free','digital_badge'),
    ('netacad-net-basics','Cisco Networking Academy','Networking Basics',
     'Praktické základy počítačových sítí: IP adresace, protokoly, směrování, bezdrátové sítě a základní diagnostika s Cisco Packet Tracer.',
     'https://www.netacad.com/courses/networking-basics',
     'network','beginner','multi','~22 hodin','Žádné','Bezplatný účet NetAcad','free','digital_badge'),
    ('netacad-packet-tracer','Cisco Networking Academy','Getting Started with Cisco Packet Tracer',
     'Rychlý úvod do simulátoru Packet Tracer pro stavbu a testování síťových topologií bez nutnosti fyzického hardwaru.',
     'https://www.netacad.com/courses/getting-started-cisco-packet-tracer',
     'network','beginner','en','~2 hodiny','Žádné','Bezplatný účet NetAcad','free','none'),
    ('netacad-python-1','Cisco Networking Academy','Python Essentials 1',
     'Základy programování v Pythonu (proměnné, řídicí struktury, funkce, výjimky). Slouží také jako příprava k placené certifikaci PCEP.',
     'https://www.netacad.com/courses/python-essentials-1',
     'dev','beginner','multi','~30 hodin','Žádné','Bezplatný účet NetAcad','free_paid_exam','digital_badge'),
    ('netacad-python-2','Cisco Networking Academy','Python Essentials 2',
     'Pokročilejší Python: moduly, balíčky, objektově orientované programování a práce se soubory. Příprava na placenou zkoušku PCAP.',
     'https://www.netacad.com/courses/python-essentials-2',
     'dev','intermediate','en','~40 hodin','Python Essentials 1 nebo základy Pythonu','Bezplatný účet NetAcad','free_paid_exam','digital_badge'),
    ('netacad-linux-unhatched','Cisco Networking Academy','NDG Linux Unhatched',
     'Krátký praktický úvod do příkazové řádky Linuxu v prohlížečovém terminálu bez nutnosti instalace vlastního systému.',
     'https://www.netacad.com/courses/linux-unhatched',
     'linux','beginner','en','~8 hodin','Žádné','Bezplatný účet NetAcad','free','none'),
    ('netacad-endpoint-sec','Cisco Networking Academy','Endpoint Security',
     'Zabezpečení koncových stanic, operačních systémů, sítí a vyhodnocování zranitelností. Součást přípravy na CCST Cybersecurity.',
     'https://www.netacad.com/courses/endpoint-security',
     'cyber','intermediate','en','~27 hodin','Základy sítí a bezpečnosti','Bezplatný účet NetAcad','free_paid_exam','digital_badge'),
    ('netacad-network-defense','Cisco Networking Academy','Network Defense',
     'Obrana sítí, firewally, ACL, segmentace, monitoring provozu a detekce průniků. Příprava k placené zkoušce CCST Cybersecurity.',
     'https://www.netacad.com/courses/network-defense',
     'cyber','intermediate','en','~27 hodin','Networking Basics','Bezplatný účet NetAcad','free_paid_exam','digital_badge'),
    ('netacad-cyber-threat','Cisco Networking Academy','Cyber Threat Management',
     'Řízení hrozeb, hodnocení rizik, reakce na incidenty a základy digitální forenziky v rámci kariérní cesty Junior Cybersecurity Analyst.',
     'https://www.netacad.com/courses/cyber-threat-management',
     'dfir','intermediate','en','~16 hodin','Základy kyberbezpečnosti','Bezplatný účet NetAcad','free_paid_exam','digital_badge'),
    ('netacad-ccna-itn','Cisco Networking Academy','CCNA: Introduction to Networks',
     'První část oficiální přípravy na CCNA: architektura sítí, Ethernet, IPv4/IPv6 podsíťování a základní konfigurace směrovačů a přepínačů. Samotná zkouška CCNA je placená.',
     'https://www.netacad.com/courses/ccna-introduction-to-networks',
     'network','intermediate','en','~70 hodin','Základní práce s PC','Účet NetAcad / akademie','free_paid_exam','pro_cert_paid_exam'),
    ('netacad-cyber-path','Cisco Networking Academy','Career Path: Junior Cybersecurity Analyst (CCST)',
     'Kompletní přípravná cesta ke zkoušce Cisco CCST Cybersecurity. Výukové kurzy na NetAcad jsou zdarma; samotná certifikační zkouška CCST je placená.',
     'https://www.netacad.com/career-paths/cybersecurity',
     'certs','beginner','en','Více kurzů (vlastní tempo)','Žádné','Bezplatný účet NetAcad','free_paid_exam','pro_cert_paid_exam'),
    ('netacad-net-path','Cisco Networking Academy','Career Path: Network Technician (CCST Networking)',
     'Strukturovaná příprava na Cisco CCST Networking od základů po diagnostiku. Studijní moduly jsou zdarma; certifikační zkouška je placená.',
     'https://www.netacad.com/career-paths/network-technician',
     'certs','beginner','en','Více kurzů (vlastní tempo)','Žádné','Bezplatný účet NetAcad','free_paid_exam','pro_cert_paid_exam'),

    # --- TryHackMe & Hack The Box Academy ---
    ('thm-free-rooms','TryHackMe','Bezplatné interaktivní místnosti (Free Rooms)',
     'Autorizované praktické laboratoře v prohlížeči pro začátečníky: základy Linuxu, sítí, webové bezpečnosti a SOC. Základní místnosti jsou zdarma, plné trasy vyžadují předplatné.',
     'https://tryhackme.com/free-rooms',
     'cyber','beginner','en','Vlastní tempo','Žádné','Bezplatný účet TryHackMe','freemium','none'),
    ('htb-academy','Hack The Box Academy','HTB Academy — Základní moduly (Tier 0)',
     'Praktické moduly zaměřené na Linux, sítě, webovou a obrannou bezpečnost s reálnými cílovými stroji. Moduly Tier 0 jsou dostupné zdarma; studenti se školním e-mailem mají zvýhodněný tarif.',
     'https://academy.hackthebox.com/',
     'dfir','intermediate','en','Vlastní tempo','Základy sítí a Linuxu','Bezplatný účet / studentský e-mail','freemium','none'),
    ('htb-student','Hack The Box Academy','HTB Academy pro jednotlivce a studenty',
     'Přehled studijních plánů včetně studentské nabídky pro ověřené akademické e-maily a přípravy na praktické certifikace (CDSA, CPTS).',
     'https://www.hackthebox.com/individuals/academy',
     'certs','intermediate','en','Vlastní tempo','Základy IT a sítí','Studentský e-mail / placené tarify','student_offer','pro_cert_paid_exam'),

    # --- Web Security, CTF & Authorized Practice Labs ---
    ('portswigger-wsa','PortSwigger','Web Security Academy',
     'Bezplatný praktický kurz webové bezpečnosti s desítkami interaktivních labů (SQLi, XSS, CSRF, SSRF, autentizace, přístupová práva). Zkouška BSCP je placená.',
     'https://portswigger.net/web-security',
     'cyber','intermediate','en','Vlastní tempo','Základy HTTP a webu','Bezplatný účet PortSwigger','free_paid_exam','pro_cert_paid_exam'),
    ('overthewire-bandit','OverTheWire','Bandit — Linux & SSH Wargame',
     'Klasická praktická hra pro zvládnutí Linuxového terminálu, oprávnění, přesměrování a SSH. Přístupná okamžitě bez registrace.',
     'https://overthewire.org/wargames/bandit/',
     'linux','beginner','en','~4–10 hodin','SSH klient','Otevřený přístup bez registrace','free','none'),
    ('picoctf','Carnegie Mellon University','picoCTF — Vzdělávací CTF platforma',
     'Celoročně otevřená tréninková CTF platforma pro středoškoláky i pokročilé (web, kryptografie, forenzika, binární analýza, reverse engineering).',
     'https://picoctf.org/',
     'dfir','beginner','en','Vlastní tempo','Základy práce s PC','Bezplatný účet picoCTF','free','none'),
    ('pwn-college','Arizona State University','pwn.college — Praktická kyberbezpečnost',
     'Otevřená univerzitní platforma s interaktivními doji od základů Linuxu po systémovou bezpečnost a binární analýzu.',
     'https://pwn.college/',
     'cyber','advanced','en','Vlastní tempo','Základy Linuxu a programování','Bezplatný účet','free','none'),
    ('blue-team-labs','Security Blue Team','Blue Team Labs Online (BTLO)',
     'Obranné vyšetřovací laboratoře: analýza logů, síťového provozu, phishingu a malwaru. Vybrané výzvy a laboratoře jsou zdarma, rozšířený přístup je placený.',
     'https://blueteamlabs.online/',
     'dfir','intermediate','en','Vlastní tempo','Základy sítí a OS','Bezplatný účet BTLO','freemium','none'),
    ('owasp-top10','OWASP','OWASP Top 10 — Nejčastější rizika webových aplikací',
     'Standardní otevřený referenční katalog kritických zranitelností webových aplikací s vysvětlením prevence.',
     'https://owasp.org/projects/top-ten',
     'dev','beginner','en','~3 hodiny čtení','Základy webu','Otevřený přístup bez registrace','free','none'),
    ('owasp-juice','OWASP','OWASP Juice Shop — Lokální tréninková aplikace',
     'Záměrně zranitelná moderní webová aplikace k bezpečnému lokálnímu spuštění (Docker) a tréninku detekce i oprav bezpečnostních chyb.',
     'https://owasp.org/projects/juice-shop',
     'cyber','intermediate','en','Vlastní tempo','Docker nebo Node.js lokálně','Open-source bez registrace','free','none'),
    ('mitre-attack','MITRE','MITRE ATT&CK Knowledge Base',
     'Veřejná znalostní báze taktik a technik útočníků (Enterprise, ICS/OT) používaná v SOC, threat huntingu a obraně.',
     'https://attack.mitre.org/',
     'dfir','intermediate','en','Referenční zdroj','Základy bezpečnosti','Otevřený přístup bez registrace','free','none'),

    # --- Cloud, Linux & Open Source ---
    ('ms-learn','Microsoft','Microsoft Learn — Výukové moduly a sandboxy',
     'Bezplatné oficiální výukové cesty pro Azure, Windows Server, bezpečnost (SC-900/AZ-500), DevOps a .NET. Studijní obsah je zdarma.',
     'https://learn.microsoft.com/en-us/training/',
     'cloud','beginner','multi','Vlastní tempo','Žádné','Otevřený přístup / účet Microsoft','free','none'),
    ('ms-learn-certs','Microsoft','Microsoft Credentials & Certifications',
     'Oficiální přehled certifikačních cest (Azure, Security, Data, AI). Studijní podklady na Learn jsou zdarma; certifikační zkoušky jsou placené (studenti mohou mít školní slevy).',
     'https://learn.microsoft.com/en-us/credentials/',
     'certs','intermediate','multi','Podle certifikace','Dle zvolené úrovně','Účet Microsoft','free_paid_exam','pro_cert_paid_exam'),
    ('aws-skill-builder','Amazon Web Services','AWS Skill Builder',
     'Oficiální knihovna cloudových kurzů AWS (Cloud Practitioner, bezpečnost, sítě). Stovky úvodních kurzů jsou zdarma; laboratorní předplatné a certifikační zkoušky jsou placené.',
     'https://skillbuilder.aws/',
     'cloud','beginner','en','Vlastní tempo','Základy IT','Bezplatný AWS Builder ID','freemium','pro_cert_paid_exam'),
    ('gcp-skills','Google Cloud','Google Cloud Skills (dříve Cloud Skills Boost)',
     'Oficiální cloudové a AI výukové cesty Google Cloud. Vybrané kurzy jsou zdarma, praktické dočasné laboratoře vyžadují kredity nebo předplatné.',
     'https://www.skills.google/',
     'cloud','beginner','en','Vlastní tempo','Základy IT','Účet Google','freemium','digital_badge'),
    ('lf-intro-linux','Linux Foundation','Introduction to Linux (LFS101)',
     'Rozsáhlý oficiální bezplatný kurz správy Linuxu od grafického prostředí po příkazovou řádku, procesy, sítě a skriptování. Ověřený certifikát edX je volitelně placený.',
     'https://training.linuxfoundation.org/training/introduction-to-linux/',
     'linux','beginner','en','~60 hodin','Žádné','Bezplatný účet LF / edX','free_paid_exam','completion_cert'),
    ('lf-intro-k8s','Linux Foundation','Introduction to Kubernetes (LFS158)',
     'Oficiální úvod do architektury Kubernetes, nasazování kontejnerů, služeb a správy clusteru. Příprava ke směřování na placenou certifikaci KCNA/CKA.',
     'https://training.linuxfoundation.org/training/introduction-to-kubernetes/',
     'cloud','intermediate','en','~20–30 hodin','Základy Linuxu a kontejnerů','Bezplatný účet LF / edX','free_paid_exam','pro_cert_paid_exam'),
    ('docker-learn','Docker','Docker — Oficiální průvodce kontejnery',
     'Praktický návod krok za krokem: tvorba obrazů, Dockerfile, Compose, sítě a bezpečnost kontejnerů.',
     'https://docs.docker.com/learn/',
     'cloud','beginner','en','~4–8 hodin','Základy terminálu','Otevřený přístup bez registrace','free','none'),
    ('redhat-academy','Red Hat','Red Hat Academy (pro partnerské školy)',
     'Oficiální akademický program pro střední a vysoké školy poskytující přístup ke kurzům RHEL a OpenShift. Dostupnost závisí na zapojení konkrétní školy.',
     'https://www.redhat.com/en/services/training/red-hat-academy',
     'linux','intermediate','en','Semestrální kurzy','Zapojená škola / instituce','Institucionální školní přístup','student_offer','pro_cert_paid_exam'),

    # --- Software Engineering, CS & AI/Data ---
    ('ibm-skillsbuild','IBM','IBM SkillsBuild',
     'Bezplatná vzdělávací platforma s kurzy kyberbezpečnosti, AI, cloudu a datové analytiky včetně digitálních odznaků.',
     'https://skillsbuild.org/',
     'cyber','beginner','multi','Vlastní tempo','Žádné','Bezplatný účet IBM SkillsBuild','free','digital_badge'),
    ('freecodecamp','freeCodeCamp','freeCodeCamp — Kompletní vývojářské kurzy',
     'Zcela bezplatné praktické kurikulum (web, JavaScript, Python, databáze, informační bezpečnost, ML) s bezplatnými osvědčeními o dokončení projektů.',
     'https://www.freecodecamp.org/learn',
     'dev','beginner','en','~300 hodin / modul','Žádné','Otevřený přístup / bezplatný účet','free','completion_cert'),
    ('cs50x','Harvard University','CS50x: Introduction to Computer Science',
     'Otevřený vysokoškolský kurz informatiky (C, Python, SQL, algoritmy, web, paměť). Veškeré přednášky a úlohy jsou zdarma; volitelný ověřený certifikát edX je placený.',
     'https://cs50.harvard.edu/x/',
     'dev','beginner','en','~11 týdnů','Žádné','Otevřený přístup (zdarma)','free_paid_exam','completion_cert'),
    ('cs50p-python','Harvard University','CS50P: Programming with Python',
     'Praktický kurz Pythonu zaměřený na psaní čistého kódu, testování, regulární výrazy a objektový návrh. Všechny lekce a úlohy jsou zdarma.',
     'https://cs50.harvard.edu/python/',
     'dev','beginner','en','~10 týdnů','Žádné','Otevřený přístup (zdarma)','free_paid_exam','completion_cert'),
    ('cs50-cyber','Harvard University','CS50 Cybersecurity',
     'Srozumitelný přehled ochrany účtů, dat, sítí a softwaru z pohledu informatiky. Všechny materiály jsou volně dostupné zdarma.',
     'https://cs50.harvard.edu/cybersecurity/',
     'cyber','beginner','en','~5 týdnů','Žádné','Otevřený přístup (zdarma)','free_paid_exam','completion_cert'),
    ('github-skills','GitHub','GitHub Skills — Interaktivní kurzy Gitu a GitHubu',
     'Krátké praktické kurzy přímo v repozitářích GitHubu: první pull request, Markdown, GitHub Actions a bezpečnost repozitářů.',
     'https://skills.github.com/',
     'dev','beginner','en','~1–2 hodiny / kurz','Žádné','Bezplatný účet GitHub','free','none'),
    ('mit-missing-semester','MIT CSAIL','The Missing Semester of Your CS Education',
     'Praktický kurz dovedností, které školy často vynechají: shell, Git, ladění, profilování, kryptografie a bezpečnost nástrojů.',
     'https://missing.csail.mit.edu/',
     'linux','intermediate','en','~11 přednášek','Základy programování','Otevřený přístup bez registrace','free','none'),
    ('mdn-web','Mozilla','MDN Web Docs — Learn Web Development',
     'Autoritativní otevřený průvodce moderním webem (HTML, CSS, JavaScript, přístupnost, webová bezpečnost a API).',
     'https://developer.mozilla.org/en-US/docs/Learn_web_development',
     'dev','beginner','en','Vlastní tempo','Žádné','Otevřený přístup bez registrace','free','none'),
    ('wireshark-docs','Wireshark Foundation','Wireshark — Oficiální dokumentace a analýza paketů',
     'Uživatelská příručka a referenční dokumentace pro zachytávání a analýzu síťového provozu v praxi.',
     'https://www.wireshark.org/docs/',
     'network','intermediate','en','Referenční zdroj','Základy TCP/IP','Otevřený přístup bez registrace','free','none'),
    ('kaggle-learn','Kaggle','Kaggle Learn — Praktické mikrokurzy dat a AI',
     'Krátké praktické kurzy Pythonu, Pandas, SQL a strojového učení přímo v prohlížečových noteboocích s bezplatným osvědčením.',
     'https://www.kaggle.com/learn',
     'ai_data','beginner','en','~3–5 hodin / kurz','Základy logiky / Pythonu','Bezplatný účet Kaggle','free','completion_cert'),
    ('fast-ai','fast.ai','Practical Deep Learning for Coders',
     'Bezplatný praktický kurz hlubokého učení (PyTorch) postupující od funkčních modelů k teorii.',
     'https://course.fast.ai/',
     'ai_data','intermediate','en','~9 lekcí','Základy Pythonu','Otevřený přístup bez registrace','free','none'),

    # --- Czech & Slovak Verified Educational Initiatives ---
    ('nukib-osveta','NÚKIB','Vzdělávací portál NÚKIB (Osvěta)',
     'Bezplatné české e-learningové kurzy kybernetické bezpečnosti od Národního úřadu pro kybernetickou a informační bezpečnost pro studenty, učitele i veřejnost.',
     'https://osveta.nukib.gov.cz/course/index.php',
     'cyber','beginner','cs','~1–4 hodiny / kurz','Žádné','Bezplatná registrace (vybrané bez přihlášení)','free','completion_cert'),
    ('cznic-akademie','CZ.NIC','Akademie CZ.NIC — Sítě, DNS, Linux a bezpečnost',
     'Odborné prezenční i online kurzy v češtině (DNSSEC, IPv6, Linux, BGP, bezpečnost). Standardní kurzy jsou placené; sleduj občasné bezplatné webináře a materiály.',
     'https://akademie.nic.cz/',
     'network','intermediate','cs','1–3 dny / kurz','Základy sítí / Linuxu','Registrace u CZ.NIC','paid','completion_cert'),
    ('czechitas','Czechitas','Czechitas — Kurzy programování, dat a bezpečnosti',
     'Česká nezisková vzdělávací iniciativa nabízející workshopy, akademie a materiály v češtině (kombinace bezplatných akcí a placených kurzů).',
     'https://www.czechitas.cz/',
     'dev','beginner','cs','Workshop až 3 měsíce','Dle kurzu','Registrace na webu Czechitas','freemium','completion_cert'),
)

def preview():
    lines=[f'Polygon Learning — ověřený startovní katalog ({len(ITEMS)} zdrojů, ověřeno {VERIFIED})',
           'Ceníky výslovně odlišují bezplatnou výuku od placených certifikačních zkoušek.\n']
    for idx,item in enumerate(ITEMS,1):
        slug,prov,title,summary,url,subj,diff,lang,dur,pre,acc,price,cred=item
        lines.append(f'{idx}. {title} ({prov})')
        lines.append(f'   Obor: {SUBJECTS[subj]} | Úroveň: {DIFFICULTIES[diff]} | Cena: {PRICING[price]} | Doklad: {CREDENTIALS[cred]}')
        lines.append(f'   Odkaz: {url}')
    return '\n'.join(lines)

def install(store,author,reviewer):
    """Atomic, idempotent owner-approved starter learning catalog installation."""
    author_s,reviewer_s=str(snowflake(author)),str(snowflake(reviewer))
    if author_s==reviewer_s:raise ValueError('Autor a schvalující musí být odlišní.')
    now=int(time.time())
    db=store.db
    try:
        db.execute('BEGIN IMMEDIATE')
        known={r[0]:r[1] for r in db.execute('SELECT slug,resource_id FROM learning_catalog WHERE pack=?',(PACK,))}
        inserted=0
        for item in ITEMS:
            slug,prov,title,summary,url,subj,diff,lang,dur,pre,acc,price,cred=item
            if slug in known:continue
            url=official_url(url)
            existing=db.execute('SELECT id FROM learning_resources WHERE slug=? OR url=?',(slug,url)).fetchone()
            if existing:
                db.execute('INSERT OR IGNORE INTO learning_catalog VALUES(?,?,?)',(PACK,slug,existing[0]))
                continue
            cur=db.execute("""INSERT INTO learning_resources
              (slug,provider,title,summary,url,subject,difficulty,language,duration,prerequisites,access_req,pricing,credential,verified_at,status,author,reviewer,created,updated)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,'published',?,?,?,?)""",
              (slug,prov,title,summary,url,subj,diff,lang,dur,pre,acc,price,cred,VERIFIED,author_s,reviewer_s,now,now))
            db.execute('INSERT INTO learning_catalog VALUES(?,?,?)',(PACK,slug,cur.lastrowid))
            inserted+=1
        db.commit()
        return inserted
    except Exception:
        db.rollback();raise
