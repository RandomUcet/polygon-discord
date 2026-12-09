# CYLAB 3.0.1 — community access reform (proposal, not activated)

Production baseline 78d8ebb. No live changes from this branch.

## Target
Keep 17 of 28 installer public channels visible as primary navigation. Retain all six publisher channels, all distinct forums, existing runtime IDs, private tickets and logs. Eleven secondary channels become reviewed archive/redirect candidates, never automatically deleted. Preserve old message links and data; replace references in directory, onboarding, menus and commands before visibility changes. Private operations/project access stays separate. Existing ticket channel is a runtime object and is not included in the installer count.

## Role policy
Owner controls privileged mutations, role assignment policy, integration secrets and global ACL. Administrator is technical operations, not automatic unrestricted Discord Administrator. Community Manager inherits ordinary Moderator actions and event management; role position above Moderator, no global Manage Roles, Channels, Guild, Webhooks or Administrator grant. Any additional scoped management must have explicit review. Moderator handles cases and ordinary-user sanctions; no staff sanctions through bot. Community Staff supports users without sanction powers. Teams receive scoped function permissions, recognition and profile roles have no ACL. Private case access for Community Manager is a separate consent-aware migration, not an automatic global grant. Existing role holders must be reviewed before privilege changes.

## Entry and verification
Use native Discord membership screening as first gate, followed by a persistent CYLAB verification button, private modal with a simple randomized instruction and rules acknowledgement, rate limits and manual accessible fallback. This is friction, not identity proof. No personal data, mandatory introduction, external login or password. New unverified users can see welcome, rules and contact route only; all ordinary channels, voice and protected bot interactions require verified Community role. Remove the existing native onboarding option that self-assigns Community before enabling this gate. A dedicated verified role must never be selectable through profile controls. Existing members are reviewed and migrated without lockout. Use native Discord and bot checks together; no Administrator or protected staff changes as a side effect. Do not turn on the gate until migration and negative tests pass.

## Read-only inventory
```sh
python -m scripts.community_reform --installer "$HOME/polygon-discord/installer" --data "$HOME/polygon-discord/data"
```
Uses exported DISCORD_TOKEN or hidden prompt; no gateway, member list, messages or writes. Output includes channel/role IDs and existing permission names; keep report local/private. Role-holder review, raw overwrite/type inspection, fresh owner approval, rollback and live acceptance are separate gates. Missing endpoints block archival. No execution/apply mode is present.

## Implemented isolated verification layer
`verification.py` supplies one-use, guild/member-bound, expiring randomized codes; max four issued forms per ten minutes, ten-second reissue cooldown, bounded memory. `verification_ui.py` provides a persistent entry button and private modal; native pending users, timed-out accounts and wrong guild/channel are denied. A successful challenge calls only an injected role-grant adapter and never claims access if readback is uncertain. Production registration and the role-grant adapter are intentionally not enabled until the native onboarding bypass is removed, verified-role ACL migration is proven and command authorization is coordinated. A restart resets in-memory limits and invalidates outstanding forms; this is not a CAPTCHA or verified identity. Audit and accessible manual review are pending integration. Manager moderation/Guard review now accepts mapped Community Manager with fresh moderation permissions; owner-only settings and historical ticket ACLs remain unchanged.

## Role grant adapter contract
`CommunityGrant(bot, role_map, policy)` uses an owner-approved immutable `GrantPolicy(guild_id, owner_id, role_id, entry_channels, community_acl)` supplied by the eventual migration integration. The ACL tuple contains exact `(channel_id, allow, deny)` triples for the Community role, including category and child overwrites; no privileged bits permitted. On explicitly designated entry-only verification channels the only accepted Community overwrite is deny View Channel, with no allow bits; other channels permit no denies. Rules and the public support path must not be designated entry-only. Entry-only channels must not depend on Community for pre-verification access. The adapter verifies fresh guild ownership, member identity, role map, role hierarchy, native onboarding options and exact raw role overwrites across all guild channels, then adds only the Community role and checks REST readback. Missing/changed policy fails closed; no repeated write on timeout. No production enablement, global command gate, manual verification, persistent anti-raid limits or full member migration yet. Existing ordinary role holders and all non-Community ACL must still be reviewed by migration tooling; adapter checks are not a complete server permission audit.

## Open Lab service pause
Owner-only `/vyzvy lab-rezim zapnuto:False potvrdit:True` pauses new laboratory requests (including old modal submissions and lab ticket intake) and approvals; existing requests, rejection, withdrawal and existing tickets remain accessible. Persisted in the existing challenges database. Default unchanged for existing installations; owner can explicitly pause. Channel visibility, directory and editorial notices are separate integration tasks. No VM provisioning change.

## Organizational appointments
Owner-only `/jmenovat clen:<member> funkce:<position>` previews the exact mapped role, global permissions and count of channel ACLs; confirmation rechecks guild ownership, member role state, bot hierarchy, and exact role/ACL fingerprint before adding the single role. Founder is an institutional identity, not server ownership. No Community, Administrator, arbitrary ACL role or automatic bundle grant. Existing roles are not removed. Further live role catalog cleanup and detailed ACL preview remain required.

## Compact launch refinement
Owner requests a smaller member-facing layout (~9–12 primary channels, not a hard cap), verification-only entry hidden once Community is granted, rules/support remain reachable, Open Lab paused and hidden until ready, and fewer visible role choices. Retain mapped service endpoints until delivery/navigation dependencies are reconciled. The GrantPolicy now accepts an exact `(entry_channel_id, 0, VIEW_CHANNEL)` overwrite for a verification-only entry; other Community role grants retain the original constraints. A full ACL audit must verify that other roles and member overwrites do not defeat the hide/gate. The owner appointment command does not currently grant role bundles. No production changes.

## Moderation usability
Direct `/moderace mute`, `/moderace warn`, `/moderace kick`, `/moderace ban`, `/moderace centrum`. Legacy `/moderace zasah` retains warning/timeout. Kick/ban use existing durable sanctions evidence and fresh role/permission checks; explicit confirmation, no message deletion, REST readback, no repeated write on uncertain results. Kick/ban reversal and final remedy reconciliation still require separate implementation; manual Discord actions remain available. No automated sanctions or AI authority.

## Implemented reversible topology, ACL & directory migration (not activated on production)
`topology_migration.py` implements the deterministic, ID-bound migration engine for the existing CYLAB guild, coordinated with `verification_grant.py`, `staff_appointments.py`, and `Challenges.lab_enabled()`.

## Moderation reversals
`/moderace unmute` binds exact current timeout to confirmation, `/moderace unban` takes Discord user ID, validates current ban and exact reason, requires Ban Members and fresh staff authorization; only owner can reverse external/unrecorded bans. Both use durable operation records, explicit confirmation and REST readback. Reversal records cannot be appealed or linked as sanctions; existing kick/ban appeal closure still requires independent manual workflow. No message deletion or automatic rejoin.

## Member context menu
One guild user context action `Moderace člena` opens a private panel with Warn, Mute, Unmute, Kick, Ban and member history. The same existing command callbacks are reused; the modal does not perform sanctions and confirmation rechecks live authorization. No additional context-menu slots used for individual sanctions.

## Integrated review safety gate
The read-only inventory uses discord.py `Guild.onboarding()` and raw role/channel IDs (not cache-filtered objects). Missing or unverified onboarding blocks both migration stages. Actual native onboarding writes require an explicit ID- and metadata-preserving adapter; the generic `Guild.edit_onboarding()` is not interchangeable with serialized dictionaries, and the adapter is not yet wired on live Discord. Stage 2 apply is explicitly blocked until verification UI and runtime authorization are active. Synthetic adapter tests do not establish live write compatibility. No production migration is approved by this branch.

## Identity & Presence
See `docs/IDENTITY.md`. No permission changes, Spark not included.

## Production feedback: Community Desk
The existing ticket panel (`panel_message`) remains authoritative. Generic entry-panel initialization and status checks no longer overwrite the Desk result or create a duplicate `entry_desk`. Existing extra messages remain untouched; their optional removal needs explicit review. Control Centre initialization/resync notices no longer repeat the full panel list.

## Organizational role lifecycle — review branch
Owner-only /jmenovat and /odvolat cover the 16 mapped organization, recognition and project roles; never Administrator, Community, managed or self-service roles. Global permission ceilings follow the installer catalog (zero for identity, teams and ACL roles; Moderator and Community Manager limited to their respective catalog bits). Grants reject direct channel overwrites allowing high-risk management bits. Private confirmation shows mapped role, exact channel/category overwrite masks in an attachment and the single-role effect; revocation does not imply removal of all effective access. Membership, role and ACL fingerprint rechecked before a single write; fresh member readback required for either outcome. Pending or timed-out target members can have roles revoked. No automatic transfer of legacy roles. No live changes, no full member-effective permission simulation; live staging required.

## Live inventory findings (2026-12-09)
The existing installer style manifest prefixes real role display names. ID-bound role appointment and retirement now accept only the canonical key or its exact known historical display name, not arbitrary renamed roles. Existing moderator/manager global masks still require separate explicit review; unexpected rights are not silently accepted.

## Owner scope decision — 2026-12-09
Preserve the existing audit and moderation category and all 17 individual audit channels, their IDs, routing, webhooks, history and ACLs. No audit consolidation or automatic deletion is in scope. Initial Archive is handled manually by the owner; do not include it in further automated cleanup. Continue role governance, verified access and user-facing interaction/design work independently. This decision supersedes any earlier proposal to consolidate audit channels or automatically remove Initial Archive.

## Member-facing UI iteration
/cylab now uses native Components V2 rather than an embed with a separate control stack. Per-user navigation remains private, selected sections are recalculated on interaction, and direct service actions are checked against current access. Observatory and Security Radar automatic publications use a source-first branded card with explicit unknown severity, without changing audit webhooks, role notifications, publishing identities, receipt behavior or previously posted messages. Live desktop/mobile visual approval still pending.

## Verification readiness, read-only
The owner-only /overeni kontrola command checks actual mapped retained public channels (including suggestions, journal and opportunities), stored Community ACLs, native onboarding protected role bypasses and aggregate member coverage. No audit or archive changes. It does not activate the production gate. The profile/role UI now honors the verification gate even via persistent welcome buttons and rechecks fresh membership before mutation; the entry guide remains accessible.

## First steps UI
The private /zacni guide and legacy welcome-panel entry button open a native Components V2 guide that distinguishes pending Discord onboarding, timed-out accounts, unverified members and eligible members. It never recommends inaccessible channels or restricted role/dashboard actions. Refresh rechecks the member and is bound to the original requester. The redundant expanded role-catalog toggle is removed because both catalogs are now identical. Existing persistent welcome controls and all audit channels are preserved.

## Personal profile and role selection
`/profil` and `/role` now use private native V2 views across selection, single-role confirmation, result, profile and return navigation. No new permissions or bulk assignments. Persistent public welcome IDs remain unchanged. Live visual testing is pending.

## Control Centre integration
Antigravity PR #40 converts the existing six administrative tabs and confirmation/subviews to native Components V2, preserving existing owner-only operations and read-only Administrator controls. Integrated with the newer personal profile, verification and Desk changes. Integration review fixes exact active catalog counts and consumes confirmation once, including cancellation. No audit channel, webhook, routing, retention policy or live server state is changed by this integration; existing management commands remain explicit owner actions. Combined CI and live desktop/mobile validation are required before release.

## Actual retained verification policy
`/overeni politika` now reads the actual retained 17-channel public scope plus Community Desk. The legacy compact parameter is accepted for command compatibility but never excludes suggestions, journal or opportunities. Policy preview/save fails closed on missing channel IDs, unrelated Community ACLs, incorrect effective entry/public visibility, bot hierarchy or unavailable/unsafe native onboarding. Saving is only allowed with both gate modes disabled; no ACL changes, role grants or production activation occur. A separate owner-approved migration and live acceptance remain required.

## Self-role REST checks
Profile role changes use raw member role IDs and raw channel overwrites from fresh REST responses, including unresolved cached subjects. Unknown roles, missing ACL snapshots, duplicate channels and mismatched identities stop the operation. A timed-out or rejected write is read back once, never blindly retried. No live role or channel changes are performed by development/tests.

## Public publication integration
Integrates Antigravity PR #41 with the newer role-governance changes. Owner-provided production screenshot on 2026-12-09 confirms previous runtime had all 10 panels attached at last check (not end-to-end testing or new candidate acceptance). Production activation of verification, Administrator removal, live acceptance and Spark remain separate gates. No changes to audit channels or audit webhook policy.

## Exact RBAC reconciliation

`/system role-prava` previews a CSV of every live role × guild channel (actual and target global/explicit ACL masks and representative effective rights alone and with Community). `potvrdit:True` reconciles the 39 canonical roles and exact static ACL of the explicitly mapped public and private services; historical and individual **allow** overrides on these managed channels are removed, individual deny overrides retained. The owner is not represented by the role-only projection. Audit channels, ticket instances, other categories and dynamic room-specific settings are not silently rewritten. The CSV includes their observed ACL for review only. The @everyone baseline is reconciled to the installer policy unless doing so would newly expose any protected/unmanaged channel; known mapped historical roles have zero global privileges. Unknown/unmapped roles are reported only. The CSV includes all exact raw effective masks and role positions. Active verification reconciliation updates ACL/policy without republishing the entry panel or changing onboarding. Founder/Directorate retain existing verified-command exemption without owner powers. No team role grants cross-project access; project access is explicit ACL. Open Lab remains paused unless its existing setting is enabled.
