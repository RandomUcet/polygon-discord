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
