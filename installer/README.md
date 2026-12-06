# POLYGON / Discord Installer 1.0

Jedna cílová konfigurace otevřené CZ/SK technologické komunity. Python 3.10+; žádné externí knihovny, žádný user token, žádný permanentně běžící instalační bot.

## Instalace (nový soukromý server)

1. V Discordu vytvoř nový prázdný server, zatím nezvi členy. V https://discord.com/developers/applications vytvoř aplikaci Polygon Installer a bota. V Bot sekci získej token. Zapni Developer Mode a zkopíruj ID serveru. Privileged intents nejsou potřeba.
2. Otevři odkaz vypsaný příkazem `python3 install.py --invite APPLICATION_ID`; přidej bota na nový server. Dočasné Administrator je nutné pro zapnutí COMMUNITY přes API. Nejde o oprávnění běžného komunitního bota. Role instalačního bota musí být výše než spravované role.
3. V adresáři rozbaleného balíku spusť `python3 install.py`. Zadej ID serveru, skrytý token a potvrď cílové ID. Nástroj vytvoří vše v jediném průchodu, včetně nastavení @everyone, community, kategorií, rolí, ACL, fór, webhooků, moderace a onboarding. `--check` je pouze volitelný read-only preflight, nikoli povinný další krok.
4. Po výsledku VERIFIED zkontroluj Server Settings > Safety Setup > Rules Screening, ručně vlož pravidla z #pravidla a zapni potvrzení členy. Veřejné API nemá dokumentovaný endpoint pro konfiguraci tohoto kroku. Server Guide (rozšířené uvítací úkoly) je také UI funkce; standardní onboarding je instalován přes API.
5. Přiděl role týmu výslovně konkrétním lidem; instalátor nikomu nedává práva. Otestuj běžným účtem přístup k veřejným kanálům a nepřístupnost staff/ACL. Před publikací pozvánky vyměň provizorní monogram za schválené logo (pokud server už má logo, installer ho nepřepisuje). Odeber instalačního bota nebo mu odeber Administrator; webhooky a native onboarding fungují bez něj. Token udržuj soukromý.

## Co je součástí

94 rolí včetně oddělovačů, 8 kategorií, 38 kanálů (6 fór s tagy), 6 značkových webhooků, 3 AutoMod pravidla, nativní onboarding, 12 úvodních embedů a 6 startovních příspěvků ve fórech. Případná výchozí šablona Discordu je skrytá v archivu; nic se nemaže. 10 jednoduchých grafických ikon rolí se použije pouze při dostupném ROLE_ICONS. Avatary jsou provizorní typografická identita, ne ověřený grafický manuál Polygonu. Školní stupně nejsou nabízeny jako self-role, aby se zbytečně nezviditelňoval věk; ZŠ role byla odstraněna. Community je kosmetická opt-in role, základní přístup má @everyone.

## Opakování a ochrana

`state/` mapuje ID vytvořených objektů; uchovej jej a nezveřejňuj. `backups/` obsahuje původní konfiguraci (nikoli obsah zpráv; není to automatický rollback). Skript odmítne neznámé vlastní role/kanály a nepřevezme je. Známé výchozí kanály archivuje, pokud byly na novém serveru. Pokud se instalace přeruší, oprav důvod, znovu spusť stejný příkaz se stejnou aplikací a state. Výpadek mezi vytvořením objektu a zápisem ID může vyžadovat ruční reconciliaci; nástroj se raději zastaví, než by převzal cizí objekty. Nikdy nespouštěj dva instalátory souběžně. Neprovozuj na serveru, který už má členy/obsah nebo vlastní nastavení. Neexistují privilegované ACL založené na self-role. Discord ACL nejsou autorizace k CYLAB/CYRIS. Správce role s Manage Roles je důvěryhodná osoba; může spravovat níže postavené role.

## Publikování

Webhooky jsou vytvořené, nikoli napojené na neexistující zdroje. `publish.py "Nadpis" clanek.md --kind brief --source https://...` publikuje schválený embed přes webhook URL z lokálního skrytého vstupu nebo `POLYGON_WEBHOOK_URL`. Žádný token není v balíku. Pro pravidelné RSS/CVE, GitHub nebo CYLAB přenosy je nutné nastavit zdroj a hostování; integrace nejsou předstírané. Hromadné mentiony jsou vypnuté. Nativní notifikační role jsou připravené pro pozdější cílené publikování.

## Ověření

`python3 -m unittest -v` — simulované API, role, čistá instalace a opakování, ACL a bezpečnostní blokace. Živý Discord ještě nebyl ověřen. Installer po nasazení provádí read-back kontroly; 400/403/429 nad limit přeruší instalaci a nevydává úspěch. API dokumentace: https://docs.discord.com/developers/resources/guild , https://docs.discord.com/developers/resources/channel , https://docs.discord.com/developers/resources/auto-moderation .

## Oprava preflight kontroly počtu členů
Pokud je cílový server soukromý, bez vlastních kanálů a rolí, ale Discord hlásí více než dva členy (včetně botů), lze použít `python3 install.py --allow-existing-members`. Nejdříve je možné provést kontrolu pomocí `python3 install.py --check --allow-existing-members`. Ochrana existujících vlastních rolí a kanálů, požadavek na Administrator a potvrzení cílového serveru zůstávají. Nepoužívejte sudo.
