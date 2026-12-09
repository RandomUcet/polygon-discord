"""Physically consolidated CYLAB CZ/SK server topology (14 public + 10 private channels, 39 roles)."""
# (key, name, kind, access, topic, tags)
def ch(key,name,topic,access='public',kind=0,tags=()): return dict(key=key,name=name,type=kind,access=access,topic=topic,tags=list(tags))
def forum(key,name,topic,tags): return ch(key,name,topic,kind=15,tags=tags)
def voice(key,name,access='public'): return ch(key,name,'',access,2)
CATEGORIES=[
 ('info','00 / CYLAB','public',[
  ch('welcome','start-here','Vstupní rozcestník a ověření přístupu CYLAB.','read'),
  ch('rules','pravidla','Pravidla komunity, bezpečnost a právo na odvolání.','read'),
  ch('directory','rozcestník','Přehled kanálů, projektů a služeb CYLAB.','read'),
  ch('news','oznámení','Oficiální oznámení CYLAB a provozní změny.','read')]),
 ('commons','01 / KOMUNITA','public',[
  ch('general','atrium','Hlavní komunitní diskuse a představování (návrhy přes /napady).'),
  forum('help','technická-poradna','Jeden problém na příspěvek; uveď kontext a vyzkoušené řešení.',['Linux','Sítě','Security','Vývoj','Hardware','AI','Ostatní','Vyřešeno']),
  voice('lobby','Atrium')]),
 ('knowledge','02 / VZDĚLÁVÁNÍ','public',[
  forum('archive','knowledge-base','Ověřené české a slovenské návody, zdroje a vysvětlení.',['Návod','Zdroje','Vysvětlení','K revizi']),
  forum('challenges','challenges','Legální a izolované praktické úlohy se zpětnou vazbou.',['Beginner','Intermediate','Advanced','CTF','Forenzní','Sítě']),
  ch('brief','cylab-brief','Kurátorované technologické novinky z původních zdrojů.','read'),
  ch('security','security-radar','Bezpečnostní upozornění, dopad a obranná doporučení.','read')]),
 ('lab','03 / PROJEKTY & AKCE','public',[
  forum('projects','projekty','Sdílené projekty, ukázky tvorby, vývoj, Lab Journal a CzechCybertron.',['Hledám tým','Showcase','Vývoj','Open source','Hardware','Výzkum','CzechCybertron','Lab Journal','Dokončeno']),
  ch('events','events','Termíny bezplatných workshopů, přednášek a komunitních akcí.','read'),
  forum('opportunities','příležitosti','Soutěže, stáže, studentské programy a školní spolupráce.',['Soutěž','Stáž','Práce','Konference','Workshop','Školy a spolupráce'])]),
 ('feedback','04 / PODPORA','public',[]),
 ('staff','90 / OPERATIONS','staff',[
  ch('staff-chat','staff-room','Moderování a provoz komunity.','staff'),
  ch('modlog','automod-log','Soukromá upozornění AutoMod.','staff'),
  ch('discordupdates','discord-updates','Oficiální provozní upozornění Discordu.','staff'),
  ch('editorial','editorial','Příprava a revize veřejného obsahu.','editorial'),
  voice('staffvoice','Operations','staff')]),
 ('internal','91 / PROJECT ACCESS','internal',[
  ch('internal-chat','internal','Interní koordinace; žádná tajemství ani credentials.','internal'),
  ch('cylab','cylab','Koordinace schválených laboratorních aktivit.','cylab'),
  ch('cyris','cyris','Projektová koordinace CYRIS.','cyris'),
  ch('excon','excon','Organizace CzechCybertronu.','excon'),
  ch('beta','beta-testing','Testovací skupina.','beta')])]

# 7 real retained default channels (5 writable public text/forum channels satisfy Discord Onboarding rules).
DEFAULTS=['rules','news','general','help','archive','projects','opportunities']
# Access is independent of cosmetic roles; staff/ACL roles only by manual appointment.
STAFF=['Administrator','Community Manager','Moderator']
ACCESS={
 'staff':STAFF,
 'editorial':STAFF+['ACL · Editorial'],
 'internal':['Administrator','ACL · Internal'],
 'cylab':['Administrator','ACL · CYLAB'],
 'cyris':['Administrator','ACL · CYRIS'],
 'excon':['Administrator','ACL · EXCON'],
 'beta':['Administrator','ACL · Beta Testing'],
}
PUBLISHERS=['Administrator','Community Manager','ACL · Editorial']
WEBHOOKS={'news':'CYLAB / Bulletin','brief':'CYLAB / Brief','security':'CYLAB / Security Radar','events':'CYLAB / Events'}
# Optional personal choices using ONLY retained self-assignable profile/notify roles; zero Community or ACL bypasses.
PROMPTS=[
 ('Co tě zajímá?',True,[
  ('Kyberbezpečnost',['Cybersecurity'],['security','challenges']),
  ('Sítě a infrastruktura',['Networking','Homelab'],['archive','projects']),
  ('Linux a cloud',['Linux','DevOps & Cloud'],['help','archive']),
  ('Vývoj a open source',['Software Development'],['projects']),
  ('AI a data',['Artificial Intelligence'],['archive']),
  ('Hardware',['Hardware'],['projects']),
  ('Příležitosti a akce',[],['opportunities','events'])]),
 ('Jaké novinky chceš dostávat?',True,[
  ('Oznámení CYLAB',['Notify · Announcements'],['news']),
  ('Security Radar',['Notify · Security Alerts'],['security']),
  ('Technologické novinky',['Notify · Tech News'],['brief']),
  ('Výzvy a CTF',['Notify · CTF & Challenges'],['challenges']),
  ('Komunitní akce',['Notify · Community Events'],['events'])]),
 ('Jak se chceš zapojit?',False,[
  ('Student SŠ',['Student · SŠ'],[]),
  ('Student VŠ',['Student · VŠ'],[]),
  ('Pracuji v IT',['IT Professional'],[]),
  ('Vzdělávám ostatní',['Educator'],[]),
  ('Učím se a baví mě tech',['Enthusiast'],[])])]

SEEDS={
 'welcome':('00 / VÍTEJ V CYLAB','Jsme otevřená česko-slovenská technologická komunita. Znalosti, workshopy a komunitní výzvy jsou zdarma.\n\n**Začni zde**\n1. Přečti si <#{rules}>.\n2. Nastav si dobrovolné zájmy přes `/role`.\n3. Zapoj se v <#{general}> nebo otevři `/rozcestnik`.\n\nNemusíš být expert. Zvědavost stačí.'),
 'rules':('01 / PRAVIDLA KOMUNITY','**Respekt.** Bez obtěžování, diskriminace, výhrůžek, sexuálního obsahu a spamu.\n**Bezpečnost.** Nezveřejňuj osobní údaje, cizí konverzace, přístupové údaje ani neveřejné informace. Nežádej je od ostatních.\n**Legálnost.** Bez neoprávněného přístupu k systémům; testuj pouze vlastní nebo výslovně povolené izolované cíle.\n**Odbornost.** Uváděj zdroje, rozlišuj hypotézy od ověřených informací, respektuj licence.\n**Otevřenost.** Žádné prodeje přístupu ke znalostem, nevyžádané reklamy či podvodné nabídky.\n**Moderování.** Problémy řeš soukromě přes Community Desk (`/ticket`); sankce jsou přiměřené situaci. Platí také pravidla Discordu: https://discord.com/guidelines.'),
 'directory':('02 / ROZCESTNÍK','**Komunita** <#{general}> · <#{help}> · <#{lobby}>\n**Vzdělávání** <#{archive}> · <#{challenges}> · <#{brief}> · <#{security}> · <#{news}>\n**Projekty a akce** <#{projects}> · <#{events}> · <#{opportunities}>\n\nČeský i slovenský jazyk vítán. Odborné termíny mohou být anglicky. Interaktivní přehled otevřeš příkazem `/rozcestnik`.\n\n**Sleduj CYLAB**\n[Instagram · @sposdk_cylab](https://www.instagram.com/sposdk_cylab/) · [Web SPOŠ](https://sposdk.cz/) · [CzechCybertron](https://www.czechcybertron.cz/)'),
 'news':('BULLETIN / 000','CYLAB otevírá komunitní prostor. Bezplatně, česky a slovensky, pro začátečníky i profesionály. Aktuální akce a provozní změny zveřejňujeme zde.'),
 'brief':('BRIEF / REDAKČNÍ STANDARD','Přehled zajímavých technologií s odkazy na původní zdroje. Neověřená tvrzení označujeme. Tipy sdílej v <#{general}>.'),
 'security':('RADAR / REDAKČNÍ STANDARD','Publikujeme ověřená bezpečnostní upozornění s dopadem, kontextem, mitigací a původním zdrojem. Nezveřejňujeme citlivá data ani přístupy.'),
 'events':('EVENTS / PROGRAM','Zde zveřejňujeme potvrzené bezplatné workshopy, přednášky a komunitní setkání. Žádné placené členské vrstvy.')}

FORUM_SEEDS={
 'help':('Jak položit dobrou technickou otázku','Popiš cíl, prostředí, očekávaný výsledek, chybu a co už jsi zkusil/a. Odstraň osobní údaje a tajné klíče.'),
 'archive':('Jak přidat znalost do archivu','Přidej český nebo slovenský návod, verze nástrojů, ověření, zdroje a licenci. Diskuse není automaticky veřejná licence.'),
 'projects':('Představ svůj projekt','Co řešíš? Jaké jsou cíle, technologie a stav? Použij štítek Showcase, Vývoj, Lab Journal nebo CzechCybertron.'),
 'challenges':('Pravidla výzev','Pouze vlastní nebo výslovně povolené izolované cíle. Nepoužívej produkční systémy, cizí účty ani citlivá data.'),
 'opportunities':('Jak sdílet příležitost','Přidej pořadatele, termín, cenu (pokud existuje), podmínky a odkaz na originál. Pro školy použij štítek Školy a spolupráce.')}
