# POLYGON 3.0 — Consolidation quality review

Scope: integrated head 3e586e76, cumulative feature stack. Source review, not live staging evidence. All original release gates remain in force.

## Product standard

One application, one coherent service experience. A module is not complete because it imports or has green unit tests. Every exposed workflow needs discoverable entry points, comprehensible Czech guidance, empty/error states, recovery, authorization at execution time, preserved existing IDs, predictable retention and desktop/mobile evidence. No placeholders presented as actual data. No standalone module release.

## Concrete integration findings

| Severity | Finding and source | Required resolution/evidence |
|---|---|---|
| P0 | bot.py setup accepts standing Administrator; its required-permissions list predates self-role, timeout and voice operations. | Global preflight PR #13 and owner-only scoped Administrator-free projection PR #14 implemented; real member/target hierarchy, thread/webhook access, operational health and least-privilege staging still required. Do not remove live privileges blindly. |
| P0 | run.py holds one local state lock but has no consistent all-database backup/restore manifest or rollback validation. | Offline backup/verify/restore and legacy migration fixture implemented in recovery.py (PR #12); full live migration, rollback drill and backup operational policy remain required. Never commit state or tokens. |
| P0 | docs/DESK.md and bot.py: retained closed rooms count toward the 40-channel limit, and existing thread/webhook access is not live verified. | Approved retention/archival strategy and live ACL matrix including closed channels and existing threads. |
| P0 | No staged ordinary-member, moderator, editorial, education and owner end-to-end evidence yet. | Use isolated guild and actual Discord desktop/mobile clients; record redacted results. |
| P1 | bot.py help_command has accumulated 13+ sections; Observatory help is limited by is_staff although Research and Media & Design can use it. | Shared interactive /polygon and /napoveda implemented in PR #13, with channel visibility and role-aware discovery (advisory only). Live UX and full shared authorization remain required. |
| P1 | bot.py status_command reports gateway and basic desk only; no actual CYLAB/CYRIS/intranet telemetry. | Truthful per-service readiness and last-success timestamps; disabled integrations explicitly unavailable. |
| P1 | bot.py setup rewrites the existing ticket panel after author check alone; other seed panels preserve unknown components. | Known author/title/footer and component shape guard added in PR #13; unknown custom components, extra embeds, content and attachments preserved. Manual edits within a known embed shape are not detected; live migration review remains required. |
| P1 | Community, moderation, events, knowledge and challenges have separate access checks and different freshness guarantees. | Shared authorization test matrix and explicit role-drift, member-screening and cross-guild denial tests. |
| P1 | Events reminders, Observatory digests, specialized desk routing, actual lab challenge provisioning, external opportunities, recognition and integrations remain incomplete. | Close these scopes against PRODUCT.md, not against number of merged PRs. |
| P1 | Review/publish operations persist sensitive metadata; no final retention and erasure policy. | Owner-approved retention, deletion and backup handling, minimal evidence fields. |
| P2 | start.py previously accepted any discord.py 2.x despite requirements >=2.6. | Fixed in this review: version check now requires 2.6+ and <3. Runtime smoke and old venv upgrade verification still needed. |
| P2 | Shared embed function sets footer/color but does not constitute a complete design system. | Approved assets, common copy/layout conventions and screenshot review, including long labels, empty states and overflow. |

## Next integration sequence

1. Remaining product modules: real adapters and community recognition; no simulated infrastructure metrics.
2. Platform operations: consistent state backup/restore, migration verification, explicit service configuration, safe reconciliation.
3. Shared UX and capability model: primary navigation, native discovery, accessible Czech copy, message identity and component preservation.
4. Integration and live staging: all roles, failed REST operations, reconnect, scoped bot privileges, real source feeds, load and retention.
5. Owner review of screenshots, scope and rollback evidence; only then stable 3.0.

This document does not mark any existing release gate as satisfied.

## Editorial and ticket authorization increment

Editorial preview, confirmation, detail, withdrawal, queue and scheduled send now use a shared fresh REST snapshot of guild ownership, member role IDs and current channel overwrites. Unknown roles, pending/timed-out actors, wrong target and missing bot send/embed/read permissions fail closed. Independent author/reviewer check at dispatch. No automatic resend. Discord cannot make read and mutation atomic; live role-drift evidence remains necessary. Ticket opening and existing-open ACL checks now use fresh requester and exact open ACL, read back new channel before intake content; case state changes check exact open ACL. Closed ACL detection already correctly distinguished open and closed before this increment. Timeout members retain access to private help intake intentionally; moderation state changes deny timed-out actors. Other shared authorization, retention and staging gates remain.

Moderation authorization increment: final staff/target/bot verification now uses fresh ownership, raw REST member role IDs and current role definitions; unknown roles, missing protected mappings and mismatched identities deny action. Bounded timeout and cancellation persist uncertain outcome. Actual live hierarchy/race verification remains open.
