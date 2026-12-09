"""CYLAB 3.1 — Bounded Proactive Intelligence Workflows (Zero Fabrication, Zero Autonomous Actions).

Implements structured, deterministic + optional Spark-assisted analytical insights across four domains:
- knowledge: outdated educational resources (>180 days since verification), overlapping articles, missing core topics.
- security: clustered recent Security Radar advisories, updated advisories, and related published CYLAB resources.
- community: authorized aggregated module counts identifying underused features & content gaps (zero raw messages/PII).
- operations: human-readable summary of existing WorkerHealth diagnostics with recommended manual checks.

All insights are persisted in `spark_insights` (shared `editorial.sqlite3`, classified in `recovery.py`)
for authorized team/owner review — never executing privileged mutations or autonomous publications.
"""
import datetime as dt
import re
import time

from observatory import TECH_LABELS
from spark import clean_untrusted, lexical_score, tokenize

CORE_TOPICS = {
    'cybersecurity': 'Kyberbezpečnost',
    'networking': 'Počítačové sítě',
    'linux': 'Linux',
    'git': 'Git a vývoj',
    'forensics': 'Digitální forenzika',
    'cloud': 'Cloud a kontejnery',
    'privacy': 'Soukromí a MFA',
    'career': 'Kariéra v IT',
}
STALE_RESOURCE_DAYS = 180
_CVE_RE = re.compile(r'CVE-\d{4}-\d{4,7}', re.IGNORECASE)


def _days_since_iso(date_str):
    if not date_str:
        return None
    try:
        parsed = dt.date.fromisoformat(str(date_str)[:10])
        return (dt.date.today() - parsed).days
    except ValueError:
        return None


def analyze_knowledge_maintenance(*, learning=None, knowledge=None, store=None):
    """Detect outdated educational resources, overlapping knowledge articles, and missing core topics."""
    findings = []
    recommendations = []

    # 1. Outdated published learning resources (>180 days since last verification)
    outdated = []
    if learning is not None:
        try:
            for r in learning.browse(page=1, page_size=80):
                days = _days_since_iso(r.get('verified_at'))
                if days is not None and days > STALE_RESOURCE_DAYS:
                    outdated.append((days, r['id'], clean_untrusted(r.get('title'), 80)))
        except Exception:
            pass
    if outdated:
        outdated.sort(reverse=True)
        top = ', '.join(f"#{rid} {title} ({d} dní)" for d, rid, title in outdated[:3])
        findings.append(f"Zastaralé ověření zdrojů ({len(outdated)}): {top}")
        recommendations.append('Prověř aktuálnost odkazů a ceny u zdrojů ověřených před více než 180 dny.')

    # 2. Overlapping published knowledge articles (lexical overlap >= 0.55) + missing core topics
    articles = []
    if knowledge is not None:
        try:
            for page in range(1, 6):
                rows = knowledge.search('', page=page)
                if not rows:
                    break
                articles.extend(rows)
        except Exception:
            pass

    overlaps = []
    for idx, a in enumerate(articles):
        atoks = tokenize(f"{a.get('title', '')} {a.get('summary', '')}")
        for b in articles[idx + 1:]:
            sim = lexical_score(atoks, f"{b.get('title', '')} {b.get('summary', '')}", b.get('title', ''))
            if sim >= 0.55:
                overlaps.append((a['id'], b['id'], clean_untrusted(a.get('title'), 55), clean_untrusted(b.get('title'), 55)))
    if overlaps:
        pair_txt = ', '.join(f"#{a}/#{b} ({ta} ↔ {tb})" for a, b, ta, tb in overlaps[:2])
        findings.append(f"Možný překryv článků znalostní báze ({len(overlaps)}): {pair_txt}")
        recommendations.append('Zvaž sloučení nebo vzájemné propojení překrývajících se průvodců.')

    corpus_blob = ' '.join(f"{a.get('topic', '')} {a.get('title', '')} {a.get('summary', '')}" for a in articles).casefold()
    missing_topics = [lbl for key, lbl in CORE_TOPICS.items() if key not in corpus_blob and lbl.casefold()[:5] not in corpus_blob]
    if missing_topics:
        findings.append('Chybějící nebo slabě pokrytá témata: ' + ', '.join(missing_topics[:4]))
        recommendations.append('Připrav vstupní český návod pro nepokryté oblasti a propoj ho s CYLAB Learning.')

    if not findings:
        findings.append('Znalostní báze a katalog kurzů nevykazují zastaralé zdroje ani zjevné mezery.')
        recommendations.append('Pokračuj v průběžné půlroční revizi odkazů a certifikačních podmínek.')

    summary = f"Analyzováno {len(articles)} publikovaných článků znalostní báze; nalezeno {len(outdated)} starších ověření zdrojů a {len(missing_topics)} nepokrytých oblastí."
    if store is not None:
        store.save_insight('knowledge', 'Údržba znalostí a kurzů', summary, findings, recommendations)
    return {'domain': 'knowledge', 'title': 'Údržba znalostí a kurzů', 'summary_cs': summary, 'findings': findings, 'recommendations': recommendations}


def analyze_security_clusters(*, observatory_store=None, learning=None, store=None):
    """Group recent Security Radar advisories by technology/CVE and map to published CYLAB learning resources."""
    findings = []
    recommendations = []
    items = observatory_store.latest('security', page=1, page_size=25) if observatory_store is not None else []

    by_tech = {}
    by_cve = {}
    for r in items:
        for t in (r.get('technologies') or '').split(','):
            t = t.strip().lower()
            if t == 'networking':
                t = 'network'
            if t in TECH_LABELS:
                by_tech.setdefault(t, []).append(r)
        for cve in _CVE_RE.findall(f"{r.get('title', '')} {r.get('summary', '')}"):
            by_cve.setdefault(cve.upper(), []).append(r)

    top_clusters = sorted(by_tech.items(), key=lambda x: len(x[1]), reverse=True)[:3]
    for tech, rows in top_clusters:
        findings.append(f"Klastr **{TECH_LABELS[tech]}**: {len(rows)} nedávných bezpečnostních hlášení.")
    multi_cve = [(cve, rows) for cve, rows in by_cve.items() if len(rows) > 1]
    if multi_cve:
        cve_txt = ', '.join(f"{cve} ({len(rows)}×)" for cve, rows in multi_cve[:3])
        findings.append(f"Opakovaná / aktualizovaná hlášení ke stejným CVE: {cve_txt}")
        recommendations.append('Zkontroluj aktualizovaná doporučení a vyhni se duplicitnímu zveřejnění.')

    # Associate top active technology cluster with verified published CYLAB learning resources
    if top_clusters and learning is not None:
        lead_tech = top_clusters[0][0]
        try:
            rel = learning.browse(query=lead_tech, page=1, page_size=3)
            if rel:
                titles = ', '.join(clean_untrusted(x.get('title'), 60) for x in rel[:2])
                recommendations.append(f"Propojit oblast {TECH_LABELS[lead_tech]} se zdroji CYLAB Learning: {titles}.")
        except Exception:
            pass

    if not findings:
        findings.append('V aktuálním okně Security Radaru nejsou aktivní shluky hlášení.')
        recommendations.append('Zkontroluj povolené zdroje Security Radaru v /observatory stav.')

    summary = f"Zpracováno {len(items)} posledních záznamů Security Radaru napříč {len(by_tech)} technologickými oblastmi."
    if store is not None:
        store.save_insight('security', 'Shluky Security Radaru', summary, findings, recommendations)
    return {'domain': 'security', 'title': 'Shluky Security Radaru', 'summary_cs': summary, 'findings': findings, 'recommendations': recommendations}


def analyze_community_gaps(*, intelligence=None, challenges=None, events=None, opportunities=None, store=None):
    """Use ONLY authorized aggregated counters (zero raw messages or PII) to highlight content/navigation gaps."""
    findings = []
    recommendations = []

    pub_challenges = len(challenges.listing('public', page=1)) if challenges is not None else 0
    pub_events = len(events.listing('public', 0, page=1)) if events is not None else 0
    pub_opps = len(opportunities.list('public', 0, page=1)) if opportunities is not None else 0

    if pub_events == 0:
        findings.append('Aktuálně nejsou vypsány žádné nadcházející veřejné akce ani workshopy.')
        recommendations.append('Zvaž vypsání vstupního workshopu nebo komunitního setkání přes /akce.')
    if pub_opps < 3:
        findings.append(f'Katalog příležitostí obsahuje pouze {pub_opps} aktivních položek.')
        recommendations.append('Doplň ověřené studentské soutěže, CTF nebo grantové výzvy.')
    if pub_challenges < 4:
        findings.append(f'Publikováno je {pub_challenges} praktických výzev.')
        recommendations.append('Rozšiř začátečnické výzvy v Linuxu a sítích v rámci Education Teamu.')

    if intelligence is not None:
        try:
            agg = intelligence.community_overview()
            if isinstance(agg, dict):
                active_props = agg.get('open_proposals', agg.get('proposals', 0))
                if active_props == 0:
                    findings.append('Sekce komunitních návrhů nemá žádné aktivní podněty.')
        except Exception:
            pass

    if not findings:
        findings.append(f'Veřejná nabídka je vyvážená ({pub_challenges} výzev, {pub_events} akcí, {pub_opps} příležitostí).')
        recommendations.append('Udržuj přehledné odkazy v /rozcestnik a /cylab bez zbytečných podkanálů.')

    summary = f"Souhrn publikované nabídky CYLAB: {pub_challenges} výzev · {pub_events} akcí · {pub_opps} příležitostí."
    if store is not None:
        store.save_insight('community', 'Komunitní nabídka a mezery', summary, findings, recommendations)
    return {'domain': 'community', 'title': 'Komunitní nabídka a mezery', 'summary_cs': summary, 'findings': findings, 'recommendations': recommendations}


def summarize_operational_health(*, health=None, workers=None, spark_cfg=None, store=None):
    """Explain existing WorkerHealth diagnostics for authorized administrators — zero privileged execution."""
    findings = []
    recommendations = []

    if health is not None and workers is not None:
        running = {name: bool(w.is_running()) for name, w in workers.items()}
        rep = health.report(running)
        failed = [k for k, v in rep.items() if v['state'] in ('failed', 'stale')]
        stopped = [k for k, v in rep.items() if v['state'] == 'stopped']
        disabled = [k for k, v in rep.items() if v['state'] == 'disabled']
        if failed:
            findings.append('Degradované nebo zaseknuté workery: ' + ', '.join(failed))
            recommendations.append('Zkontroluj logy a detail přes `/system kontrola` a ověř oprávnění/síť.')
        if stopped:
            findings.append('Zastavené aktivní workery: ' + ', '.join(stopped))
            recommendations.append('Ověř běh úloh po restartu služby.')
        if disabled:
            findings.append('Vypnuté moduly (záměrně): ' + ', '.join(disabled))
    else:
        findings.append('Diagnostika pracovních smyček není připojena.')
    if spark_cfg is not None:
        idx = spark_cfg.get('index') or {}
        findings.append(
            f"Spark: {'aktivní' if spark_cfg.get('enabled') else 'vypnuto'} · "
            f"broker: {spark_cfg.get('broker_state', 'unverified')} · "
            f"index: {idx.get('embedded', 0)}/{idx.get('total', 0)} · "
            f"rozpočet: {spark_cfg.get('calls_today', 0)}/{spark_cfg.get('daily_budget', 0)}"
        )
        if spark_cfg.get('enabled') and not spark_cfg.get('broker_healthy'):
            recommendations.append('Ověř sdílený CYRIS Spark admission broker (GET /internal/cylab-spark/v1/health) před dalším provozem.')

    if not findings:
        findings.append('Všechny povolené workery běží v normálním stavu bez chyb.')
    if not recommendations:
        recommendations.append('Není nutný žádný zásah správce.')

    summary = 'Operativní souhrn diagnostiky běhu (pouze čtení — bez automatických změn).'
    if store is not None:
        store.save_insight('operations', 'Provozní diagnostika', summary, findings, recommendations)
    return {'domain': 'operations', 'title': 'Provozní diagnostika', 'summary_cs': summary, 'findings': findings, 'recommendations': recommendations}
