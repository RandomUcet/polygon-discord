"""Twelve substantial original Czech starter articles for Polygon Knowledge Base.

Owner-approved idempotent installation into knowledge.sqlite3; never duplicates
entries or modifies custom community records. References point to verified
public resources and matching Polygon Learning / Challenge tracks.
"""
import time
from core import snowflake
from knowledge import TOPICS,clean,public_link

PACK='knowledge-2026-12'
ATTRIBUTION='Polygon Editorial / Komunita'
RIGHTS='CC BY-SA 4.0 (Polygon — otevřený vzdělávací obsah)'

# (slug, topic, title, summary, reference_url, body)
ARTICLES=(
    ('start-kyberbezpecnost','security',
     'Jak začít s kybernetickou bezpečností krok za krokem',
     'Praktický plán pro první 3 měsíce: pevné základy IT, sítí a Linuxu, bezpečný trénink v povolených prostředích a první praktické projekty.',
     'https://www.netacad.com/courses/introduction-to-cybersecurity',
     """**Proč nezačínat rovnou „hackováním“**
Kybernetická bezpečnost stojí na pochopení toho, jak systémy normálně fungují. Bez znalosti sítí, operačních systémů a webu budeš jen kopírovat cizí příkazy bez porozumění.

**1. První měsíc — základy IT, sítí a Linuxu**
• Projdi **Networking Basics** v Cisco NetAcad (IP adresy, podsítě, DNS, HTTP/HTTPS, TCP vs. UDP).
• Zvládni základní práci v terminálu přes **OverTheWire Bandit** (oprávnění, přesměrování, `grep`, `find`, SSH).
• Zabezpeč vlastní účty: správce hesel a MFA.

**2. Druhý měsíc — bezpečnostní myšlení a obrana**
• Projdi **Introduction to Cybersecurity** (NetAcad) a český portál **NÚKIB Osvěta**.
• Nauč se číst logy a pracovat s časovou osou incidentu (trasa *Digitální forenzika* v `/vyzvy trasy`).
• Vyzkoušej bezplatné místnosti na **TryHackMe** (Free Rooms).

**3. Třetí měsíc — první specializace a praxe**
• Pro webovou bezpečnost otevři **PortSwigger Web Security Academy**.
• Pro modrý tým a SOC projdi **MITRE ATT&CK** a **Blue Team Labs Online**.
• Své poznámky si zapisuj do strukturovaného deníku (např. Markdown + Git).

**Nejčastější chyba začátečníků**
Skákání mezi dvaceti kurzy najednou a testování na cizích webech bez písemného souhlasu. Vždy trénuj výhradně na vlastním labu nebo v autorizovaných platformách.

**Další krok v Polygonu**
Otevři `/uceni cesty` → *Kybernetická bezpečnost od základů* a zkus první výzvu v `/vyzvy prehled`."""),

    ('bezpecny-domaci-lab','systems',
     'Jak si postavit bezpečný domácí lab',
     'Návod na izolované virtuální prostředí pro studium sítí, Linuxu a bezpečnosti bez ohrožení domácí sítě a vlastních dat.',
     'https://docs.docker.com/learn/',
     """**Základní pravidlo domácího labu**
Zranitelné nebo testovací stroje nikdy nevystavuj přímo do domácí sítě ani do internetu. Každý experiment má běžet v izolované virtuální síti se snapshoty.

**1. Výběr virtualizace podle hardwaru**
• **8–16 GB RAM (běžný notebook):** VirtualBox, VMware Workstation/Fusion nebo UTM (Apple Silicon) + Docker pro lehké webové cíle (např. OWASP Juice Shop).
• **32+ GB RAM / starší stolní PC:** Proxmox VE jako samostatný hypervizor s oddělenou VLAN.

**2. Bezpečná síťová topologie**
• Nastav virtuálním strojům **Host-Only** nebo **Internal Network** (případně oddělenou NAT síť s vlastním routerem/OPNsense).
• Zakaž sdílené složky a schránku (clipboard) mezi hostitelem a nedůvěryhodnou VM.
• Pokud analyzuješ podezřelé soubory, odpoj virtuální síťovou kartu úplně.

**3. Doporučená minimální sestava pro studium**
• 1× Linux pracovní stanice (Debian/Ubuntu/Fedora) s nástroji (`nmap`, `tcpdump`, `wireshark`, Python).
• 1× cílový server (Ubuntu Server nebo Docker s OWASP Juice Shop).
• 1× logovací/monitorovací uzel pro nácvik obrany (Wazuh nebo `rsyslog` + `auditd`).

**4. Disciplína snapshotů a záloh**
Před každým experimentem vytvoř snapshot čistého stavu. Po skončení cvičení VM vrať zpět, aby se nehromadily rozbité konfigurace.

**Další krok v Polygonu**
Pro izolované výukové scénáře vyzkoušej také Open Lab žádost přes `/vyzvy lab`."""),

    ('vyber-certifikace','security',
     'Jak si vybrat IT nebo bezpečnostní certifikaci (výuka vs. zkouška)',
     'Jak se vyznat v certifikacích pro studenty a juniory, jak odlišit bezplatný kurz od placené zkoušky a kdy certifikace dává smysl.',
     'https://www.netacad.com/career-paths/cybersecurity',
     """**Pozor na nejčastější omyl**
Bezplatný přípravný kurz téměř nikdy neznamená bezplatnou profesní zkoušku. Například studijní moduly na Cisco NetAcad nebo Microsoft Learn jsou zdarma, ale samotná certifikační zkouška u zkušebního centra (Pearson VUE) je placená.

**Tři typy dokladů — jaký je rozdíl**
• **Osvědčení o absolvování / digitální odznak:** Potvrzuje dokončení kurzu (např. NetAcad badge, freeCodeCamp, NÚKIB). Skvělé pro start a přehled, ale není to nezávislá profesní zkouška.
• **Vstupní profesní certifikace:** Ověřená zkouška s proctoringem (Cisco **CCST Networking / Cybersecurity**, **Microsoft AZ-900 / SC-900**, **CompTIA Network+ / Security+**, **ISC2 CC**).
• **Praktické / pokročilé certifikace:** Hodnotí reálnou práci v prostředí (Cisco **CCNA**, **CKA** pro Kubernetes, **PortSwigger BSCP**, **HTB CDSA / CPTS**).

**Jak vybírat jako student nebo junior**
1. Nejdřív si ověř, co chtějí reálné nabídky práce v ČR/EU pro tvoji cílovou roli.
2. Zjisti, zda tvá škola nabízí akademické vouchery (Cisco Networking Academy, Red Hat Academy, Microsoft pro studenty).
3. Neinvestuj do drahé zkoušky dřív, než zvládneš základní praktické úlohy zdarma.

**Další krok v Polygonu**
Prohlédni si sekci *Certifikační cesty* v `/uceni cesty` — u každého zdroje vidíš přesný rozdíl mezi cenou výuky a zkoušky."""),

    ('zaklady-siti','network',
     'Základy počítačových sítí v praxi (TCP/IP, podsítě, DNS)',
     'Přehled nejdůležitějších síťových principů, které potřebuje každý administrátor, vývojář i bezpečnostní analytik.',
     'https://www.netacad.com/courses/networking-basics',
     """**Proč jsou sítě klíčové pro celý obor**
Téměř každý incident, výpadek aplikace i chyba v cloudu se projeví na síti. Pokud umíš sledovat cestu paketu od aplikace k cíli, vyřešíš problémy řádově rychleji.

**1. Čtyři vrstvy, které používáš denně**
• **Linková (L2):** MAC adresy, přepínače (switche), VLAN, ARP.
• **Síťová (L3):** IPv4/IPv6 adresy, směrování (routing), podsítě (CIDR `/24`, `/26`), ICMP.
• **Transportní (L4):** TCP (spolehlivé spojení, 3-way handshake, porty) vs. UDP (rychlé bez spojení — DNS, QUIC, VoIP).
• **Aplikační (L7):** DNS, HTTP/HTTPS, TLS, SSH, SMTP.

**2. Jak přemýšlet o diagnostice (zdola nahoru)**
1. Mám IP adresu a bránu? (`ip a`, `ip r`)
2. Dostanu se na výchozí bránu? (`ping`)
3. Funguje překlad jmen? (`dig example.org A`, `dig example.org MX`)
4. Naslouchá cílový port a není blokován firewallem? (`ss -tulnp`, `nc -zv`)
5. Co skutečně teče po drátu? (`tcpdump`, Wireshark)

**3. Procvič si hned**
Zkus výzvy *Adresní plán /24* a *DNS: najdi chybu v záznamech* v `/vyzvy prehled` a otevři si simulátor Cisco Packet Tracer."""),

    ('jak-se-naucit-linux','systems',
     'Jak se naučit Linux od terminálu ke správě systému',
     'Praktický přehled příkazů, oprávnění, služeb a diagnostiky Linuxu bez zbytečné teorie.',
     'https://training.linuxfoundation.org/training/introduction-to-linux/',
     """**Proč je Linux standardem infrastruktury**
Běží na většině serverů, kontejnerů, síťových prvků i bezpečnostních nástrojů. Základní jistota v terminálu ti otevře dveře ke všem oborům IT.

**1. Navigace a práce se soubory**
• `pwd`, `ls -la`, `cd`, `cp`, `mv`, `rm`, `mkdir -p`
• Prohlížení a filtrování textu: `less`, `head`, `tail -f`, `grep -rn`, `sort`, `uniq`, `wc -l`, `cut`, `awk`
• Přesměrování a roury: `|`, `>`, `>>`, `2>&1`

**2. Uživatelé a oprávnění (zásadní pro bezpečnost)**
• Pochop čtení výpisu `-rw-r-----`: typ, vlastník (`u`), skupina (`g`), ostatní (`o`).
• Nikdy neřeš chybu oprávnění příkazem `chmod 777` — vždy nastav minimální nutná práva (např. `640` nebo `660` pro týmový soubor, `600` pro soukromé klíče).
• Pro správu používej `sudo` s principem nejmenších oprávnění, nikoli trvalé přihlášení jako `root`.

**3. Služby, procesy a logy**
• Procesy a zdroje: `ps aux`, `top` / `htop`, `df -h`, `free -h`
• Systemd služby: `systemctl status <sluzba>`, `journalctl -u <sluzba> -n 50`

**4. Doporučený praktický postup**
Začni hrou **OverTheWire Bandit** (úrovně 0–15), navazuj kurzem **Introduction to Linux (LFS101)** a procvič oprávnění ve výzvě Polygonu."""),

    ('git-a-github','dev',
     'Git a GitHub v praxi: verzování, PR a čisté portfolio',
     'Jak správně verzovat kód, pracovat s větvemi a pull requesty, neukládat tajemství do historie a budovat důvěryhodné technické portfolio.',
     'https://skills.github.com/',
     """**Co dělá z Gitu profesionální nástroj**
Git není jen záloha souborů. Umožňuje bezpečně experimentovat ve větvích, dohledat příčinu chyby a spolupracovat v týmu přes kontrolu kódu (code review).

**1. Čistý denní postup**
1. Vytvoř větev pro konkrétní změnu: `git checkout -b feature/nazev-zmeny`
2. Dělej malé, logické commity s jasným popisem (*proč* se změna dělá): `git add -p && git commit`
3. Před odesláním zkontroluj diff (`git diff`) a spusť testy.
4. Otevři Pull Request a projdi zpětnou vazbu.

**2. Zásadní bezpečnostní hygiena repozitáře**
• **Nikdy necommituj tajemství:** API klíče, tokeny, `.env`, soukromé SSH klíče ani zálohy databází.
• Vždy udržuj `.gitignore` a příkladový `.env.example` bez reálných hodnot.
• Pokud tajemství přece jen unikne do Gitu, smazání v dalším commitu nestačí — tajemství je nutné **okamžitě zneplatnit (rotovat)**.
• Zapni na svém GitHub účtu **MFA (ideálně passkey / TOTP)**.

**3. Jak použít GitHub jako portfolio**
Raději 3 menší, dokončené a dobře zdokumentované projekty (s jasným README, jak projekt spustit a otestovat) než 30 prázdných forků.

**Další krok v Polygonu**
Projdi interaktivní kurzy na **GitHub Skills** a vyzkoušej studentský **GitHub Student Developer Pack** v `/akce prilezitosti`."""),

    ('spravce-hesel-mfa','security',
     'Správce hesel, MFA a passkeys bez zbytečných chyb',
     'Konkrétní návod, jak zabezpečit osobní i školní účty proti phishingu a únikům hesel s minimální námahou.',
     'https://osveta.nukib.gov.cz/course/index.php',
     """**Proč nestačí „silné heslo, které si pamatuji“**
Největší riziko dnes není uhodnutí hesla hrubou silou, ale **opakované použití stejného hesla** napříč službami a **phishing**.

**1. Správce hesel jako základ**
• Každá služba musí mít unikátní náhodné heslo (alespoň 16 znaků).
• Zvol důvěryhodného správce hesel (např. Bitwarden, KeePassXC pro lokální databázi).
• Pamatuj si jen jedno silné hlavní heslo (dlouhá přístupová fráze ze 4–6 nesouvisejících slov) a ulož si jeho zálohu offline.

**2. Vícefázové ověření (MFA) — hierarchie odolnosti**
1. **Nejlepší:** Hardwarový klíč (FIDO2/WebAuthn) nebo **Passkey** — kryptograficky vázáno na doménu, odolné proti phishingu.
2. **Dobré:** Autentizační aplikace (TOTP — např. Aegis, Ente Auth, 2FAS).
3. **Nouzové:** SMS kódy (lepší než nic, ale zranitelné vůči SIM swappingu a phishingu).

**3. Zálohování obnovovacích kódů**
Při zapnutí MFA si vždy ulož záložní kódy mimo samotný telefon (např. na papír v bezpečí nebo šifrovanou offline zálohu). Ztráta telefonu bez zálohy je nejčastější důvod zamčení účtu."""),

    ('odpovedne-hlaseni-zranitelnosti','security',
     'Odpovědné hlášení zranitelností (CVD) a právní hranice',
     'Jak postupovat, když náhodou objevíš bezpečnostní chybu, co je legální a co už překračuje zákon.',
     'https://nukib.gov.cz/',
     """**Zlaté pravidlo: souhlas vždy předem**
Neoprávněné testování, skenování nebo přístup k cizím systémům bez výslovného svolení vlastníka je protiprávní — i když máš dobrý úmysl.

**1. Když najdeš veřejný program (VDP / Bug Bounty)**
• Hledej soubor `/.well-known/security.txt` na doméně organizace.
• Pečlivě přečti rozsah (**scope**): které domény a typy testů jsou povolené a co je výslovně zakázané (např. DoS, sociální inženýrství, útoky na cizí uživatele).
• Testuj výhradně na vlastních testovacích účtech.

**2. Jak napsat kvalitní hlášení**
• Jasný popis problému a jeho dopadu bez přehánění.
• Minimální kroky k reprodukci (PoC) — nestahuj hromadně cizí data, k důkazu stačí minimální ověření.
• Návrh nápravy, pokud jej znáš.
• Po nahlášení dej organizaci přiměřený čas na opravu a chybu nezveřejňuj před domluvou.

**3. V ČR při nálezu závažného problému**
Pokud organizace nereaguje nebo nemá bezpečnostní kontakt, můžeš využít koordinaci přes **CSIRT.CZ** nebo **NÚKIB** v souladu s pravidly koordinovaného zveřejňování zranitelností (CVD)."""),

    ('zaklady-forenzni-analyzy','security',
     'Základy digitální forenzní analýzy a práce s důkazy',
     'Principy uchování integrity důkazů, práce s hashi, sestavení časové osy a oddělení ověřených faktů od hypotéz.',
     'https://attack.mitre.org/',
     """**Co je cílem digitální forenziky**
Zjistit co nejpřesněji *co se stalo, kdy a jak*, aniž by vyšetřovatel sám zničil nebo pozměnil stopy.

**1. Zachování integrity (Chain of Custody)**
• Nikdy nepracuj přímo na originálních souborech — vždy vytvoř kopii (obraz) a pracuj nad ní v režimu jen pro čtení.
• Okamžitě spočítej kryptografický otisk (**SHA-256**: `sha256sum soubor`) a zapiš čas, zdroj a kdo kopii pořídil.
• Při každém předání nebo kontrole znovu ověř, že SHA-256 souhlasí.

**2. Časová osa (Timeline) v UTC**
• Všechny logy z různých systémů převeď na jednotné časové pásmo **UTC** — jinak srovnáváš nesrovnatelné časy.
• Koreluj více zdrojů: autentizační logy, web/proxy logy, DNS dotazy, procesy a síťové toky.

**3. Odděluj fakta od hypotéz**
• **Fakt:** „V 09:04 UTC byl v logu zaznamenán úspěšný login účtu `alex` z adresy X.“
• **Hypotéza:** „Účet mohl být kompromitován pomocí uniklého hesla — k ověření potřebujeme MFA log a historii IP.“
• Nikdy neprezentuj domněnku jako prokázaný závěr.

**Procvič v Polygonu**
Vyzkoušej výzvy trasy *Digitální forenzika a DFIR* přes `/vyzvy trasy`."""),

    ('jak-zacit-s-ctf','security',
     'Jak začít s CTF soutěžemi a řešit úlohy systematicky',
     'Jak fungují Jeopardy CTF soutěže, základní kategorie úloh, praktická metodika řešení a jak se učit z write-upů.',
     'https://picoctf.org/',
     """**Co je CTF (Capture The Flag)**
Legální a bezpečná technická soutěž, ve které řešíš izolované úlohy a hledáš textový řetězec (*flag*, např. `flag{...}`), který dokazuje vyřešení problému.

**Nejčastější kategorie v Jeopardy CTF**
• **Web:** HTTP hlavičky, cookies, autentizace, SQLi, XSS, logické chyby API.
• **Forensics:** analýza síťových zachycení (`.pcap` ve Wiresharku), metadata souborů, logy, skrytá data.
• **Crypto:** klasické šifry, kódování (Base64/Hex — pozor, kódování není šifrování!), chyby v implementaci RSA/AES.
• **Reverse / Pwn:** porozumění zkompilovaným programům (Ghidra, `strings`, `objdump`), chyby práce s pamětí.
• **OSINT / Misc:** vyhledávání v otevřených veřejných zdrojích, skriptování v Pythonu.

**Jak postupovat u každé úlohy**
1. Pozorně čti zadání a nápovědy — detail v textu často naznačí směr.
2. Prozkoumej přiložené soubory (`file`, `strings`, `exiftool`, `hexdump`).
3. Zapisuj si každý pokus, ať se netočíš v kruhu.
4. Když se zasekneš na více než 45 minut při tréninku, přečti si jen první krok cizího write-upu a zbytek zkus dotáhnout sám.

**Kde začít zdarma**
**picoCTF** (celoroční gym), **Kybersoutěž** (česká národní soutěž) a praktické výzvy přímo v Polygonu (`/vyzvy prehled`)."""),

    ('kariera-v-it','other',
     'Příprava na kariéru v IT a kyberbezpečnosti (CV, projekty, pohovor)',
     'Jak si jako student nebo junior vybudovat prokazatelnou praxi, napsat věcné CV a uspět u technického pohovoru.',
     'https://www.czechitas.cz/',
     """**Co zaměstnavatelé u juniorů skutečně hledají**
Nečekají, že znáš všechny nástroje. Hledají pevné základy, schopnost samostatně řešit problém, čitelnou komunikaci a prokazatelný zájem.

**1. Projekty, které mají reálnou váhu**
• Dokumentovaný domácí lab (schéma sítě, jak jsi nasadil monitoring a co jsi zachytil).
• Vlastní malý nástroj nebo skript na GitHubu s testy a jasným README.
• Kvalitní technické zápisky (např. analýzy legálních CTF úloh nebo návod ve Znalostní bázi Polygonu).

**2. Stručné a věcné CV (1 strana)**
• Vynech zbytečné grafy typu „Linux 75 %“ — místo procent napiš konkrétně, co umíš (např. „správa služeb přes systemd, základní firewall ufw/nftables, skriptování v Bash/Pythonu“).
• Uveď odkazy na GitHub a 2–3 projekty s jednovětým popisem, co řeší.

**3. Technický pohovor**
• Když něco nevíš, řekni to na rovinu a popiš, *jak bys to zjistil nebo ověřil*.
• Připrav se vysvětlit krok za krokem svůj vlastní projekt a co bys na něm dnes udělal lépe.

**Další krok v Polygonu**
Sleduj studentské programy, soutěže a stáže v `/akce prilezitosti` a konzultuj své směřování v poradně."""),

    ('jak-prispet-do-opensource','dev',
     'Jak přispívat do open-source projektů',
     'Jak najít první vhodný projekt, přečíst pravidla přispívání, opravit první chybu a získat cenné code review od zkušených vývojářů.',
     'https://opensource.googleblog.com/',
     """**Proč je open source jedna z nejlepších škol**
Uvidíš reálný produkční kód, automatizované testy (CI), práci v Gitu a dostaneš zpětnou vazbu od maintainerů z praxe.

**1. Jak najít první vhodný úkol**
• Začni u nástrojů, které sám používáš (dokumentace, překlady, oprava rozbitého příkladu, drobný bug).
• Hledej štítky `good first issue` nebo `help wanted` v aktivních repozitářích, kde správci odpovídají v posledních týdnech.
• Přečti si `CONTRIBUTING.md` a `CODE_OF_CONDUCT.md` dřív, než začneš psát kód.

**2. Jak připravit dobrý Pull Request**
• Nejdřív se v issue ujisti, že na úkolu nikdo jiný nepracuje a že správce o změnu stojí.
• Opravuj pouze jednu věc — nemíchej formátování celého repozitáře s opravou chyby.
• Přidej test, který potvrzuje opravu, a ověř, že lokální testy projdou.
• V popisu PR vysvětli problém, řešení a jak jsi změnu ověřil.

**3. Studentské programy**
Každý rok běží **Google Summer of Code (GSoC)** a lokální komunitní iniciativy (včetně projektů přímo v Polygonu)."""),
)

def preview():
    lines=[f'Polygon Znalostní báze — startovní sada ({len(ARTICLES)} původních českých článků)\n']
    for idx,(slug,topic,title,summary,url,_) in enumerate(ARTICLES,1):
        lines.append(f'{idx}. {title} [{TOPICS[topic]}]')
        lines.append(f'   {summary}')
        lines.append(f'   Reference: {url}')
    return '\n'.join(lines)

def install(store,author,reviewer):
    """Atomic, idempotent owner-approved installation of starter Czech articles."""
    author_s,reviewer_s=str(snowflake(author)),str(snowflake(reviewer))
    if author_s==reviewer_s:raise ValueError('Autor a schvalující musí být odlišní.')
    now=int(time.time())
    db=store.db
    try:
        db.execute('BEGIN IMMEDIATE')
        known={r[0]:r[1] for r in db.execute('SELECT slug,knowledge_id FROM knowledge_catalog WHERE pack=?',(PACK,))}
        inserted=0
        for slug,topic,title,summary,url,body in ARTICLES:
            if slug in known:continue
            if topic not in TOPICS:raise ValueError('Neplatná oblast článku.')
            t=clean(title,100);s=clean(summary,700);u=public_link(url)
            existing=db.execute('SELECT id FROM knowledge WHERE url=? AND status IN (\'pending\',\'published\')',(u,)).fetchone()
            if existing:
                # Attach article body only if it was empty; preserve custom edits.
                db.execute("UPDATE knowledge SET body=CASE WHEN body='' THEN ? ELSE body END WHERE id=?",(body.strip(),existing[0]))
                db.execute('INSERT OR IGNORE INTO knowledge_catalog VALUES(?,?,?)',(PACK,slug,existing[0]))
                continue
            cur=db.execute("""INSERT INTO knowledge
              (author,title,summary,url,topic,language,kind,attribution,rights,status,reviewer,note,created,updated,revision,consented,rights_reviewed,body)
              VALUES(?,?,?,?,?,'cs','own',?,?,'published',?,'Schválená startovní sada Polygonu',?,?,1,?,?,?)""",
              (author_s,t,s,u,topic,ATTRIBUTION,RIGHTS,reviewer_s,now,now,now,now,body.strip()))
            db.execute('INSERT INTO knowledge_catalog VALUES(?,?,?)',(PACK,slug,cur.lastrowid))
            inserted+=1
        db.commit()
        return inserted
    except Exception:
        db.rollback();raise
