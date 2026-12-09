# Review status — NOT approved for production

Production apply/rollback CLI and verification activation/publication remain deliberately blocked in this combined candidate. Use read-only preview on the existing guild. The procedures below are staging design notes, not production instructions. In particular, stage 2 must not be executed before the panel, policy and actual member coverage are verified; flags are not evidence. Paths and service name are illustrative, not the existing host configuration.

# CYLAB 3.0.1 — Owner-Controlled Ubuntu Migration Runbook

Run every step from the deployed Ubuntu host using the existing single Discord application and existing guild ID. Never delete channels or roles; keep backup files private (`0600`).

## Step 1 — Offline SQLite & state backup (stop bot first)
```bash
sudo systemctl stop cylab-bot
python3 recovery.py backup \
  --data /srv/cylab/data \
  --installer /srv/cylab/installer \
  --out "/srv/cylab/backups/pre-301-$(date +%Y%m%d-%H%M)"
python3 recovery.py verify "/srv/cylab/backups/pre-301-<stamp>"
```

## Step 2 — Read-only live inventory & Stage 1 compact preview
```bash
python3 -m scripts.community_reform \
  --action preview --stage stage1 --include-role-colors \
  --installer /srv/cylab/installer --data /srv/cylab/data \
  --format text --out /srv/cylab/backups/stage1-preview.json
```
Review exact before/after diffs:
- 11 obsolete channels hidden non-destructively (`archive_hidden`, `delete_count == 0`).
- Open Lab (`labaccess`) paused & hidden (`pause_hide_open_lab`).
- Native Discord Onboarding `Community` self-assignment removed while preserving prompt IDs, option IDs, and emojis.
- `Community Manager` = `Moderator` + event management (zero global admin/manage-roles/channels/guild/webhooks).
- Copy the exact 64-character `plan_hash` from `/srv/cylab/backups/stage1-preview.json`.

## Step 3 — Apply Stage 1 (owner-confirmed, backup-first, readback-verified)
```bash
python3 -m scripts.community_reform \
  --action apply --stage stage1 --include-role-colors \
  --installer /srv/cylab/installer --data /srv/cylab/data \
  --owner-id <GUILD_OWNER_ID> \
  --confirm-hash <EXACT_STAGE1_PLAN_HASH> \
  --backup /srv/cylab/backups/stage1-live-backup.json
```

## Step 4 — Verify / Reconcile Stage 1
```bash
python3 -m scripts.community_reform \
  --action verify \
  --installer /srv/cylab/installer --data /srv/cylab/data \
  --backup /srv/cylab/backups/stage1-live-backup.json
```
Confirm every role, role color, channel, and native onboarding state reports `"applied"`.

## Step 5 — Start updated bot & prepare verification gate (Stage 2)
1. Start the updated bot: `sudo systemctl start cylab-bot`.
2. Verify existing members' `Community` role coverage so nobody is locked out.
3. Pause Open Lab in persistent DB if not already paused: `/vyzvy lab-rezim zapnuto:False potvrdit:True`.
4. Preview Stage 2 (verification gate + hide `#vítej` after verification):
```bash
python3 -m scripts.community_reform \
  --action preview --stage stage2 --existing-members-reviewed \
  --installer /srv/cylab/installer --data /srv/cylab/data \
  --format text --out /srv/cylab/backups/stage2-preview.json
```
5. Apply Stage 2 only after confirming zero blockers:
```bash
python3 -m scripts.community_reform \
  --action apply --stage stage2 --existing-members-reviewed --verification-active \
  --installer /srv/cylab/installer --data /srv/cylab/data \
  --owner-id <GUILD_OWNER_ID> \
  --confirm-hash <EXACT_STAGE2_PLAN_HASH> \
  --backup /srv/cylab/backups/stage2-live-backup.json
```
6. Inside Discord as Owner:
   - `/overeni politika kompaktni:True lab_aktivni:False ulozit:True`
   - `/overeni panel potvrdit:True`
   - `/overeni rezim zapnuto:True prikazy:True potvrdit:True`
   - Test with a non-staff test account (modal completion + accessible manual fallback `/overeni rucne`).

## Step 6 — Deterministic Rollback (if needed)
```bash
python3 -m scripts.community_reform \
  --action rollback \
  --installer /srv/cylab/installer --data /srv/cylab/data \
  --owner-id <GUILD_OWNER_ID> \
  --backup /srv/cylab/backups/stage1-live-backup.json \
  --confirm-rollback
```
Restores channels, role colors, role permissions, and exact native onboarding IDs/emojis in reverse order with readback verification.

## Member coverage evidence (read-only)
Use `--member-coverage` on the preview CLI to count existing non-bot, non-pending members with/without Community. Stage 2 previews request this automatically. Discord REST List Guild Members requires the privileged member-list entitlement; missing permissions, partial pages or missing owner make the result incomplete, never safe. The report contains counts only, no member names or IDs. Even complete coverage is a point-in-time observation, not approval of the ACL migration. No automatic mass assignment. Stage 2 staging apply also requires complete fresh coverage and explicit owner review. Production apply remains blocked.

Manual verification now rechecks the moderator's actual mapped role and permissions via REST inside the role-grant adapter before mutation. Self-verification via manual staff action is denied. Disabling verification invalidates the grant adapter's active policy; an API write already in flight cannot be recalled. No production activation is authorized.

Migration preview and private-channel checks use raw Discord ACL records when available, preserving unresolved member/role IDs. First backup creation is exclusive: an existing rollback baseline cannot be replaced. Forum tag writes require readback and cannot truncate existing tags. These are staging safeguards, not permission to execute production writes.

## Presentation and role projection
Add `--include-channel-style --include-role-colors` to a read-only preview. Explicit mapped channel/category names are proposed (no parent moves, unknown objects, private channel renames or deletion). The staging migration supports name write/readback and name rollback while preserving ACLs. The JSON includes before/after projected channel visibility and permissions for new member, Community, Moderator, Community Manager, Administrator and CYRIS project member. These are synthetic role combinations, not member-level proof; exceptions on archived channels are reported for explicit review. Production apply remains blocked. Do not hide secondary opportunities before validating its redirect destination and accessible alternative.

## Limited production presentation rollout
`--presentation-only` is a distinct, exact-hash, reversible Stage 1 scope. It allows role permissions/colors, mapped channel names, and compact archive ACLs only. Forum tags, native onboarding changes, membership, verification and parent moves are deferred. Enabled onboarding referencing hidden channels blocks the plan. Representative role projection findings block apply. Preserves existing Moderator pin_messages and bypass_slowmode and grants the same capabilities to Community Manager. Production apply/rollback require this flag, stopped runtime, exact owner ID, full plan hash and a new private backup. A real Discord run is still required. Open Lab channel hiding does not itself pause the old runtime's request handling. Restart/upgrade to the new bot and use the explicit module pause before treating the service as paused.

## Interrupted presentation migration
Use `--action apply --presentation-only --resume-from ORIGINAL --confirm-hash ORIGINAL_FULL_HASH --backup NEW_FILE` with the original options and owner ID. Keep the original backup unchanged; the fresh run compares every original item to its before/after state and requires the new plan to equal exactly the remaining original operations. Drift, missing objects or new scope blocks writes. The new backup describes only the remaining operations; the original is the full rollback baseline. Discord rate-limit waits use bounded 90s read and 660s edit deadlines. On timeout, stop and reconcile the original backup before resuming; never automatically retry an ambiguous write. Progress is printed per object, with error type and last step in the result.

## Physical reduction (separate project)
Owner explicitly wants real removal rather than archive hiding. Run `python -m scripts.prune_inventory --installer PATH --data PATH --out NEW_PRIVATE_JSON` read-only. Report lists content/thread counts, webhooks, native onboarding, literal source references, membership and ACL dependencies. No deletion authorization. Actual removal must follow dependency refactor, preserved/reviewed content, compatible state/map migration and explicit exact-ID approval. The previous presentation migration remains partially applied; preserve the original rollback baseline. No automatic continuation of the old hiding plan.

Offline dependency follow-up: `python -m scripts.prune_dependencies --inventory REPORT --installer PATH --data PATH --out NEW_PRIVATE_JSON`. Reads all eight known SQLite stores with read-only transactions, bounded scanning and exact decimal snowflake matching in integers/text; outputs counts and table/column names, never row contents. Also reports exact references in local installer/runtime maps and separates installer-only source mentions. Opaque blobs, oversized scans, missing/unknown databases block completeness. Historical references are not automatically treated as active, but must be classified before removal. No deletion authorization. Final snapshot and live recheck must happen with runtime stopped.

## First physical retirement wave (after compact runtime compatibility)
The new `scripts.prune_empty_channels` CLI limits physical deletion to the eleven exact legacy empty channels recorded in the original inventory and presentation baseline. It requires a clean approved Git candidate, verified snapshot and matching candidate-bound rehearsal of the already migrated runtime/maps, stopped runtime, fresh production preflight, complete database/map scan, fresh no-message/thread/webhook/invite/onboarding/guild/AutoMod/scheduled-event references and exact ACL match. Preview and explicit full hash plus irreversible confirmation are mandatory. The journal is evidence, not a way to restore deleted IDs. Do not execute against current legacy runtime/maps. The remaining service channels, categories and roles are out of scope. Human/staff writes during the maintenance window must also be stopped; Discord does not provide an atomic compare-and-delete operation.

## Physical role retirement
The reviewed live inventory identified 48 candidates: 44 unassigned, three assigned decorative separators and one assigned Lab Builder. `scripts.prune_roles` allowlists 39 obsolete roles plus eight separators, excludes Lab Builder, retains any keys in the approved compact runtime role map, checks exact IDs, zero permissions/ACLs, fresh members, onboarding/AutoMod references, role tags and hierarchy. Assigned separators require explicit `--allow-assigned-separators`; no assigned non-decorative role is removed. Requires the same clean candidate/snapshot/rehearsal/preflight and exact-hash/irreversibility controls as channel retirement. No production execution before reviewed compact runtime and map migration. Counts are not an atomic membership lock; stop human role changes during maintenance. Retained roles are not forced to a numerical target.
