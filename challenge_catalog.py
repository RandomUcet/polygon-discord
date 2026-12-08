"""Versioned, offline-first educational catalog; no external lab dependency."""
import time
from core import snowflake
from challenges import clean,PATHS,TOPICS,LEVELS

PACK='foundation-2026-01'
SCOPE='Pouze vlastní počítač nebo izolovaný lokální sandbox a uvedená fiktivní data. Bez přístupu k cizím systémům.'
# slug, path, topic, level, prerequisite, title, task, rubric
ITEMS=(
 ('asset-map','cyber_basics','other','beginner',None,'Inventura malé laboratoře',
  'Fiktivní laboratoř má notebook, router, NAS, zálohovací disk a účet správce. Sestav inventuru: u každé položky uveď vlastníka, účel, hodnotu dat, hrozbu a jedno opatření. Vyber dvě největší rizika a zdůvodni pořadí.',
  'Pět položek s požadovanými údaji; dvě odůvodněná rizika; opatření odpovídají hrozbám.'),
 ('phishing-triage','cyber_basics','other','beginner','asset-map','Podezřelá zpráva v helpdesku',
  'Fiktivní zpráva: Od: IT servis <servis@example.invalid>. Předmět: Účet vyprší dnes. Text: Přihlas se do 15 minut přes https://login.example.invalid a potvrď kód MFA. Napiš analýzu čtyř varovných znaků, bezpečné ověření a reakci při podezření na kompromitaci. Odkaz neotvírej.',
  'Čtyři znaky s vysvětlením; nezávislé ověření; bezpečná reakce včetně hlášení a zabezpečení účtu.'),
 ('restore-plan','cyber_basics','systems','intermediate','phishing-triage','Obnova po ztrátě dat',
  'Fiktivní tým má denní zálohu ve 02:00 a týdenní offline kopii. V úterý v 15:00 se poškodí pracovní disk; poslední ověřená záloha je úterní. Navrhni postup obnovy, spočítej maximální ztrátu práce a popiš ověření integrity a návrat do provozu.',
  'Správně vyčíslené časové okno 13 h; oddělená obnova, kontrola integrity a test použitelnosti.'),
 ('subnet','net_ops','net','beginner',None,'Adresní plán /24',
  'Rozděl dokumentační síť 192.0.2.0/24 na čtyři stejně velké podsítě. U každé uveď CIDR, síťovou adresu, rozsah použitelných adres a broadcast. Vysvětli, proč první a poslední adresa nejsou běžně přiřazeny hostům.',
  'Čtyři /26, správné hranice, rozsahy a broadcast; vysvětlení rezervovaných adres.'),
 ('dns','net_ops','net','intermediate','subnet','DNS: najdi chybu v záznamech',
  'Fiktivní zóna example.invalid obsahuje app A 192.0.2.10, www CNAME app.example.invalid., mail A 192.0.2.20 a MX 10 mx.example.invalid. Uživatelé otevřou web, pošta selhává. Bez síťových dotazů popiš tok DNS pro web a poštu, identifikuj chybějící záznam a navrhni opravu i ověření.',
  'Správné rozlišení A/CNAME/MX; chybí adresa cíle MX; konzistentní oprava a ověření.'),
 ('permissions','net_ops','systems','intermediate','dns','Linux: přístup k týmovému souboru',
  'Lokální fiktivní výpis: -rw-r----- 1 alice research 120 report.txt. Bob je člen research, Carol nikoli. Urči jejich práva. Navrhni minimální oprávnění pro společné čtení a zápis skupiny, bez přístupu ostatních. Vysvětli rozdíl mezi vlastníkem a skupinou.',
  'Správný výklad 640, Bob čte, Carol nemá přístup; 660 pro požadavek; žádné zbytečné oprávnění.'),
 ('timeline','dfir_lab','dfir','beginner',None,'Časová osa incidentu',
  'Fiktivní UTC log: 09:00 login_failed user=alex; 09:02 login_failed user=alex; 09:04 login_success user=alex; 09:06 password_changed user=alex; 09:11 logout user=alex. Sestav časovou osu, odděl fakta od hypotéz a popiš tři doplňující zdroje, které by pomohly posoudit incident.',
  'Pět událostí ve správném pořadí; nejméně dvě hypotézy bez falešné jistoty; tři relevantní zdroje.'),
 ('hashes','dfir_lab','dfir','intermediate','timeline','Integrita důkazního souboru',
  'Vytvoř vlastní soubor s textem POLYGON-LAB a spočítej SHA-256 lokálním nástrojem. Vytvoř kopii, ověř shodu, potom změň pouze kopii a ověř rozdíl. Odevzdej postup, tři kontrolní součty a vysvětlení, co hash dokazuje a co nedokazuje.',
  'Reprodukovatelný postup, shoda originálu a kopie před změnou, odlišný hash po změně; správné omezení důkazní hodnoty.'),
 ('incident-report','dfir_lab','dfir','advanced','hashes','Incident report bez domněnek',
  'Fiktivní incident: 10:00 upozornění na neobvyklé přihlášení; 10:05 správce potvrzuje, že nebyl na pracovišti; 10:10 účet pozastaven; 10:20 logy exportovány; 11:00 dosud nebyl nalezen důkaz úniku dat. Napiš stručnou zprávu pro vedení: dopad, jistota, opatření, zbývající otázky a plán následné kontroly.',
  'Oddělení doložených faktů, hypotéz a neznámých údajů; žádné tvrzení o prokázaném úniku; konkrétní další kroky.'),
 ('input','dev_sec','dev','beginner',None,'Validace vstupů',
  'Navrhni funkci, která přijímá celé číslo 1–100 a odmítá ostatní vstupy včetně prázdného textu, desetinného čísla a hodnot mimo rozsah. Napiš pseudokód nebo vlastní lokální implementaci a alespoň šest testovacích případů s očekávanými výsledky.',
  'Jednoznačný kontrakt a validace typu i rozsahu; nejméně šest případů včetně hranic a neplatných hodnot.'),
 ('secrets','dev_sec','dev','intermediate','input','Tajné údaje mimo repozitář',
  'Fiktivní konfigurace obsahuje API_TOKEN=DEMO_NOT_A_SECRET a je omylem verzována. Navrhni bezpečnou konfiguraci pro lokální vývoj a CI, soubor příkladové konfigurace bez skutečných údajů a reakci při skutečném úniku. Nepoužívej žádný reálný klíč.',
  'Oddělení tajemství od kódu; bezpečný příklad konfigurace; rotace skutečného uniklého klíče a kontrola historie.'),
 ('review','dev_sec','web','advanced','secrets','Bezpečnostní review návrhu API',
  'Fiktivní API GET /reports/{id} vrací záznam jen podle čísla, i když uživatel není vlastníkem. Návrh DELETE /reports/{id} kontroluje pouze přihlášení. Popiš očekávané autorizační kontroly, model oprávnění a šest pozitivních/negativních testů. Nezkoušej žádný živý endpoint.',
  'Kontrola oprávnění ke konkrétnímu objektu a akci; bezpečné chyby; šest testů pokrývá vlastnictví, role a neautorizované požadavky.'),
)

# Each case has a concrete evidence set, expected deliverable and review criteria.
CASE_PACK='case-studies-2026-01'
CASE_ITEMS=(
 ('risk-treatment','cyber_basics','other','advanced','restore-plan','Projekt: bezpečnost malé organizace',
  'Fiktivní organizace má 24 zaměstnanců, 12 notebooků a NAS. VPN používá jen heslo, 4 notebooky nemají aktualizace 45 dní, záloha je na NAS a poslední ověřená obnova proběhla před 180 dny. Rozpočet: 30 000 Kč. Nabídky: MFA 8 000 Kč, správa aktualizací 12 000 Kč, oddělené zálohy 15 000 Kč, školení 5 000 Kč. Sestav prioritní plán v rozpočtu, uveď součet, zbytková rizika a měřitelné podmínky úspěchu. Max. 1800 znaků.',
  'Rozpočet nepřekročen a správně sečten; prioritizace podložena daty; zbytková rizika explicitní; konkrétní kontrola MFA, aktualizací nebo obnovy. Alternativní zdůvodněné plány přijatelné.'),
 ('continuity','cyber_basics','systems','advanced','risk-treatment','Projekt: plán kontinuity provozu',
  'Fiktivní systém evidence musí fungovat v pracovní dny. Tolerance ztráty dat 2 h, tolerance výpadku 4 h. Záloha vzniká každé 4 h; poslední ověřená obnova databáze trvá 3 h, kontrola aplikace 90 min. Vyhodnoť RPO/RTO proti požadavkům. Navrhni úpravu intervalu záloh, obnovy a testů; sestav stručný postup při výpadku a podmínku návratu do provozu.',
  'Odhaleny oba nesoulady: 4 h vs 2 h a 4,5 h vs 4 h. Návrh splňuje limity nebo doloží omezení; kontrola integrity, rozhodovací bod a ověřitelný test obnovy.'),
 ('network-design','net_ops','net','advanced','permissions','Projekt: síť pro technologickou učebnu',
  'Použij pouze dokumentační síť 198.51.100.0/24. Navrhni nepřekrývající se podsítě pro 50 studentů, 25 zařízení laboratoře, 12 správců a 6 serverů. Počítej s jednou adresou brány v každé síti. Uveď CIDR, bránu, použitelné rozsahy a rezervu. Navrhni pravidla oddělení sítí s výchozím zákazem, přístupem k výukové službě a administrací jen ze správcovské sítě. Bez živých síťových změn.',
  'Platný VLSM, nejméně /26, /27, /28 a /28 pro skupiny v uvedeném pořadí při započtení brány; žádné překryvy; správná kapacita a rozumná segmentace, výchozí zákaz a ověřitelné kontroly.'),
 ('outage','net_ops','systems','advanced','network-design','Případ: přerušená dostupnost služby',
  'Fiktivní záznamy: 08:55 nasazení konfigurace; 09:00 monitor A hlásí HTTP 503; monitor B potvrzuje dostupnost DNS; 09:01 aplikace: database connection timeout; 09:02 databáze: CPU 12 %, disk 43 %, spojení od aplikace nezaznamenána; 09:03 firewall: zamítnuté spojení app → db:5432. Navrhni postup ověření, nejmenší bezpečnou nápravu, rollback a kontrolu po opravě. Nepracuj s reálnou sítí.',
  'Korelace konfigurace, timeoutu a firewallu; oddělené hypotézy od zjištění; omezená náprava konkrétního povoleného toku, rollback a kontrola dostupnosti i neoprávněných toků.'),
 ('correlation','dfir_lab','dfir','advanced','incident-report','Případ: korelace bezpečnostních událostí',
  'Fiktivní logy: VPN 12:01 UTC login_success account=lab-a; aplikace 13:03 CET export_started account=lab-a; úložiště 12:04 UTC read 12 files; VPN 12:05 UTC logout; aplikace 13:06 CET export_failed. Všechny časy jsou z ledna a CET = UTC+1. Přepočítej časovou osu, popiš dvě možné interpretace, co nelze doložit, a jaké důkazy bys bezpečně zajistil. Odevzdej stručný incident report.',
  'Správná časová osa 12:01, 12:03, 12:04, 12:05, 12:06 UTC; žádné neodůvodněné potvrzení úniku; alternativní hypotézy; konkrétní důkazní zdroje, integrita a omezení osobních údajů.'),
 ('evidence-plan','dfir_lab','dfir','advanced','correlation','Projekt: předání digitálních důkazů',
  'Tým obdržel tři fiktivní soubory: auth.log (2 MiB), access.csv (8 MiB), config.txt (4 KiB). První pracovník vytvořil kopie, ale nezapsal čas ani kontrolní součty. Druhý pracovník potřebuje provést analýzu. Navrhni evidenci předání, bezpečné oddělení originálů a pracovních kopií, postup ověření integrity a způsob zaznamenání dřívější mezery v evidenci. Vytvoř ukázkový anonymní záznam s jasně označenými zástupnými hodnotami.',
  'Zachovány originály; ověření hashů a dokumentace aktuálního stavu; minulá mezera přiznána bez vymyšlených časů/hashů; evidován účel, předávající, příjemce a kontrola přístupu.'),
 ('release-review','dev_sec','dev','advanced','review','Projekt: bezpečné vydání aplikace',
  'Fiktivní release obsahuje změnu přístupových práv, databázovou migraci a novou závislost. CI: 42 unit testů PASS, 3 integrační testy FAIL, chybí test migrace ze staré databáze; bezpečnostní kontrola našla závislost se známou opravou. Navrhni rozhodnutí o vydání, podmínky GO/NO-GO, bezpečnou migraci, rollback a kontrolu po nasazení. Rozliš blokující nedostatky od odložitelných.',
  'NO-GO zdůvodněno relevantními nedostatky; oprava a ověření závislosti; test autorizace, migrace a obnovy; konkrétní rollback a měřitelné podmínky vydání.'),
 ('design-review','dev_sec','web','advanced','release-review','Projekt: návrh bezpečného týmového úložiště',
  'Fiktivní aplikace má role student, mentor a správce. Student smí vidět vlastní odevzdání, mentor jen přidělená, správce spravuje přidělení; veřejný katalog nesmí obsahovat řešení. Navrhni matici oprávnění pro čtení, zápis, hodnocení a přidělení; popiš ochranu souborů, záznam změn bez obsahu řešení a 8 testů povolených i zakázaných akcí. Vše jako návrh, bez živých endpointů.',
  'Explicitní matice a kontrola vlastnictví/přidělení pro každý objekt; nejmenší oprávnění, ochrana souborů a audit bez citlivého obsahu; minimálně osm konkrétních testů včetně nepovoleného přístupu mezi členy.'),
)
PACKS={PACK:ITEMS,CASE_PACK:CASE_ITEMS}

def pack_items(pack):
    if pack not in PACKS:raise ValueError('Neznámý vzdělávací balíček.')
    return PACKS[pack]

def preview(pack=PACK):
    return '\n\n'.join(f"{n}. {r[5]} | {PATHS[r[1]][0]} | {LEVELS[r[3]]}\nZadání: {r[6]}\nProstředí: {SCOPE}\nHodnocení: {r[7]}\nPrerekvizita: {r[4] or 'žádná'}" for n,r in enumerate(pack_items(pack),1))

def initialize(db):
    db.execute('CREATE TABLE IF NOT EXISTS challenge_catalog (pack TEXT NOT NULL, slug TEXT NOT NULL, challenge INTEGER NOT NULL UNIQUE REFERENCES challenges(id), PRIMARY KEY(pack,slug))')
    db.commit()

def install(store,author,reviewer,pack=PACK):
    """Atomic owner-approved catalog; keep prior records, including retired ones."""
    author,reviewer=str(snowflake(author)),str(snowflake(reviewer))
    if author==reviewer:raise ValueError('Autor a schvalující musí být odlišní.')
    items=pack_items(pack)
    db=store.db
    try:
        db.execute('BEGIN IMMEDIATE')
        known={r[0]:r[1] for r in db.execute('SELECT slug,challenge FROM challenge_catalog WHERE pack=?',(pack,))}
        if known:
            if set(known)!={r[0] for r in items}:raise ValueError('Neúplný katalog; nejprve ověř jeho stav.')
            db.commit();return 0
        previous={}
        if pack==CASE_PACK:
            previous={r[0]:r[1] for r in db.execute('SELECT slug,challenge FROM challenge_catalog WHERE pack=?',(PACK,))}
            if set(previous)!={r[0] for r in ITEMS}:raise ValueError('Nejprve schval základní balíček výzev.')
        for slug,path,topic,level,pre,title,task,rubric in items:
            if path not in PATHS or topic not in TOPICS or level not in LEVELS or slug in known or (pre and pre not in known and pre not in previous):raise ValueError('Neplatná struktura katalogu.')
            prerequisite=known.get(pre,previous.get(pre))
            if prerequisite is not None and store.get(prerequisite)['status']!='open':raise ValueError('Předchozí výzva není otevřená.')
            fields=(clean(title,100,3),clean(task,1800,20),clean(SCOPE,500,10),clean(rubric,1000,10))
            cur=db.execute("INSERT INTO challenges(author,reviewer,title,task,scope,rubric,topic,level,status,note,created,prerequisite,path,revision) VALUES(?,?,?,?,?,?,?,?,'open',?,?,?, ?,1)",(author,reviewer,*fields,topic,level,'Vlastník schválil distribuovaný vzdělávací katalog '+pack,int(time.time()),prerequisite,path))
            known[slug]=cur.lastrowid
            db.execute('INSERT INTO challenge_catalog VALUES(?,?,?)',(pack,slug,cur.lastrowid))
        db.commit();return len(items)
    except Exception:db.rollback();raise
