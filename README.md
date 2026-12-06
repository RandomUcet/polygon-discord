# POLYGON / Community Services 2.0.0

Aktualizace stávajícího Polygon Bota. **Stejná Discord aplikace, stejný token, stejný server.** Žádný nový bot, žádná nová instalace rolí či kanálů. Nástroj používá původní mapy ID a `data/state.json`.

## Aktualizace na Macu
Zastav běžící proces pomocí Ctrl+C. ZIP obsahuje složku Polygon-Bot a pouze zdrojové soubory (žádný token, žádný stav). Rozbal jej přes stávající složku pomocí `unzip`, nikoli nahrazením celé složky ve Finderu:

```sh
cd ~/Downloads
unzip -o Polygon-Bot-2.0.zip
cd Polygon-Bot
python3 start.py
```

Token zadávej pouze lokálně. `--welcome` použij až poté, co je na téže aplikaci povolen Server Members Intent (poslední úspěšný start proběhl bez něj). Nepoužívej sudo ani `--authorize-publishing`. Stávající `.venv`, `data/state.json` a další soubory v `data/` zůstanou na místě. Před nasazením zálohuj `data/`. Soubory `state/` v původním Installeru ponech. Na konci má log obsahovat `POLYGON ONLINE / version 2.0.0 / guild 1579192544305221632`.

## Obsah
- Panel Community Desk je při restartu aktualizován na původní zprávě. Čtyři služby mají definici, příklady, kontext a konkrétní formulář.
- Nový ticket má soukromé podklady a samostatný přehled stavu/řešitele. Žadatel vyplňuje předmět a popis. Převzetí řešitelem, změna stavu, uvolnění převzetí, soukromý přehled pro moderátory. Stav se ukládá do SQLite `data/cases.sqlite3`; neukládá se obsah ticketu. Staré tickety fungují přes dosavadní tlačítko a nové slash příkazy, jejich stará úvodní zpráva se automaticky nepřepisuje.
- Jeden otevřený ticket na osobu, maximálně 40, kontrola explicitních soukromých ACL. Oprávnění na serveru se nepřepisují. Správci s Administrator (a vlastník) mohou vidět soukromé kanály; nejedná se o důvěrný oznamovací systém nezávislý na vedení.
- Uzavření vyžaduje potvrzení, kanál je odstraněn nevratně. Log obsahuje provozní metadata, bez přepisu. Retenci logu musí určit správce; staré záznamy se automaticky nemažou.
- Redakce: výběr šesti existujících služeb, formulář s volitelným HTTPS zdrojem, soukromý náhled, potvrzení/zrušení, opětovná kontrola aktuální role a přístupu před publikováním. Potvrzení autora není nezávislé schválení druhým redaktorem. Žádné automatické zprávy z internetu. Publikuje jménem Polygon Bota, ne externího webhooku.
- Rozšířený rozcestník, nápověda podle rolí, stav bota a přibližné údaje Discordu, volitelné uvítání. Bez falešných hodnot CYLAB/CYRIS.

## Příkazy
`/polygon`, `/napoveda`, `/stav`, `/ticket`, `/ticket-info`, `/ticket-close`, `/ticket-prevzit`, `/ticket-stav`, `/ticket-fronta`, `/redakce`, `/publikovat`.

## Bezpečnost a ověření
Původní práva bota jsou zatím zachována; na produkčním serveru neponechávej zbytečně Administrator. Před jeho odebráním ověř lokální oprávnění k redakčním kanálům, správě vlastních kanálů a jejich overwrite, publikování, práci s vlákny a čtení historie. Neodstraňuj botovi potřebná oprávnění naslepo; tato aktualizace ACL nemění. Nepoužívej dva paralelní procesy. Token nikdy neposílej do chatu ani GitHubu. Privileged Message Content Intent není potřeba.

Offline testy: `python3 -m unittest -v` (18 testů prošlo při tvorbě balíčku). Knihovnu discord.py se v prostředí tvorby nepodařilo nainstalovat, takže nová verze není živě otestována. Na serveru otestuj běžný účet vs. druhý člen vs. moderátor: otevření každého typu ticketu, formulář, nepřístupnost pro druhého člena, převzetí a stav, odmítnutí neoprávněné akce, restart, uzavření, publikování s náhledem a zrušení. Ověř také, že nevznikl druhý panel a že staré tickety lze uzavřít. Pokud start selže, zastav proces a zachovej `data/`; pošli log bez tokenu.

## VPS / Docker
Použij stávající `compose.yaml` a `Dockerfile` (nově zahrnuje experience.py). Přenes původní instalační mapy ID do `installer-state/` a celý adresář `data/` (zejména state.json a cases.sqlite3) do volume polygon-state před spuštěním. Soubor `.env` s tokenem nastav lokálně s omezenými oprávněními. Docker build ani migrace volume zde nebyly živě ověřeny. `docker compose up -d --build` po zastavení lokálního bota. Zálohuj volume. Nikdy nezveřejňuj token, soukromá metadata ani konfiguraci stavu.

## Vývoj v GitHubu (nikoli nová instalace)
Tento repozitář sjednocuje zdroj bota a původní konfigurátor v `installer/`. `docs/PRODUCT.md` popisuje cílový rozsah a `docs/RELEASE.md` závazné podmínky vydání. Vývojové commity nejsou pokynem k aktualizaci produkčního Discordu. CI ověří i reálnou knihovnu discord.py bez připojení k serveru. Necommitujte `.env`, `data/`, `state/`, `installer-state/` ani zálohy.
