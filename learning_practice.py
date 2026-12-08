"""Self-contained formative practice. Scores never award challenge points."""
import sqlite3,time
from core import snowflake
from challenges import PATHS

# prompt, choices, correct index, explanatory feedback
QUESTIONS={
 'cyber_basics':(
 ('Která akce nejlépe ověří podezřelou žádost o přihlášení?',('Otevřít odkaz ze zprávy','Kontaktovat IT přes známý nezávislý kontakt','Přeposlat zprávu všem'),1,'Nezávislý známý kontakt ověřuje původ žádosti, aniž bys používal podezřelý odkaz.'),
 ('K čemu slouží offline záloha?',('Zvyšuje rychlost sítě','Nahrazuje přihlašovací heslo','Omezuje riziko současného poškození originálu a zálohy'),2,'Oddělená kopie snižuje riziko společné ztráty. Obnovu je stále třeba pravidelně testovat.'),
 ('Které opatření nejlépe omezuje dopad odcizeného hesla?',('Unikátní heslo a vícefaktorové ověření','Sdílení účtu s kolegou','Zkrácení hesla'),0,'Unikátní heslo omezuje opakované zneužití a MFA přidává další ověřovací faktor.')),
 'net_ops':(
 ('Kolik adres celkem obsahuje IPv4 podsíť /26?',('32','64','128'),1,'Zůstává šest bitů hostitelské části: 2⁶ = 64 adres, obvykle 62 pro hosty.'),
 ('Který záznam DNS určuje poštovní server domény?',('A','TXT','MX'),2,'MX určuje poštovní server a jeho prioritu. Cílové jméno musí být přeložitelné na adresu.'),
 ('Co znamená skupinová část oprávnění 640?',('Pouze čtení','Čtení a zápis','Žádný přístup'),0,'4 značí čtení, 2 zápis a 1 spuštění. Skupina má hodnotu 4.')),
 'dfir_lab':(
 ('Dva soubory mají stejný SHA-256. Co lze rozumně tvrdit?',('Mají stejného autora','S vysokou jistotou mají stejný obsah','Byly vytvořeny ve stejný čas'),1,'Hash ověřuje integritu obsahu, nikoli jeho autora nebo čas vytvoření.'),
 ('V logu je přihlášení a změna hesla. Co je doložené?',('Útočník určitě ukradl data','Účet je bezpečný','Zaznamenané události, nikoli identita skutečného aktéra'),2,'Log je zdroj důkazů, nikoli automatické potvrzení identity nebo motivu.'),
 ('Proč převádět časové údaje do společné časové zóny?',('Aby se daly spolehlivě porovnat události','Aby se odstranily původní logy','Aby všechny události měly stejný čas'),0,'Jednotný čas usnadňuje korelaci; původní časové údaje zachovej.')),
 'dev_sec':(
 ('Kde má být skutečný API token?',('Ve veřejném repozitáři','V bezpečném úložišti tajných údajů','V příkladovém konfiguračním souboru'),1,'Tajné údaje odděl od zdrojového kódu; příklad konfigurace obsahuje jen zástupné hodnoty.'),
 ('Přihlášený uživatel požaduje cizí záznam. Co musí API ověřit?',('Pouze platnost čísla záznamu','Pouze přihlášení','Oprávnění uživatele ke konkrétnímu objektu a akci'),2,'Autentizace určuje identitu; autorizace rozhoduje, co tato identita smí dělat.'),
 ('Které hodnoty testují hranice povoleného rozsahu 1–100?',('0, 1, 100, 101','40, 50, 60','10, 20, 30'),0,'Hraniční testy zahrnují obě hranice a hodnoty bezprostředně mimo povolený rozsah.')),
}

HINTS={
 'risk-treatment':'Nejprve rozhodni, které doložené riziko má největší dopad. Sečti ceny a nezapomeň na rizika odložených opatření.',
 'continuity':'RPO měří ztrátu změn, RTO čas návratu do provozu. Sečti obnovu i ověření aplikace.',
 'network-design':'Začni největší skupinou a započítej adresu brány. Zkontroluj nepřekrývající se hranice bloků.',
 'outage':'Odděl dostupnost názvu, aplikace a databáze. Propoj čas změny s konkrétním zamítnutým tokem.',
 'correlation':'Nejprve převáděj CET na UTC. Zahájený export není důkaz dokončeného exportu.',
 'evidence-plan':'Neznámé údaje označ jako neznámé. Zajisti současný stav a dokumentuj mezeru v evidenci.',
 'release-review':'Rozhoduj podle ověřitelných podmínek vydání, ne podle samotného počtu zelených testů.',
 'design-review':'Pro každý objekt a každou akci urči, kdo smí provést operaci a na základě jakého vztahu k objektu.',
 'asset-map':'Rozliš aktivum, hrozbu a opatření. Začni daty, která by bylo nejtěžší obnovit.',
 'phishing-triage':'Zaměř se na tlak na čas, způsob ověření odesílatele a žádost o druhý faktor.',
 'restore-plan':'Urči poslední použitelnou kopii před incidentem a spočítej čas mezi oběma událostmi.',
 'subnet':'Počet podsítí odvoď z počtu vypůjčených bitů; hranice získáš z velikosti bloku.',
 'dns':'Sleduj zvlášť překlad názvu webu a název cíle, na který odkazuje poštovní záznam.',
 'permissions':'Čti tři trojice oprávnění zvlášť. Zápis ve skupině nesmí otevřít přístup ostatním.',
 'timeline':'Seřaď zaznamenané události; u každé rozliš, co log říká a co si zatím jen domýšlíš.',
 'hashes':'Pracuj s kopií a zaznamenej kontrolní součet před změnou i po ní.',
 'incident-report':'Vedení potřebuje doložený dopad, aktuální opatření a nevyřešené otázky, nikoli jistotu za každou cenu.',
 'input':'Testuj i hodnoty bezprostředně pod a nad oběma hranicemi.',
 'secrets':'Odděl vzor konfigurace od skutečného tajemství. Mysli i na historii repozitáře.',
 'review':'Přihlášení samo o sobě neznamená právo číst nebo měnit konkrétní objekt.',
}

def hint(store,cid):
    row=store.db.execute("SELECT slug FROM challenge_catalog WHERE challenge=?",(cid,)).fetchone() if store.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='challenge_catalog'").fetchone() else None
    return HINTS.get(row[0]) if row else None

def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS learning_practice(
      member TEXT NOT NULL,path TEXT NOT NULL,best INTEGER NOT NULL,
      sessions INTEGER NOT NULL,updated INTEGER NOT NULL,PRIMARY KEY(member,path))""")
    db.commit()

def record(store,member,path,answers):
    member=str(snowflake(member))
    if path not in QUESTIONS or len(answers)!=len(QUESTIONS[path]) or any(type(a) is not int or not 0<=a<3 for a in answers):raise ValueError('Neplatný výsledek procvičování.')
    score=sum(a==q[2] for a,q in zip(answers,QUESTIONS[path]))
    with store.db:
        store.db.execute("""INSERT INTO learning_practice VALUES(?,?,?,1,?)
           ON CONFLICT(member,path) DO UPDATE SET best=MAX(best,excluded.best),
           sessions=sessions+1,updated=excluded.updated""",(member,path,score,int(time.time())))
    return score

def progress(store,member):
    return {r['path']:dict(r) for r in store.db.execute('SELECT path,best,sessions FROM learning_practice WHERE member=?',(str(snowflake(member)),))}
