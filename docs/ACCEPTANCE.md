# CYLAB — live acceptance protocol

Status: NOT EXECUTED. This protocol supplements RELEASE.md and PRODUCT.md, not a waiver. Test one exact candidate commit and its archive. Use a separate guild, separate installer maps and data, same application, with the old bot stopped before starting any gateway runtime. Never copy production member data into staging. Explicitly confirm staging guild ID; do not use the production guild 1579192544305221632. No live credentials or screenshots containing private information in Git. Synthetic accounts/fixtures only, human-operated Discord clients (no self-bots). Use actual desktop and mobile clients.

## Roles and evidence

O = owner; A = mapped Administrator role **without** Discord Administrator; M = moderator; CM = Community Manager; D = Directorate; E = editorial team member; L = education/challenge reviewer; U and V = two distinct ordinary members; B = the bot with scoped rights. Confirm the role inventory and exact guild ID before any action. Test optional member/content intent separately, only when authorized; default runtime requires neither. Capture candidate SHA, UTC time, scenario ID, actor role, expected/observed result, PASS/FAIL/BLOCKED, redacted screenshot or local log reference. No tokens, invite codes, ticket text, private IDs, or webhook URLs in evidence committed to Git. A missing scenario is NOT RUN, never PASS. Any change to candidate code invalidates affected evidence; repeat affected and regression scenarios. Confirm cleanup of synthetic records separately; no blanket purge.

## Live matrix

| ID | Actor | Steps and required observation |
|---|---|---|
| PL-01 | O/B | Run verified snapshot preflight; record findings. Start candidate only on staging, check startup and guild-scoped command sync. No global command mutation or production activity. |
| PL-02 | O/B | Restart twice with same staging maps and data. Existing object/message IDs remain stable, no duplicate panels or workers. |
| PL-03 | O/B | Back up staged data, verify and rehearse upgrade on separate copy; compare representative ticket, sanction, event, article and challenge records; run offline aggregate inventory and verify privacy/age/hold counts; restore original snapshot and compare hashes. |
| PL-04 | O/B | Review projected permissions, then stage scoped privileges without standing Administrator. Repeat all positive and negative operations; permission audit is not proof by itself. |
| UX-01 | U/V | Welcome, directory, /zacni, /polygon, /napoveda; verify Czech copy, navigation, actual command mentions and private response on desktop and mobile. |
| UX-02 | U | /role and /profil: add/remove allowed profile role; verify no rights change beyond profile. Attempt privileged role, cross-user component and stale selection; denied. |
| UX-03 | M/E/O | Compare Navigator team and Control Centre visibility; owner-only links absent for ordinary roles; refresh after role revocation. |
| DE-01 | U/V/M/CM/D | Open each of the four ticket types with synthetic text. Verify scope-2 base staff by service: Administrator, Moderator and Community Manager for all; Directorate additionally for support/collaboration, not lab/safety. For new lab cases test explicit Infrastructure consent and no-consent paths; verify legacy scope-1 tickets keep their original ACL and recorded specialist routing, including legacy collaboration consent. Withdraw recorded specialist consent in open/closed synthetic cases, verify exact removal, retained requester/base access, assignment reset and no blind retry. Test safety moderation linkage with independent current moderator and deny unauthorized access. Verify another member cannot see or operate cases. One stable open routine and one stable open safety case per requester may coexist; reject another in the same lane. No intake before verified channel ACL and registration. |
| DE-02 | M/A | Claim, change state/priority, transfer to current staff. Attempt transfer to ordinary or timed-out member; denied. Revoke staff role before confirmation; denied. |
| DE-03 | U/M/CM/D | Close and reopen the same ticket as requester, assigned resolver or strictly higher scoped supervisor; deny unrelated or equal-rank actor and owner without workflow authority. Preserve message ID; closed member cannot send, react or create/write threads; test actual existing thread and webhook access. Reopening with another active ticket in the same lane is denied; separate stable safety/routine lane is permitted. |
| DE-04 | A/O/CM/D | Induce permission failure during closure on synthetic ticket, verify pending status and scoped reconciliation via /desk overit; no blind retry. Owner-only archive infrastructure activation, then scoped-supervisor confirmed move/return of closed case without ID/ACL changes. Exercise full destination, foreign webhook and ambiguous move reconciliation; deny owner without workflow authority for operational actions. Verify owner-only aggregate occupancy including non-ticket children and missing/pending counts; full active category denies creation. Preview and confirm local note minimization on synthetic 90-day archived non-safety ticket, protect held/linked/pending cases, no Discord edit. Test explicit removal of eligible closed case and retained local evidence; protect safety/held/linked cases. Confirm finite capacity and approved retention before acceptance. |
| MO-01 | M/U | Warn and timeout synthetic ordinary member; confirm hierarchy and explicit confirmation. Attempt action against owner/staff, self and higher roles; denied. Revoke actor role or add protected target role after preview; fresh role IDs must deny confirmation. Verify wrong readback identity and cancelled timeout stay uncertain using controlled fixtures. |
| MO-02 | U/M/A | Submit appeal; original actor cannot adjudicate own action; independent review records result without pretending to undo timeout. Accepted appeal enters remedies queue; independently confirm warning invalidation, reject active timeout, verify inactive timeout without Discord mutation, deny duplicate or original actor, and check member-visible result. |
| MO-03 | O/U/M | Activate audit in staging, verify 17 owned webhook destinations and read-only staff policy. Trigger sample events; verify no message contents or secrets; tamper ACL or add foreign webhook, delivery stops. |
| MO-04 | O/U/M | Configure flood, mass mention and join burst in synthetic channels. Check threshold, cooldown, exemptions, incident review, default no sanctions and explicit warning mode. No live raids or real spam campaigns. Owner confirms synthetic raid and explicitly applies bounded slowmode to a public staging channel; verify restore, drift and ambiguous response without repeating mutations. Explicitly acknowledge independently changed slowmode via ponechat:true; verify no channel edit and released containment slot. |
| MO-05 | O/U | Enable content intent only if approved; synthetic reserved .example domain denylist and benign links; test exact/subdomain match, no URL visit, no private text capture. Restore default policy. |
| MO-06 | O | Preview retention; use synthetic aged receipts only. Verify exact owned webhook deletion, pinned/held/untracked/uncertain rows preserved. Also preview and explicitly minimize a synthetic dismissed incident aged 90 days; deny moderator, held, linked and containment-associated records. Verify audit event and unchanged source copies. Do not delete real member data. |
| ED-01 | E/M | Draft sourced article, independent approval, scheduled publication in staging. Remove reviewer role before send; block. Check no duplicate send after ambiguous failure or restart. Owner positively reconciles exact delivered message; reject mismatched message or revision. |
| ED-02 | E | Enable approved feed, verify real source response or clear disabled/unavailable state, dedup and reviewed draft; malformed response and timeout covered with controlled fixture. Use /observatory tyden and digest for a source-bound weekly selection, stale source denial, cross-feed denial, independent approval and no duplicate per feed/week. |
| KN-01 | U/E | Submit resource with attribution and explicit consent; independent review, accent-insensitive search, duplicate link handling, removal and private pending items. Return and revise under same ID, reject stale approval, confirm rights review, test current public forum post and reject foreign/private thread links. |
| CO-01 | U/V/M | Suggest, review, vote once, decide, withdraw; no private data leaked. Test limits and denied unauthorized review. |
| CO-02 | U/E/O | Prepare and review event, register/waitlist/leave, promotion and cancellation, optional private reminder, disabled DM handling; Verify external free opportunity draft, independent confirmation, official link, expiry and withdrawal; no Polygon registration. Verify native event discovery (scheduled/active, public voice/stage and external event, private/foreign/cancelled excluded, unavailable error, no registration or mutation). |
| CO-03 | U/V/M | Starboard nomination threshold, author consent, independent review, edited-message revalidation, withdrawal; private achievement/scoreboard opt-in and no access escalation. |
| VO-01 | U/V/O | Activate dedicated voice category, join/create, rename, limit, transfer and empty-room cleanup; preserve unmanaged rooms, test reconnect and owner departure. |
| CH-01 | L/U/V | Curated authorized lab challenge, independent review, private rubric, submission and grading; rejected duplicate or excessive attempts; opt-in scoreboard. Verify no real production access and document lab provisioning availability. |
| IN-01 | O | Check actual configured CYRIS/intranet/GitHub endpoints or explicit disabled state. Verify stale/error states, no fake metrics or leaked secrets. Record CYLAB/CzechCybertron coverage separately. |
| AU-01 | O/U | Weekly/monthly aggregate digests opt-in, actual private delivery on a controlled boundary; no prior-owner delivery or public fallback; event DMs and blocked DMs observed separately. |
| QA-01 | O/B | Disconnect/reconnect, controlled API failure, rate-limit and duplicate-interaction fixtures; verify workers recover and pending remote mutations are not blindly repeated. |
| QA-02 | O | Review all representative forms, messages, error and empty states on both clients. Approved graphics only, preserve custom panel edits; capture evidence. |
| RL-01 | O | Compare actual installed 1.0 snapshot with verified candidate, rehearse rollback without changing Discord, record server-side rollback actions separately. |
| RL-02 | O | Approve full scope or explicitly renegotiate outstanding items, privacy/retention policy, reviewed evidence and exact artifact/commit. Only then authorize one production upgrade. |

## Unresolved functional work (not just live QA)

- Desk: explicit owner-controlled archive frees active capacity but is finite and not live verified; opt-in specialist routing implemented but not live verified; approved retention remains incomplete; specialist consent withdrawal and moderation-case linkage implemented, not live verified.
- Editorial/Observatory: source-bound public weekly digest draft workflow implemented but not live verified; author revision and stale approval protection implemented; positive delivery reconciliation implemented; missing or ambiguous delivery stays blocked.
- Knowledge: explicit rights-review record, same-ID revision and verified public forum links implemented; live acceptance outstanding.
- Events/opportunities: reviewed external opportunity catalogue and native read-only event discovery implemented, not live verified.
- Challenges: actual authorized lab provisioning and curated content not verified.
- Integrations: CYLAB/CloudStack and CzechCybertron coverage incomplete; actual optional endpoints not verified.
- Guard: full native AutoMod replacement, raid lockdown beyond owner-confirmed per-channel slowmode, reputation coverage and invite attribution incomplete.
- Privacy: full domain/backup retention policy; audit-copy policy is not enough.
- Official artwork and actual client review outstanding.

Do not mark any of these complete based on this protocol, CI alone, or a zero-finding preflight. Existing production stays unchanged.

Staging startup guard: see [STAGING.md](STAGING.md). Record the positive launch on the explicitly confirmed test guild and negative launch against production/missing or mismatched guild before marking PL-01 complete.

Guard increment: exercise cached public message edit adding a listed URL, repeated edit/reconnect deduplication and ignored private/uncached edits; verify automatic warning denied for changed ownership, wrong source identity and unavailable/full audit queue. No link sanction.

Guard history: verify open/default and filtered closed records, page 200 in a synthetic full queue, older-ID cursor, saturation count and private role access. No historical content fetched.

First-look UX increment: old welcome panel upgrades in place with Navigator button; personal guide hides inaccessible mapped channels, role picker supports back/cancel/repeat without bypassing explicit confirmation, other member cannot operate its private view. Verify on desktop/mobile.

Workload UI: verify owner grouped counts against synthetic pending moves, appeals, remedies, Guard and audit rows; moderator gets only scoped moderation counts, no own target or own-decision appeals, no Desk/other team totals. Revoke moderator role and change ownership; deny access. Unavailable schema must not appear as zero. Check desktop/mobile and synced command links.

Moderation queue UX: compare scoped workload with filtered queues, select detail, refresh, browse older IDs, return, reject another user's component and stale appeal after another moderator decides it. Promoted subject sees only member-visible detail; cannot reconcile own case. No Discord mutation from navigation.

Guard interactive UX: check own-subject exclusion versus global capacity, aggregate raid visibility, filtered select/refresh/older IDs, stale selection and other member denial, and reject new link to an accepted appeal. No Discord mutations from navigation.

Gateway contract evidence: run standalone check with no configured endpoint (exit 1, no network), approved endpoints (redacted result), known CYLAB 503 without timestamp (explicit degraded), stale positive source timestamps, and owner drift denial. No private student data or credentials in report; live endpoints still require operator-approved routes.

Gateway Preview opt-in: with approved test routes, launch --gateway and confirm exact staging guild. Verify only the three allowlisted settings pass to runtime, no integration values reach installer, default wizard remains disabled and cancelled confirmation does not prompt for token or launch.

Desk regression: simulate history insert failure during claim/state/transfer/priority; verify no partial update. Deny unregistered transition and unclaimed priority even with override; deny wrong fetched channel identity, ownership drift and REST timeout. Actual live workflow still requires staging.

Desk queue: compare all 40 active category children, priority ordering and own/status filters; reject foreign/mismatched IDs, missing local registration, drifted ACL and missing roles. Specialist cannot see base-only case counts. Verify presentation failure after committed workflow does not trigger a repeat or falsely report rollback. Requester with staff role cannot claim own case.

Voice recovery: simulate lost response after rename/limit/lock, restart, deny additional changes and cleanup; owner previews and reconciles exact before/after without another edit. Deny unexpected state, wrong channel ID and owner drift.

## 3.0.1 regression supplement (NOT RUN on live Discord)

| ID | Actor | Required observation |
|---|---|---|
| UX-04 | U/V | Native Components V2 /cylab, /zacni, /profil, /role, /desk moje; render on desktop/mobile, use every navigation control, verify owner binding, no public disclosure, no stale-role bypass. |
| UX-05 | O/A | All six Control Centre tabs; Administrator read-only; owner confirmation consumed once; double-click, cancellation, stale role, failed API and restart. |
| VE-01 | O/B | Verify real retained-channel policy (including suggestions, journal, opportunities and paused Open Lab); rules/support accessible before verification; no unrelated Community ACLs; raw onboarding available. |
| VE-02 | O/M/U/V | Staging only: confirm successful verification, accessible manual route, pending/timed-out rejection, lost response readback, staff revocation, actual effective permissions and unchanged private/audit access. |
| VE-03 | O/B | Preserve existing members and review each exception before activating gate. Check rollback and entry/support availability. No automatic live activation. |

All original release gates remain mandatory. No production audit topology change is authorized by this supplement.

## 3.1.7 combined acceptance supplement (#52)

Status: NOT EXECUTED on a disposable Discord guild. This supplements the existing release gates.

| Check | Expected result |
|---|---|
| Community role | Enable Create Invite and Change Nickname, reconcile once, then verify as an ordinary account; revoke Create Invite and confirm inherited permission disappears. |
| Custom channel | Duplicate a writable public text channel within its category; verification still works. Approve an intentional custom channel using `/overeni kanal`; delete the optional channel and verify again. Confirm the role matrix and preserved audit channel IDs. |
| Desk | Open a routine case, claim as a scoped resolver, transfer or take over as a higher scoped role, close/reopen, archive/return, delete an eligible closed synthetic case; verify metadata persists and safety/held cases cannot be deleted. Confirm existing cases retain their privacy scope. |
| Desk uncertainty | Observe a synthetic unresolved creation reservation via owner aggregate reporting; do not retry blindly or clear/adopt it without authorized review. |
| Opportunities | Browse detail/previous/next/return on desktop and mobile; confirm stale or withdrawn item cannot be reported via old controls. |
| Spark | Follow `SPARK_INTELLIGENCE.md` physical DGX checklist; verify direct transport, fallback when unavailable, per-user admission, kill-switch preventing new dispatch, and queue accounting. Already-dispatched remote work may finish. |

Record exact candidate SHA and results without private user data. Independent regression tests `test_qa_spark_admission`, `test_qa_verification_drift`, and `test_qa_desk_lifecycle` must execute together (12 tests, no skips) in addition to the complete CI suite. No release approval from offline tests alone.
