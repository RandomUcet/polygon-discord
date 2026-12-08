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

def preview():
    return '\n\n'.join(f"{n}. {r[5]} | {PATHS[r[1]][0]} | {LEVELS[r[3]]}\nZadání: {r[6]}\nProstředí: {SCOPE}\nHodnocení: {r[7]}\nPrerekvizita: {r[4] or 'žádná'}" for n,r in enumerate(ITEMS,1))

def initialize(db):
    db.execute('CREATE TABLE IF NOT EXISTS challenge_catalog (pack TEXT NOT NULL, slug TEXT NOT NULL, challenge INTEGER NOT NULL UNIQUE REFERENCES challenges(id), PRIMARY KEY(pack,slug))')
    db.commit()

def install(store,author,reviewer):
    """Atomic owner-approved catalog; keep prior records, including retired ones."""
    author,reviewer=str(snowflake(author)),str(snowflake(reviewer))
    if author==reviewer:raise ValueError('Autor a schvalující musí být odlišní.')
    db=store.db
    try:
        db.execute('BEGIN IMMEDIATE')
        known={r[0]:r[1] for r in db.execute('SELECT slug,challenge FROM challenge_catalog WHERE pack=?',(PACK,))}
        if known:
            if set(known)!={r[0] for r in ITEMS}:raise ValueError('Neúplný katalog; nejprve ověř jeho stav.')
            db.commit();return 0
        for slug,path,topic,level,pre,title,task,rubric in ITEMS:
            if path not in PATHS or topic not in TOPICS or level not in LEVELS or slug in known or (pre and pre not in known):raise ValueError('Neplatná struktura katalogu.')
            fields=(clean(title,100,3),clean(task,1800,20),clean(SCOPE,500,10),clean(rubric,1000,10))
            cur=db.execute("INSERT INTO challenges(author,reviewer,title,task,scope,rubric,topic,level,status,note,created,prerequisite,path,revision) VALUES(?,?,?,?,?,?,?,?,'open',?,?,?, ?,1)",(author,reviewer,*fields,topic,level,'Vlastník schválil distribuovaný vzdělávací katalog '+PACK,int(time.time()),known.get(pre),path))
            known[slug]=cur.lastrowid
            db.execute('INSERT INTO challenge_catalog VALUES(?,?,?)',(PACK,slug,cur.lastrowid))
        db.commit();return len(ITEMS)
    except Exception:db.rollback();raise
