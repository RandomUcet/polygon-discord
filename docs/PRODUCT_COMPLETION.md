# POLYGON 3.0 — Product Completion & Coordination Log

Branch: `feature/3.0-product-completion` (targeting `integration/3.0`, PR #19)  
Verified baseline commit: `242e7c1d6726ce50edbb849579eea4c581775c8e`  
Last updated: 2026-12-08

> All original release gates in [RELEASE.md](RELEASE.md), [PRODUCT.md](PRODUCT.md), [QUALITY.md](QUALITY.md) and [ACCEPTANCE.md](ACCEPTANCE.md) remain binding. Automated tests are evidence of local verification only, never live Discord acceptance or production release authorization.

---

## Status legend

- **IMPLEMENTED AND VERIFIED BY AUTOMATED TESTS** — Full feature logic and regression tests implemented and passing locally.
- **IMPLEMENTED BUT REQUIRES LIVE VERIFICATION** — Implemented and verified by automated tests, requiring real Discord staging / live endpoint verification per `ACCEPTANCE.md`.
- **INCOMPLETE** — Partially implemented or missing key product workflows; actively tracked for completion on this branch.
- **BLOCKED BY EXTERNAL DEPENDENCY** — Requires an external API contract, approved credentials, official artwork, or staging guild unavailable in this repository.

---

## Capability checklist

### 1. Polygon Guard & Moderation

| Capability | Status | Notes & Evidence |
|---|---|---|
| Flood & spam signal detection (rate + duplicate spam) | INCOMPLETE | Rate rule exists (`guard.py`); needs duplicate-message spam rule, deprecation of conflicting legacy `FloodGuard`, and broader mapped channel support. |
| Mention abuse detection (single + burst) | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | `guard.py` single-message threshold + `@everyone`/`@here`; adding cumulative burst detection & configurable cooldowns. |
| Join-burst & raid detection with participant metadata | INCOMPLETE | In-memory distinct join count exists; needs bounded participant metadata, account-age/coordinated signals, and invite-use attribution cache. |
| Coordinated abuse incident grouping & investigation | INCOMPLETE | Incident queue/detail exists (`guard_ui.py`); needs coordinated incident correlation, direct action buttons (Confirm/Dismiss/Retract/Link) on detail view, and per-member moderation history lookup. |
| Configurable anti-scam & suspicious-link classifier | INCOMPLETE | Exact/subdomain denylist exists (`guard_links.py`); needs bare domains, Discord invite-link detection, IP-literal/shortener/punycode-homoglyph heuristics, and configurable link policy (signal/warn/delete opt-in, conservative default). |
| Invite attribution (Discord API evidence-based) | INCOMPLETE | Currently logs invite create/delete only; implementing in-memory guild invite-use delta attribution on member join (bounded, honest when ambiguous/unavailable). |
| Configurable exemptions & protected roles | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Role/channel exemptions exist; fixing raw-ID rendering in `/guard vyjimky` and supporting per-rule exemption clarity. |
| Graduated configurable policies & false-positive retraction | INCOMPLETE | Signal + silent 24h auto-warning exists; needs direct moderator false-positive retraction for auto-warnings, repeat-offense policy clarity, and non-silent/visible member notice path. |
| Reversible raid containment & restart recovery | INCOMPLETE | Owner-only per-channel slowmode exists (`guard_containment.py`); fixing `/guard zpomalit` naming, adding authorized moderator/admin containment delegation, bulk public slowmode / guild invite-pause containment where Discord API allows, and safe restore/drift recovery. |
| Independent appeal & remediation workflows | INCOMPLETE | Appeal + remedy queue exists (`moderation_ui.py`); adding explicit active-timeout removal option on confirmed remediation and interactive case action buttons. |
| Audit streams, retention & uncertain outbox recovery | INCOMPLETE | 17 webhook streams + receipt retention exist; adding uncertain-outbox inspection/reconciliation and per-stream toggle/status diagnostics. |

### 2. Community Desk

| Capability | Status | Notes & Evidence |
|---|---|---|
| Support, security, collaboration & lab intake workflows | INCOMPLETE | 4 typed workflows exist; fixing 1-ticket cap so members can still file urgent `safety` reports alongside routine tickets, and structured intake prompts. |
| Team assignment, priorities & workload management | INCOMPLETE | Priority currently blocked on unclaimed tickets (`desk.py:149`); enabling triage prioritization on unclaimed tickets and per-staff workload breakdown. |
| Private specialist routing & consent withdrawal | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Opt-in consent + reversible withdrawal implemented; adding mid-case specialist escalation and case reclassification. |
| Actionable staff queues & user-facing case status | INCOMPLETE | Fixing `closable()` bug breaking `/ticket-info` and `Stav případu` on closed/archived tickets, state-aware `ClosePanel`, interactive `/ticket-fronta` (pagination, filters, closed/archived/stuck views), and `/desk moje` member discovery. |
| Archive capacity, configurable retention & reconciliation | INCOMPLETE | Owner-only single-ticket archive + hardcoded 90d note minimization exist; adding Admin archive delegation, configurable retention policy (explicit opt-in, never automatic destructive deletion without approved policy), explicit stuck-ticket ID diagnostics, and startup pending visibility. |

### 3. Dynamic Voice

| Capability | Status | Notes & Evidence |
|---|---|---|
| Auto room creation, reuse, rename, capacity & transfer | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Core flow exists (`voice.py`, `voice_ui.py`); improving friendly default room naming and abandoned-room ownership claim. |
| Public, locked & private room modes | INCOMPLETE | Only Public & Locked exist; adding Private (hidden) mode and owner self-connect overwrite to prevent owner self-lockout. |
| Explicit member access management (allow/deny/kick) | INCOMPLETE | `base_acl` currently rejects per-member overwrites; adding safe allowlisted member access management (allow/deny/kick) with preserved ACL validation. |
| Coherent interactive owner Control Panel | INCOMPLETE | Current `/voice panel` has only Lock/Unlock; adding full interactive panel (Rename modal, Limit modal, Public/Locked/Private selector, Allow/Deny/Kick, Transfer/Claim). |
| Ambiguous API recovery, restart & cleanup safety | INCOMPLETE | Pending settings reconciliation exists; adding unattached-channel adopt/reconcile recovery, Admin delegation for diagnostics/recovery, and Voice audit integration. |

### 4. Challenge Engine & Open Lab

| Capability | Status | Notes & Evidence |
|---|---|---|
| Structured categories, difficulty & prerequisites | INCOMPLETE | 6 topics & 3 levels exist (`challenges.py`); adding prerequisite challenge IDs, estimated time, aligned CYLAB categories, and curated learning paths/tracks. |
| Discovery, interactive browser & reviewer workbench | INCOMPLETE | Currently static embeds + numeric-ID slash commands; adding interactive Challenge Browser, Reviewer Workbench with Modal feedback, and returned-draft revision flow. |
| Progress, opt-in leaderboards & privacy | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Private progress & opt-in scoreboard exist; wiring into ChallengePanel and Audit stream, plus `validate_embed` protection. |
| Authorized Open Lab resource requests | INCOMPLETE | Currently only generic `/ticket` `lab`; adding structured lab resource request workflow linked to challenges/projects with explicit review & expiry metadata (no invented VM provisioning). |
| CYLAB CTF external integration boundary | BLOCKED BY EXTERNAL DEPENDENCY | Inspected `RandomUcet/intranet.cylab.local` (`src/modules/ctf/api/handler.ts`): CTF API requires browser session RBAC (`STUDENT`/`INSTRUCTOR`/`ADMIN`) with no read-only service API contract. Implementing clean disabled `CylabCtfBoundary` + documented required contract. |

### 5. Infrastructure Gateway

| Capability | Status | Notes & Evidence |
|---|---|---|
| CYRIS `/health` & `/health/ready` + CYLAB `/api/health` | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Verified against `CYRIS_v2` and `intranet.cylab.local` main; adding structured internal failure reason codes, safe logging, and tolerant proxy `Content-Encoding` handling. |
| Public GitHub release metadata | IMPLEMENTED BUT REQUIRES LIVE VERIFICATION | Fixed `CYRIS_v2` latest release check exists; adding structured adapter registry and rate-limited manual refresh. |
| CloudStack integration boundary | BLOCKED BY EXTERNAL DEPENDENCY | No verified CloudStack read-only health/status API contract or credentials exist in inspected repos; implementing structured explicitly-disabled adapter boundary with documented prerequisites. |
| CzechCybertron integration boundary | BLOCKED BY EXTERNAL DEPENDENCY | Inspected `RandomUcet/cybertron-defcon`: IP-restricted JZS OPS DEFCON board (`ALLOWED_CLIENT_IPS`), not a public CzechCybertron event schedule API. Implementing structured explicitly-disabled adapter boundary with documented prerequisites. |
| Admin/Infrastructure operator access & diagnostics | INCOMPLETE | Currently owner-only with no refresh button; adding mapped `Administrator`/`Infrastructure` read access and rate-limited refresh. |

### 6. Editorial & Community Systems

| Capability | Status | Notes & Evidence |
|---|---|---|
| Editorial (Bulletin, Brief, Security Radar, Lab Journal) | INCOMPLETE | Core approval & delivery exist; adding interactive queue/detail buttons, Modal revision with Cancel, blocked-article discard/recovery, and unified UX. |
| Observatory (CISA KEV, GitHub, Czech sources) | INCOMPLETE | KEV & GitHub feeds + weekly digest exist; adding interactive candidate picker, Modal digest creation, and approved Czech security feed contracts (NÚKIB/CSIRT.CZ) opt-in. |
| Knowledge Engine | INCOMPLETE | Core CRUD/review/forum link validation exist; fixing `public_link()` rejecting valid query/fragment URLs, adding interactive search/review UI, and synced archive forum panel. |
| Community Suggestions (`/napady`) | INCOMPLETE | Core voting/states exist; adding returned-proposal revision, interactive browse/vote UI, direct submit from `IdeasPanel`, and member reporting path. |
| Events & External Opportunities | INCOMPLETE | Core RSVP/waitlist/native events/opportunities exist; fixing 8-param opportunity command with Modal intake, fixing raw English states, improving DM reminder clarity, and adding interactive browse/register. |
| Starboard & Achievements | INCOMPLETE | Link-only Starboard & 7 private badges exist; adding Message Context Menu nomination, interactive consent/review buttons, REST batching optimization, and showing achievements in `/profil`. |
| Onboarding & Role Selection | INCOMPLETE | Persistent Welcome + role groups exist; upgrading Role Picker to fast multi-select/batch confirmation without 5-REST-call-per-role friction. |

### 7. Product Design, Control Centre & Platform Engineering

| Capability | Status | Notes & Evidence |
|---|---|---|
| Shared Polygon Design System & UI/UX overhaul | INCOMPLETE | Expanding `design.py` with reusable `ConfirmView`, `PaginatedSelectView`, semantic Czech state formatters, universal `PALETTE`/`command_links`/`validate_embed`, eliminating English state leaks and `/stav` dev jargon. |
| Unified Administration & Control Centre | INCOMPLETE | Building interactive `/system centrum` tabbed Control Centre with Admin delegation, runtime flags visibility, unified Pending Operations Hub (fixing `voice_pending`/`audit_outbox`/`notices`/`digests` blind spots), Capacity & Storage, Worker diagnostics, and `/system panely-obnovit`. |
| Platform reliability, migrations, backup & recovery | INCOMPLETE | Fixing `test_staging_launch.py` macOS path resolution, fixing `recovery.py` `INVENTORY` drift (`digests`, `observatory_*`, `voice_pending`), adding SQLite `busy_timeout`/schema version helpers, and keeping `Dockerfile` + `package_candidate.py` synchronized. |
| Official brand assets (avatars, banners, illustrations) | BLOCKED BY EXTERNAL DEPENDENCY | Provisional assets only; final official brand artwork remains pending owner delivery. |
| Live Discord staging & desktop/mobile visual acceptance | BLOCKED BY EXTERNAL DEPENDENCY | Requires human-operated staging guild (`ACCEPTANCE.md` 31 scenarios) and real desktop/mobile clients; never run live mutations from automated tests. |

---

## Current implementation priorities

1. **Batch 1 (In Progress):** Baseline checklist + platform bug fixes (`test_staging_launch.py` macOS fix, `recovery.py` inventory drift fix, SQLite connection defaults).
2. **Batch 2:** Polygon Guard & Moderation completeness (false-positive retraction, interactive incident/case actions, `/moderace historie`, active timeout removal option in `/moderace naprava`, invite-use attribution tracker, anti-scam link/invite/homoglyph classifier, delegated raid containment, audit outbox reconciliation).
3. **Batch 3:** Dynamic Voice & Community Desk completeness (Voice Private mode + allow/deny/kick + full owner panel + claim/adopt recovery; Desk `closable()`/state-aware `ClosePanel` fix + safety-ticket exception + `/desk moje` + unclaimed triage priority + interactive `/ticket-fronta` + mid-case specialist consent + archive/retention lifecycle).
4. **Batch 4:** Challenge Engine & Open Lab (learning paths, prerequisites, returned-draft revision, interactive browser & reviewer workbench with Modal feedback, structured Open Lab requests, CYLAB CTF disabled boundary + documented contract).
5. **Batch 5:** Infrastructure Gateway & Editorial/Community workflows (Gateway diagnostics/adapters/refresh; Editorial/Observatory/Knowledge/Culture/Events/Opportunities/Starboard/Onboarding interactive UX & bug fixes).
6. **Batch 6:** Comprehensive UI/UX Overhaul & Unified `/system centrum` Control Centre (shared UI kit in `design.py`, zero English state leaks, universal `validate_embed`/`command_links`, unified Pending Operations Hub, Admin delegation, `/system panely-obnovit`).
7. **Batch 7:** Final verification, packaging/Docker sync, documentation update, and PR to `integration/3.0`.

---

## External dependencies & missing contracts

1. **CYLAB Intranet CTF (`RandomUcet/intranet.cylab.local`)**: Inspected `src/modules/ctf/api/handler.ts` and `src/modules/ctf/types.ts`. All `/api/modules/ctf/*` routes require browser session authentication via `requireApiRoles(["STUDENT", "INSTRUCTOR", "ADMIN"])`. Required external contract before enabling sync: a dedicated read-only service endpoint (e.g. `GET /api/integrations/polygon/ctf/catalog` with scoped bearer service token, returning only active public challenge metadata without flags or student PII).
2. **CloudStack**: No verified read-only API endpoint or repository contract exists in `RandomUcet` repositories. Adapter boundary remains explicitly disabled.
3. **CzechCybertron**: Inspected `RandomUcet/cybertron-defcon` — this is an IP-restricted JZS OPS Center DEFCON panel (`ALLOWED_CLIENT_IPS`), not a public CzechCybertron event schedule API. Adapter boundary remains explicitly disabled until an approved public event feed contract is provided.
4. **Official brand artwork**: Pending owner-approved final visual assets.
5. **Live staging guild & production cutover**: Requires owner-confirmed staging guild per `ACCEPTANCE.md` and explicit owner sign-off per `RELEASE.md`.

---

## Independent work ChatGPT can perform in parallel

- Independent security & authorization review of every new/modified interactive view and command (verifying fresh REST role/owner checks, cross-user component rejection, own-case exclusion, and fail-closed defaults).
- Cross-module defect hunting on `feature/3.0-product-completion` commits against `ACCEPTANCE.md` scenarios (DE-01..DE-04, MO-01..MO-06, VO-01, CH-01, ED-01..ED-02, KN-01, CO-01..CO-03, IN-01).
- Czech copy & mobile/desktop embed density review once UI/UX overhaul commits land.
- Verifying `docs/ACCEPTANCE.md` and `docs/RELEASE.md` traceability after final batch pushes.

---

## Changed architectural decisions & test evidence

*(Updated continuously with each completed implementation batch.)*
