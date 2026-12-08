# POLYGON 3.0 — Standalone Delivery Summary

Branch: `feature/3.0-product-completion` (PR #21 -> `integration/3.0`)

> Release gates in [RELEASE.md](RELEASE.md), [PRODUCT.md](PRODUCT.md), [QUALITY.md](QUALITY.md), [UPGRADE.md](UPGRADE.md) and [ACCEPTANCE.md](ACCEPTANCE.md) remain binding. Automated tests verify local correctness only; live staging verification and explicit owner sign-off are required before production cutover.

## Scope

Polygon 3.0 is delivered as a standalone single-application Discord platform. External integrations (CYRIS, CloudStack, CYLAB CTF, CzechCybertron) are out of current delivery scope and remain disabled by default.

## Implemented Standalone Modules

- **Polygon Guard & Moderation**: Configurable flood, duplicate-message spam, mention abuse, join-burst/raid, blocked/suspicious link and invite detection (off by default); evidence-based invite attribution; reversible per-channel slowmode containment; interactive incident and case queues; independent false-positive retraction; independent appeals and remedies; member history (`/moderace historie`).
- **Audit Centre & Retention**: 17 private bot-owned webhook streams, opt-in receipt-verified retention, uncertain-outbox reconciliation (`/system audit-overit` and Control Centre).
- **Community Desk**: Support, safety, collaboration and laboratory intake; urgent safety tickets allowed alongside routine tickets; team workload and priority queues; specialist routing with reversible consent; interactive `/ticket-fronta`, `/desk moje`, archive capacity management, and local note minimization.
- **Dynamic Voice**: Automatic room creation and reuse, public/locked/private modes, transactional ACL recovery (`action='acl'`), explicit member allow/deny/kick access, abandoned-room ownership claim, interactive owner control panel, crash-recovery channel adoption.
- **Editorial & Observatory**: Two-person review across Bulletin, Brief, Security Radar, Lab Journal, Events and Open Lab; interactive approve/schedule/return/revise/withdraw controls on queues and detail cards; blocked-delivery reconciliation and explicit undelivered closure.
- **Knowledge Engine**: Curated catalog with public-link and forum-post verification, interactive approve/return/revise/remove flows on search, queue, detail and own-submission lists.
- **Community Suggestions, Starboard & Events**: Direct interactive proposal intake from the forum panel, advisory voting, interactive staff review and lifecycle transitions, returned-proposal revision; Starboard Message Context Menu, author consent selector, interactive staff moderation queue; free community events with FIFO waitlists, native Discord event discovery, external opportunities catalog, and opt-in DM reminders.
- **Standalone Challenge Engine & Open Lab**: Structured topics, difficulty levels, prerequisites with cycle/retirement guards, curated learning paths, interactive browser, reviewer workbench, attempt inspection/withdrawal, voluntary scoreboard, and standalone Open Lab request workflow.
- **Onboarding, Navigator & Unified Control Centre**: Persistent welcome and service panels, multi-step self-role management with same-category continuation, context-aware `/polygon` Navigator with quick actions, and interactive 6-tab `/system centrum` Control Centre (panel resync, global permission check, Guard rule management, Audit activation/pause, retention preview & save, stopped worker restart, uncertain audit and blocked article recovery, Dynamic Voice activation).

## Operational Entry Points

- Fresh staging server installation: `installer/install.py` (with `--check`, `--allow-existing-members`, `--native-automod`).
- Backup & restore: `recovery.py` (`backup`, `verify`, `restore`, `inventory`).
- Offline migration rehearsal: `prepare_upgrade.py`.
- Read-only live REST preflight: `preflight.py`.
- Local staging launch: `start.py` / `run.py` / `compose.yaml` (see `.env.example` for standalone feature flags).
