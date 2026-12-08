# POLYGON 3.0 — Product Completion & Coordination Log

Branch: `feature/3.0-product-completion` (targeting `integration/3.0`, PR #19)  
Verified baseline commit: `242e7c1d6726ce50edbb849579eea4c581775c8e`  
Last updated: 2026-12-08

> All original release gates in [RELEASE.md](RELEASE.md), [PRODUCT.md](PRODUCT.md), [QUALITY.md](QUALITY.md) and [ACCEPTANCE.md](ACCEPTANCE.md) remain binding. Automated tests verify local correctness and regression safety only; live staging verification and explicit owner sign-off remain required before any production upgrade.

---

## Status legend

- **IMPLEMENTED AND VERIFIED BY AUTOMATED TESTS** — Core logic and automated regression tests implemented and passing locally.
- **IMPLEMENTED BUT REQUIRES LIVE VERIFICATION** — Implemented and verified by automated tests, requiring real Discord staging / live endpoint verification per `ACCEPTANCE.md`.
- **INCOMPLETE** — Partially implemented or missing key product workflows.
- **BLOCKED BY EXTERNAL DEPENDENCY** — Requires an external API contract, approved credentials, official artwork, or staging guild unavailable in this repository.

---

## Capability checklist

### 1. Polygon Guard & Moderation

| Capability | Status | Notes & Evidence |
|---|---|---|
| Flood & duplicate-message spam protection | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Configurable `flood` + new `spam` rule (in-memory SHA-256 normalized-text hashing, zero content persisted, off by default); legacy `FloodGuard` suppressed when `flood` rule is enabled. |
| Mention abuse protection | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | `guard.py` + `guard_ui.py` configurable mention threshold, `@everyone`/`@here`, cooldowns, optional opt-in local warning. |
| Join-burst & raid detection with metadata | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Tracks distinct joins in window + non-PII aggregate metadata (`new_accounts` <7d, exact single-delta invite attribution when `manage_guild` is available). |
| Invite attribution (Discord API evidence-based) | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | `InviteTracker` (`guard.py`) caches guild invite usage deltas in memory, attributes only on exact single `+1` delta, marks ambiguous/unavailable honestly without storing invite URLs. |
| Configurable anti-scam & suspicious-link classification | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | `guard_links.py:classify_links` + `invites` rule (`/guard pozvanky`) detecting blocked domains, Discord invites, IP-literal URLs, punycode/IDN and URL shorteners offline (zero remote fetch, opt-in behind `POLYGON_GUARD_LINKS=1`). |
| Configurable exemptions & protected roles | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Role/channel exemptions rendered with readable `<@&id>`/`<#id>` mentions in `/guard vyjimky`; protected staff roles enforced via fresh REST role snapshots. |
| Graduated policies & direct false-positive retraction | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Independent moderator retraction (`Guard.retract_false_positive`, `/guard falesny-poplach`, and interactive detail button) atomically invalidates linked automatic warnings (`warning_invalidated` + `false_positive_retracted`). |
| Reversible raid containment & restart recovery | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Fixed Czech command `/guard zpomalit` + translated `CONTAINMENT_STATES`, per-channel slowmode with readback verification, restart uncertainty and external drift acknowledgment (`ponechat:true`). Full ACL lockdown intentionally out of conservative default scope. |
| Incident investigation, interactive queues & member history | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Interactive action buttons on Guard incident detail (`Potvrdit bez sankce`, `Nepotvrzeno`, `Falešně pozitivní`) and Moderation case detail (`Podat odvolání`, `Uznat/Potvrdit odvolání`, `Dokončit nápravu`); added `/moderace historie <clen>` (`Moderation.member_history`). |
| Independent appeal & remediation workflows | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Independent appeal decision + remedy queue (`warning_invalidated` / verified `timeout_inactive`), with Czech audit event labels (`EVENT_NAMES`). Automatic Discord timeout clearing remains intentionally manual to prevent clearing unrelated timeouts. |
| Audit streams, retention & uncertain outbox recovery | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | 17 private webhook streams, receipt-verified retention (opt-in), Czech state labels in `/system audit`, and owner reconciliation `/system audit-overit` (`AuditStream.resolve_uncertain`). |

### 2. Community Desk

| Capability | Status | Notes & Evidence |
|---|---|---|
| Support, security, collaboration & lab intake workflows | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Urgent `safety` tickets are no longer blocked by an unrelated open routine (`support`/`lab`/`collab`) ticket; non-safety 1-open-ticket cap preserved. |
| Team assignment, priorities & workload management | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Transactional claim/release/state/priority/transfer (`desk.py`) + new `Desk.workload()` team breakdown & actionable pending-operation IDs in `/desk prehled`. |
| Private specialist routing & consent withdrawal | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Explicit opt-in consent, exact ACL verification, reversible `/desk odvolat-souhlas`, and safe `case_embed()` rendering while consent withdrawal is pending. |
| Actionable queues & user-facing case status | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Fixed `closable()` bug via `readable_ticket()` so `Stav případu` and `/ticket-info` work on closed/archived tickets; `ClosePanel.reopen` pre-validates access/archive state; added `/desk moje` (`Desk.by_owner()`); upgraded `/ticket-fronta` to interactive pagination/filter buttons. |
| Archive capacity, retention & reconciliation | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Owner-controlled archive (`40` children limit), explicit note holds & 90-day local note minimization, explicit pending ID visibility in `/desk prehled` and Control Centre. Global destructive channel deletion remains disabled pending approved retention policy. |

### 3. Dynamic Voice

| Capability | Status | Notes & Evidence |
|---|---|---|
| Auto creation, reuse, rename, capacity & transfer | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Automatic creation/move, reuse of existing room, pending-edit safe rename/limit/transfer, plus `/voice prevzit` (`claim_abandoned`) when owner leaves while others remain. |
| Public, locked & private room modes | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Added `private` (hidden) mode (`voice_rooms.mode`, `/voice rezim`, Control Panel button) with owner self-connect overwrite to prevent self-lockout; legacy ACL shape preserved for default rooms. |
| Explicit member access management | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Added `voice_access` table (`recovery.py` inventory tracked) and `/voice pristup` (`allow`/`remove`/`deny`/`kick`) with owner/admin protection and exact ACL validation; untracked custom overwrites remain strictly protected. |
| Coherent interactive owner Control Panel | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Upgraded `/voice panel` with Lock, Unlock, Private Mode, Rename Modal, and Limit Modal buttons (preserving `children[0]`/`children[1]` order). |
| Ambiguous API recovery, restart & cleanup safety | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Reconciles `name`/`limit`/`lock`/`mode` via `/voice overit-zmenu`, added owner `/voice pripojit-kanal` to adopt verified unattached channels after crash, and surfaced `voice_pending` in Control Centre. |

### 4. Challenge Engine & Open Lab

| Capability | Status | Notes & Evidence |
|---|---|---|
| Structured categories, difficulty & prerequisites | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Expanded `TOPICS` to include `web`, `crypto`, `reverse` (aligned with CYLAB CTF); added `prerequisite` enforcement with cycle prevention, `external_platform`, `external_ref`, and `revision`. |
| Curated educational learning paths | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Added 4 structured `PATHS` + `Challenges.path_progress()` + `/vyzvy trasy` showing per-path completion and next unlocked challenge. |
| Interactive discovery, submission, grading & draft revision | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Interactive Select + pagination in `/vyzvy prehled`, interactive Reviewer Workbench with Modal feedback in `/vyzvy fronta` and `/vyzvy reseni`, returned-draft revision via `/vyzvy upravit`, and `validate_embed()` protection. |
| Authorized Open Lab resource requests | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Added `lab_requests` table (`recovery.py` tracked) and `/vyzvy lab` (`request`/`mine`/`queue`/`status`) with independent staff review and honest disclaimer (no fake VM provisioning). |
| CYLAB Intranet CTF integration | BLOCKED BY EXTERNAL DEPENDENCY | Verified `RandomUcet/intranet.cylab.local` (`src/modules/ctf/api/handler.ts`): all CTF routes require browser session RBAC (`STUDENT`/`INSTRUCTOR`/`ADMIN`). Implemented explicitly disabled `CylabCtfBoundary` documenting the exact required read-only service contract. |

### 5. Infrastructure Gateway

| Capability | Status | Notes & Evidence |
|---|---|---|
| CYRIS `/health`, `/health/ready`, CYLAB `/api/health`, GitHub release | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Added safe server-side failure logging (exception type only, zero secrets/URLs), 60s rate-limited manual `refresh_now()` + interactive `Obnovit kontrolu` button on `/system infrastruktura`. |
| CloudStack integration boundary | BLOCKED BY EXTERNAL DEPENDENCY | No verified CloudStack read-only API contract or credentials exist in inspected repositories; exposed in `ADAPTER_BOUNDARIES` as explicitly disabled. |
| CzechCybertron integration boundary | BLOCKED BY EXTERNAL DEPENDENCY | Inspected `RandomUcet/cybertron-defcon`: IP-restricted JZS OPS Center DEFCON panel (`ALLOWED_CLIENT_IPS`), not a public event schedule API; exposed in `ADAPTER_BOUNDARIES` as explicitly disabled. |

### 6. Editorial & Community Systems

| Capability | Status | Notes & Evidence |
|---|---|---|
| Editorial (Bulletin, Brief, Security Radar, Lab Journal) | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Added interactive Select in `/redakcni-fronta` & `/moje-clanky`, Cancel button on `RevisionDecision`, and `Editorial.discard_blocked()` via `/redakcni-overit neodeslano:true` so genuinely undelivered blocked articles can be closed and revised. |
| Observatory | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Added interactive Select in `/observatory fronta` opening candidate detail & draft modal directly. |
| Knowledge Engine | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Added interactive Select + pagination on `/znalosti hledat`, `/znalosti moje`, and `/znalosti fronta` + `validate_embed()`. |
| Community Suggestions (`/napady`) | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Added `Culture.revise()` + `/napady upravit` (prefilled Modal for returned proposals) + interactive Select + pagination opening Vote view directly. |
| Events & External Opportunities | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Fixed raw English states (`OPP_STATES`), added Cancel button on opportunity confirmation, interactive Select menus on `/akce prehled`/`moje`/`fronta` and `/akce prilezitosti`, plus `validate_embed()`. |
| Starboard & Achievements | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Added Discord Message Context Menu `Nominovat do Starboardu`, per-call channel caching to eliminate N+1 `fetch_channel` calls, interactive author consent selector on `/oceneni moje`, and private achievements summary in `/profil`. |

### 7. Product Design, Control Centre & Platform Engineering

| Capability | Status | Notes & Evidence |
|---|---|---|
| Polygon Design System & UI/UX overhaul | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Added `safe_text`, `status_badge`, `empty_embed`, `error_embed` to `design.py`; eliminated raw English state leaks across Guard, Containment, Audit, Moderation and Opportunities; cleaned `/stav` copy; upgraded `@bot.tree.error` with typed Czech error guidance. |
| Unified Administration & Control Centre | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Added interactive 6-tab `/system centrum` (Health/Flags, Pending Ops Hub across all 8 stores including `voice_pending`/`audit_outbox`/`notices`/`digests`, Workers with `last_error`, Capacity & SQLite sizes, Security/Audit/Retention, Integrations/Open Lab) with fresh REST verification for Owner and scoped `Administrator` role; added owner-only `/system panely-obnovit`. |
| Platform engineering, inventory & cross-platform reliability | IMPLEMENTED AND VERIFIED BY AUTOMATED TESTS | Fixed macOS symlink failure in `test_staging_launch.py`; fixed `recovery.py` `INVENTORY` drift across all 8 SQLite databases (including `voice_access` and `lab_requests`) with zero unclassified tables verified by `test_inventory_matches_all_initialized_stores_with_zero_unclassified`; added `core.connect_sqlite()` resilience helper. |
| Official brand assets | BLOCKED BY EXTERNAL DEPENDENCY | Provisional artwork only; official brand assets pending owner delivery. |
| Live staging guild & desktop/mobile acceptance | BLOCKED BY EXTERNAL DEPENDENCY | Requires human-operated staging guild per `ACCEPTANCE.md` (31 scenarios) and explicit owner sign-off per `RELEASE.md`. |

---

## Changed architectural decisions

1. **Additive schema evolution with strict inventory parity:** Every new table/column (`guard_incidents.meta`, `voice_rooms.mode`, `voice_access`, `challenges.prerequisite/path/external_platform/external_ref/revision`, `lab_requests`) is additive, preserves existing IDs and legacy databases, and is tracked in `recovery.py:INVENTORY` with an automated regression test asserting zero unclassified tables across all 8 SQLite stores.
2. **Conservative security invariants preserved:** `knowledge.public_link` and `opportunities.public_link` retain their strict query/fragment-free HTTPS policy; `Desk.triage()` retains its claimed-case accountability rule; Moderation automatic timeout clearing remains manual; default Guard rules and retention stay off until explicitly enabled; standing `Administrator` is never required.
3. **Scoped Administrator delegation for read-only Control Centre diagnostics:** Mapped `Administrator` role holders (verified via fresh REST `fetch_roles` + raw `_roles`) can inspect `/system centrum` operational tabs without gaining owner-only mutating actions (`panely-obnovit`, `audit-aktivovat`, `retence`, `infrastruktura` refresh).
4. **Honest integration boundaries:** Rather than inventing telemetry or bypassing session RBAC on `intranet.cylab.local`, `CylabCtfBoundary` and `gateway.ADAPTER_BOUNDARIES` expose verified disabled states and exact external contract prerequisites.

---

## Automated test & packaging evidence

Executed locally in Python 3.12 (`.venv`, matching CI matrix):
- Full unit test suite (`python -m unittest discover -s . -p 'test_*.py'`): **803 tests passing, 0 failures, 0 errors**.
- Installer test suite (`python -m unittest discover -s installer`): **14 tests passing, 0 failures, 0 errors**.
- Runtime smoke (`python scripts/smoke_runtime.py`): **34 guild commands (33 slash commands/groups + 1 Message Context Menu), all 6 persistent views, and Desk embed validated**.
- Bytecode check (`python -m compileall -q bot.py core.py experience.py start.py installer`): **Passed**.
- Commit-bound packaging (`scripts/package_candidate.py build` + `verify` for both development and preview archives): **Passed** (100 files development / 124 files preview, zero missing runtime files).

---

## Independent work ChatGPT can perform next

1. **Cross-module security & authorization audit** of new interactive views (`guard_ui.incident_view`, `moderation_ui.detail_view`, `navigator_ui.register_control_centre`, `voice_ui` access/claim, `challenge_ui` lab/reviewer workbench, `recognition_ui` context menu/consent).
2. **Staging acceptance execution support** mapping each newly added workflow (`/system centrum`, `/system panely-obnovit`, `/system audit-overit`, `/guard falesny-poplach`, `/guard pozvanky`, `/moderace historie`, `/desk moje`, `/voice rezim`/`pristup`/`prevzit`/`pripojit-kanal`, `/vyzvy trasy`/`upravit`/`lab`, `/napady upravit`, Starboard context menu) into `docs/ACCEPTANCE.md` evidence records once the owner runs live staging.
3. **External contract follow-up** with the owner on `RandomUcet/intranet.cylab.local` (adding the read-only service catalog endpoint for CYLAB CTF) and any future CloudStack / CzechCybertron public event feed contracts.
