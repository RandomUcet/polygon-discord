# CYLAB — Přehled a inventura příkazů

Většina běžných funkcí CYLAB je dostupná přímo tlačítky v panelech a přes `/rozcestnik` nebo `/cylab`. Příkaz `/napoveda` zobrazuje roli přizpůsobený přehled (Člen / Moderace / Vlastník).

## 1. Členové (běžný provoz)

| Příkaz | Účel |
|---|---|
| `/rozcestnik` | Interaktivní mapa tobě dostupných veřejných kanálů (Components V2) |
| `/cylab` *(alias `/polygon`)* | Osobní dashboard: další výzva, kurzy, nejbližší akce a rychlé akce |
| `/napoveda` | Stručný přehled příkazů podle tvé role |
| `/zacni`, `/role`, `/profil` | První kroky, kompaktní výběr dobrovolných rolí a vlastní profil |
| `/uceni katalog`, `cesty`, `doporuceni`, `moje` | CYLAB Learning — ověřené bezplatné kurzy, certifikační cesty a postup |
| `/vyzvy trasy`, `pokrok`, `prehled`, `reseni`, `trenink` | Praktické úlohy, drily a neveřejné odevzdání řešení |
| `/znalosti hledat`, `detail`, `pridat` | Česká znalostní báze |
| `/observatory novinky` | Technologický výběr a Security Radar |
| `/akce prehled`, `prilezitosti`, `upozorneni` | Workshopy, soutěže, CTF a soukromé připomínky |
| `/napady prehled`, `pridat` | Komunitní návrhy a hlasování |
| `/voice panel`, `rezim`, `pristup` | Ovládání vlastní dočasné hlasové místnosti |
| `/ticket`, `/desk moje`, `/ticket-info`, `/ticket-close` | Soukromý ticket v Community Desku a stav vlastních případů |
| `/moderace moje`, `/moderace odvolani` | Vlastní moderátorská evidence a nezávislé odvolání |
| `/oceneni prehled`, `moje` | Starboard a soukromé odznaky (`/prehledy odznaky`) |

## 2. Moderace a Community Manager

| Příkaz | Účel |
|---|---|
| `/moderace centrum` | Přehled fronty případů, odvolání a rychlých akcí |
| `/moderace warn`, `mute`, `unmute`, `kick`, `ban`, `unban` | Přímé moderátorské zásahy s čerstvou kontrolou oprávnění, důvodem a potvrzením *(legacy: `/moderace zasah`)* |
| `/moderace fronta`, `detail`, `historie`, `posoudit`, `naprava`, `overit` | Správa případů, odvolání a náprav |
| Kontextové menu **Moderace člena** | Warn, Mute, Unmute, Kick, Ban a historie; změny vyžadují důvod a potvrzení |
| `/guard fronta`, `stav`, `detail`, `pravidla`, `ochrana` | Natívní ochrana komunity a incidenty |
| `/ticket-fronta`, `/desk prehled`, `/ticket-prevzit`, `/ticket-stav` | Fronta a řízení Community Desku |
| `/prehledy moderace` | Pracovní souhrn moderace a podpory |

## 3. Odborné a redakční týmy

| Příkaz | Účel |
|---|---|
| `/redakce`, `/publikovat`, `/redakcni-fronta`, `/moje-clanky` | Dvoustupňová redakční publikace a nezávislé schvalování |
| `/redakcni-detail`, `rozhodnuti`, `upravit`, `stahnout` | Správa redakčních konceptů |
| `/observatory fronta`, `stav` | Redakční fronta a přehled zdrojů Observatory / Security Radar |
| `/vyzvy pripravit`, `upravit`, `schvalit`, `fronta`, `ohodnotit` | Správa a hodnocení praktických výzev (Education Team) |
| `/znalosti fronta`, `posoudit` | Schvalování článků znalostní báze |
| `/akce fronta`, `/napady fronta`, `rozhodnout` | Schvalování akcí, příležitostí a komunitních návrhů |

## 4. Vlastník a správa platformy

| Příkaz | Účel |
|---|---|
| `/system centrum` | Jednotné interaktivní Centrum řízení (průvodce, panely, služby, diagnostika) |
| `/jmenovat` | Vlastníkem potvrzené přiřazení jedné organizační role podle mapovaného ID |
| `/vyzvy lab-rezim` | Vlastníkem potvrzené zapnutí nebo pozastavení žádostí Open Lab |
| `/system kontrola`, `opravneni`, `audit`, `retence`, `sluzby` | Bezpečnostní audit, Audit Centre, retence a stav služeb |
| `/redakcni-overit` | Vlastníkem potvrzená rekonciliace nejistého doručení |
| `/stav` | Veřejný souhrn dostupnosti a provozních příznaků bota |

*Legacy příkazy (`/polygon`, `/moderace zasah`, jednotlivé `/ticket-*` a `/redakcni-*`) zůstávají zachovány pro zpětnou kompatibilitu; nové pracovní postupy jsou soustředěny do `/rozcestnik`, `/cylab`, `/moderace centrum` a `/system centrum`.*
