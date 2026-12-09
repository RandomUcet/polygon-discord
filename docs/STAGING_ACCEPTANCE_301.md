# CYLAB 3.0.1 — Independent Migration Audit & Staging Acceptance Runbook

Reviewed baseline: `integration/3.0.1-community-review` (`ec49647f7cc6b9450c8c339bdde686bf91a8d8d0`, PR #33).
Scope: Independent acceptance review and staging execution guide. **Production migration gates in `scripts/community_reform.py` and `verification_service.py` remain intentionally intact; do not execute writes against the live production guild until staging acceptance and findings below are resolved.**

---

## 1. Independent Audit Findings (All 9 Required Areas)

### Finding 1 (HIGH) — Archived & secondary hidden channels do not strip non-staff/member `view_channel` overwrites
- **Files**: `topology_migration.py` lines 333–384 (`audit_entry_and_gate_overwrites`), lines 823–837 (`archive_hidden`), lines 861–891 (`secondary_hidden`), lines 894–922 (`pause_hide_open_lab`).
- **Defect**: Hiding archived channels (`REDIRECTS`), secondary channels (`suggestions`, `journal`, `opportunities`), and paused `labaccess` denies `view_channel` on `@everyone` and clears `view_channel` allow on `Community`, **but preserves any other role or member overwrite**. Under Discord's permission precedence (`role allow` > `@everyone deny`; `member allow` > `role deny`), any non-staff role overwrite (e.g., `Partner`, `School Representative`, `ACL · Beta Testing`) or legacy member overwrite granting `view_channel` defeats hiding. Furthermore, `audit_entry_and_gate_overwrites()` checks `welcome`, `rules`, `panel`, `COMPACT_KEEP`, and `labaccess`, but **omits the 11 `REDIRECTS` and `SECONDARY_SERVICE_KEYS`**.
- **Recommended PR #33 fix**: Extend `audit_entry_and_gate_overwrites()` to scan `REDIRECTS` and hidden `SECONDARY_SERVICE_KEYS` for non-staff role/member `view_channel` allows (blocking apply or explicitly clearing them in the diff).

### Finding 2 (HIGH) — `CommunityGrant` exact-ACL check fails closed if ANY non-gated channel retains a `Community` overwrite
- **Files**: `verification_grant.py` lines 51–66 (`check_channel_acl`), `topology_migration.py` lines 386–421 (`build_grant_policy`) and lines 974–1031 (`stage2`).
- **Defect**: `check_channel_acl()` inspects **every** channel in the guild for any raw `Community` role overwrite and requires exact equality (`observed == expected`). However, `build_grant_policy()` only emits overwrites for `welcome` (`deny=VIEW`) and `COMPACT_KEEP - {'welcome', 'rules'}` (`allow=VIEW`, minus `labaccess` if paused). If any other object in the live guild — such as a **category**, `rules`, `panel` (Community Desk), `voice_category`, `voice_entry`, `suggestions`, `journal`, `opportunities`, or an archived channel — still has a stray `Community` overwrite (even `send_messages: True` or `read_message_history: True`), **every self-service and manual verification call will fail closed** with `Oprávnění Community se změnila. Kontaktuj správce.`
- **Recommended PR #33 fix**: Audit ALL guild channels/categories for stray `Community` overwrites in `plan_migration(stage='stage2')` and either include their removal in the Stage 2 diff or block Stage 2 with an explicit `stray_community_overwrite:<channel_id>` blocker.

### Finding 3 (HIGH) — Native Discord Onboarding server-side minimum constraints when `enabled=true`
- **Files**: `topology_migration.py` lines 484–658 (`_plan_onboarding`), lines 1107–1148 (`onboarding_wire_payload`).
- **Defect**: The exact-ID wire writer (`onboarding_wire_payload` + `http.edit_guild_onboarding`) correctly preserves prompt/option snowflakes and emoji metadata (avoiding `discord.py 2.7.1`'s destructive `Guild.edit_onboarding()`). However, when Discord native Onboarding is `enabled=true`, Discord's REST API enforces server-side minimums (minimum 7 default channels, at least 5 writable by `@everyone` in default mode, and non-empty pre-join prompts). `_plan_onboarding()` does not pre-check whether remapping archived channels or dropping a `Community`-only prompt leaves fewer than Discord's required defaults/prompts or leaves Stage 2 `@everyone`-hidden channels in `default_channel_ids`.
- **Recommended PR #33 fix**: Validate `default_channel_ids` and non-empty `prompts` when `enabled=true` before `PUT /guilds/{id}/onboarding`, and verify on staging whether native onboarding must be adjusted or disabled (`enabled=false`) before Stage 2 hides `@everyone` from gated channels.

### Finding 4 (HIGH) — Unverified visibility of Dynamic Voice (`voice_entry`) and secondary channels under default compact Stage 2
- **Files**: `topology_migration.py` lines 54–65, 861–891, 999–1031; `scripts/community_reform.py` line 116 (`compact=True, hide_secondary=False`).
- **Defect**:
  1. `voice_entry` (`+ Vytvořit místnost`) is in `PROTECTED_RUNTIME_KEYS` and NOT in `COMPACT_KEEP`, so Stage 2 does not gate `voice_entry` on `Community`. Unverified members could see and join `voice_entry` (spawning temporary Dynamic Voice channels) unless `voice_category` / `voice_entry` is explicitly gated or intentionally excluded.
  2. Default CLI flags (`compact=True, hide_secondary=False`) leave `suggestions`, `journal`, and `opportunities` outside `COMPACT_KEEP` **and** unhidden, so unverified `@everyone` members still see and can post in `suggestions` before verifying.
- **Recommended PR #33 fix**: Decide explicitly for Stage 2 whether `suggestions`/`journal`/`opportunities` are gated on `Community` (or run with `--hide-secondary`) and gate `voice_category`/`voice_entry` on `Community` (keeping `GrantPolicy` in sync).

### Finding 5 (MEDIUM) — `VerificationService.member_verified()` and `member_coverage()` staff role assumptions
- **Files**: `verification_service.py` lines 208–226, `core.py` line 20 (`MODERATION_STAFF = ('Administrator', 'Community Manager', 'Moderator')`), `scripts/community_reform.py` lines 19–57 (`member_coverage`).
- **Defect**:
  1. `member_verified()` exempts only `owner` and `MODERATION_STAFF` (`Administrator`, `Community Manager`, `Moderator`). Non-moderation team roles (`Core Team`, `Community Staff`, `Education Team`, `Events Team`, `Directorate`) require the `Community` role once the command gate (`enforce_commands=1`) is enabled.
  2. `Moderator` and `Community Manager` do NOT hold `administrator` permission; if they lack `Community`, Discord channel ACLs on Stage 2 gated channels (`@everyone deny VIEW`, `Community allow VIEW`) will hide gated channels from them unless they ALSO hold `Community` or explicit staff channel overwrites exist.
  3. `member_coverage()` requires the **Server Members Intent** entitlement in the Discord Developer Portal for REST `GET /guilds/{id}/members` even though the runtime bot runs with `intents.members=False`. If `missing_community > 0`, there is no automated backfill step; the owner must review and assign `Community` before Stage 2 passes.

### Finding 6 (MEDIUM) — Open Lab pause consistency (`Challenges.lab_enabled()`)
- **Files**: `bot.py` lines 307, 350, 471, 603, 644, 1306; `challenges.py` lines 296–336; `directory_ui.py` lines 79–98; `navigator_ui.py` line 98.
- **Verified OK**: Ticket creation (`lab`), challenge lab requests/approvals, editorial drafting/publishing to `labaccess`, `/rozcestnik` (`visible_public_channels`), Navigator, and `public_entry('directory')` all consistently honor `CHALLENGES.lab_enabled() == False`.
- **Minor gap**: Managed `public_entry('directory')` (`bot.py:1319`) still embeds mentions to `suggestions`, `journal`, and `opportunities` unconditionally; if `--hide-secondary` is used, ordinary members see raw `#unknown-channel` placeholders in the static directory embed (whereas `/rozcestnik` filters dynamically by `permissions_for(member).view_channel`).

### Finding 7 (MEDIUM) — Forum tag & webhook preservation
- **Files**: `topology_migration.py` lines 110–114 (`CONSOLIDATION_TAGS`), 427–430 (`audit_runtime_dependencies`), 924–939, 1350–1366.
- **Verified OK**: All 6 editorial publisher endpoints (`news`, `brief`, `security`, `journal`, `events`, `labaccess`) are verified present in `KEEP`; zero channels or webhooks are deleted; forum tags (`Showcase`, `Vývoj`, `CzechCybertron` on `projects`; `Školy a spolupráce` on `opportunities`) are strictly additive and bounded by Discord's 20-tag limit with post-write readback.
- **Note**: If `--hide-secondary` is passed, `journal` remains hidden from ordinary members while its webhook stays intact for staff/reactivation.

### Finding 8 (MEDIUM) — Rollback completeness & readback gaps
- **Files**: `topology_migration.py` lines 1466–1526 (`rollback_migration`).
- **Verified OK**: Initial pre-change backup uses atomic `os.link()` (`initial=True`) at `0o600` (never overwrites original rollback baseline); restores channels, role colors, role permissions, and exact native onboarding in reverse order with owner-only guard.
- **Gaps**:
  1. `rollback_migration()` does **not** remove additive forum tags (intentionally non-destructive if threads adopted them, but must be documented as residual).
  2. `rollback_migration()` runs readback verification **only** on native onboarding (lines 1514–1517), not on restored channels, roles, or role colors — operators MUST run `--action verify --backup <file>` immediately after rollback to confirm every item reads back as `still_original`.
  3. Any manually posted `redirect_notice()` messages in archived channels are not deleted by rollback.

### Finding 9 (LOW/MEDIUM) — Fresh install (`installer/`) vs existing-server upgrade divergence
- **Files**: `installer/config.py` lines 6–38, `installer/roles.json` lines 908–916.
- **Observed differences**:
  - `installer/roles.json` already marks `Community` as `"assignment": "verified"` (safe), whereas the existing production guild may still have `Community` self-assignable in live Discord Onboarding.
  - `installer/config.py` still provisions the full **28-channel** layout, puts 4 archived channels (`intro`, `discussion`, `off`, `show`) into `DEFAULTS`, places `labaccess` inside onboarding `PROMPTS`, and links archived `<#{support}>` in `SEEDS['rules']`. Any staging guild built via `installer/install.py` therefore faithfully reproduces the legacy 28-channel pre-migration state for rehearsing `community_reform.py`, **not** the finished 3.0.1 compact layout.

---

## 2. Exact Staging Acceptance Matrix (6 Representative Accounts)

Target state under test: **Stage 2 active** (`compact=True`, `lab_enabled=False`, `hide_secondary=True` recommended so secondary channels are not leaked unverified, `VerificationService` enabled with `enforce_commands=True`).

| Account | Roles Held | Visible Public / Support / Private Channels | Permitted Actions | Must Be Denied / Blocked |
| --- | --- | --- | --- | --- |
| **1. New unverified member** | `@everyone` only (Discord screening completed, `pending=False`) | **Visible**: `welcome` (`start-here`), `rules` (`pravidla`), `panel` (Community Desk).<br>**Hidden**: All 11 gated compact channels (`directory`, `news`, `general`, `help`, `lobby`, `archive`, `challenges`, `brief`, `security`, `projects`, `events`), all 11 archived `REDIRECTS`, paused `labaccess`, hidden `secondary` channels, all `PRIVATE_KEYS` & `PRIVATE_RUNTIME_KEYS`. | • Read `rules` and `welcome`.<br>• Click **Zahájit ověření** in `welcome` and complete code modal.<br>• Click **Přístupnější postup**.<br>• Open a support ticket via `panel` or `/ticket` (`support`).<br>• Run `/zacni`, `/napoveda`. | • Cannot view or read history of gated channels, archived channels, `labaccess`, or private staff/project channels.<br>• Cannot self-assign `Community` via Discord native Onboarding or `/role`.<br>• Blocked by command gate on `/rozcestnik`, `/vyzvy`, `/zeptat`, `/observatory novinky`, `/znalosti`, `/udalosti`.<br>• Cannot open `lab` ticket (`Open Lab pozastaven`). |
| **2. Existing verified member** | `@everyone` + `Community` | **Visible**: `rules`, `directory`, `news`, `general`, `help`, `lobby`, `archive`, `challenges`, `brief`, `security`, `projects`, `events`, `panel` (12 compact primary + Community Desk).<br>**Hidden**: `welcome` (entry-only auto-hidden via `Community deny VIEW`), all 11 archived `REDIRECTS`, paused `labaccess`, all `PRIVATE_KEYS` & `PRIVATE_RUNTIME_KEYS`. | • Full discussion in `general`, `help`, `projects`, `lobby`; read `rules`, `directory`, `news`, `archive`, `challenges`, `brief`, `security`, `events`.<br>• Use `/cylab`, `/rozcestnik`, `/kurzy`, `/vyzvy`, `/znalosti`, `/observatory novinky`, `/zeptat`, `/role` (compact profile/notify roles only), `/ticket` (except `lab`).<br>• Create/manage own Dynamic Voice room (when `voice_entry` reachable). | • `welcome` is no longer visible.<br>• Cannot view archived channels, paused `labaccess`, or any `90 / OPERATIONS` / `91 / PROJECT ACCESS` / ticket archive / audit channels.<br>• Cannot submit Open Lab request (`lab_enabled=False`).<br>• Denied all `/moderace`, `/overeni`, `/jmenovat`, `/spark`, `/system` staff commands. |
| **3. Moderator** | `@everyone` + `Community` + `Moderator` | **Visible**: All verified member channels **plus** `90 / OPERATIONS` (`staff-chat`, `modlog`, `discordupdates`, `staffvoice`), `ticketlog`, open tickets in `cases`.<br>**Hidden**: `welcome` (unless staff overwrite grants view), `91 / PROJECT ACCESS` (`internal-chat`, `cylab`, `cyris`, `excon`, `beta`), `editorial` (unless `ACL · Editorial`). | • All verified member actions.<br>• `/moderace warn`, `mute`, `kick`, `ban`, `centrum` and user context-menu moderation.<br>• `/overeni stav`, `/overeni rucne` (accessible manual verification with fresh REST auth check).<br>• Community Desk case triage/assignment/closure.<br>• Role perms strictly `BASE_MOD` (`moderate_members`, `kick_members`, `ban_members`, `manage_messages`, `manage_threads`, `manage_nicknames`, `view_audit_log`, voice mod). | • Cannot access `91 / PROJECT ACCESS` channels (`cylab`, `cyris`, `excon`, `internal-chat`, `beta`).<br>• Cannot create/manage Discord Scheduled Events (`manage_events` absent).<br>• Cannot manage roles, channels, webhooks, or guild settings.<br>• Denied `/jmenovat`, `/vyzvy lab-rezim`, `/overeni politika`, `/overeni rezim`, `/spark`, `/system` owner controls. |
| **4. Community Manager** | `@everyone` + `Community` + `Community Manager` | **Visible**: Same as Moderator **plus** `editorial` (if mapped in `ACCESS['editorial']`).<br>**Hidden**: `91 / PROJECT ACCESS` (`internal-chat`, `cylab`, `cyris`, `excon`, `beta`) unless separately granted ACL role. | • Inherits 100% of Moderator capabilities.<br>• Plus `manage_events` & `create_events`, editorial review/publishing, community operations & events administration.<br>• Role position strictly `Administrator > Community Manager > Moderator`. | • Strictly NO `administrator`, `manage_roles`, `manage_channels`, `manage_guild`, or `manage_webhooks` (`NEVER_MANAGER`).<br>• Cannot escalate own permissions or modify `Administrator` / `Owner`.<br>• Cannot access private project channels (`cyris`, `cylab`, `excon`) without explicit ACL role.<br>• Denied owner-only `/overeni politika|rezim|panel`, `/spark`, migration apply/rollback. |
| **5. Administrator** | `@everyone` + `Community` + `Administrator` | **Visible**: All guild channels (subject to Discord `administrator` permission). | • Administrative commands (`/system centrum`, `/jmenovat` within hierarchy, `/vyzvy lab-rezim` if permitted, moderation, audit review, ticket administration). | • Denied **owner-only** actions unless account is `guild.owner_id`: `/overeni politika`, `/overeni rezim`, `/overeni panel`, `/spark *`, `topology_migration.apply_migration` / `rollback_migration` (all assert `actor_id == guild.owner_id`). |
| **6. Restricted project member** | `@everyone` + `Community` + `ACL · CYRIS` (or `ACL · CYLAB` / `ACL · EXCON`; NO staff role) | **Visible**: All verified member channels **plus** ONLY their granted project channel (e.g., `cyris`).<br>**Hidden**: `welcome`, archived `REDIRECTS`, paused `labaccess`, `90 / OPERATIONS` (`staff-chat`, `modlog`, `ticketlog`, `cases`), and OTHER project channels (`cylab`, `excon`, `internal-chat`, `beta`). | • All verified member actions.<br>• Read/write inside their explicitly granted `ACL · <PROJECT>` channel. | • Cannot view other private project channels or any `90 / OPERATIONS` / ticket / audit channel.<br>• Cannot self-assign or self-remove any `ACL · *` role via `/role` or native Onboarding.<br>• Denied all moderation, verification management, and admin commands.<br>• `/zeptat` (Spark 3.1) never returns private project or ticket content. |

---

## 3. Exact Staging Execution Runbook (Ubuntu Deployment, Non-Production Staging Guild)

Never run against the production guild ID (`1479647214693040292`) until staging passes 100% and PR #33 findings above are resolved.

1. **Snapshot & offline upgrade rehearsal (candidate-bound, zero Discord connection)**:
   ```bash
   python3 recovery.py backup --guild "$STAGING_GUILD_ID" --data "$DATA_DIR" --installer "$INSTALLER_DIR" --out "$BACKUP_DIR/pre-301"
   python3 prepare_upgrade.py --guild "$STAGING_GUILD_ID" --snapshot "$BACKUP_DIR/pre-301" --out "$BACKUP_DIR/rehearsal-301"
   ```
2. **Read-only inventory, member coverage & Stage 1 preview**:
   ```bash
   python3 scripts/community_reform.py \
     --action preview --stage stage1 --guild "$STAGING_GUILD_ID" \
     --installer "$INSTALLER_DIR" --data "$DATA_DIR" \
     --hide-secondary --include-role-colors --member-coverage \
     --format text --out /tmp/stage1-preview.json
   ```
   - Inspect `blockers`, `onboarding.community_bypass_detected`, `entry_overwrite_findings`, `member_coverage.missing_community`, and record exact `plan_hash`.
3. **Apply Stage 1 on staging (backup-first, exact hash match, readback verified)**:
   ```bash
   python3 scripts/community_reform.py \
     --action apply --stage stage1 --guild "$STAGING_GUILD_ID" \
     --installer "$INSTALLER_DIR" --data "$DATA_DIR" \
     --hide-secondary --include-role-colors \
     --owner-id "$OWNER_ID" --confirm-hash "$STAGE1_PLAN_HASH" \
     --backup "$BACKUP_DIR/topology-stage1.json"
   ```
4. **Verify Stage 1 readback & publish verification panel (staging)**:
   ```bash
   python3 scripts/community_reform.py --action verify --guild "$STAGING_GUILD_ID" \
     --installer "$INSTALLER_DIR" --data "$DATA_DIR" --backup "$BACKUP_DIR/topology-stage1.json"
   ```
   - In Discord (as Owner): run `/overeni politika kompaktni:True lab_aktivni:False ulozit:True`, then `/overeni panel potvrdit:True`, then `/overeni rezim zapnuto:True prikazy:False potvrdit:True`.
5. **Confirm `member_coverage.missing_community == 0`**, preview Stage 2, and apply Stage 2:
   ```bash
   python3 scripts/community_reform.py \
     --action preview --stage stage2 --guild "$STAGING_GUILD_ID" \
     --installer "$INSTALLER_DIR" --data "$DATA_DIR" \
     --hide-secondary --member-coverage --existing-members-reviewed \
     --format text --out /tmp/stage2-preview.json

   python3 scripts/community_reform.py \
     --action apply --stage stage2 --guild "$STAGING_GUILD_ID" \
     --installer "$INSTALLER_DIR" --data "$DATA_DIR" \
     --hide-secondary --existing-members-reviewed --verification-active \
     --owner-id "$OWNER_ID" --confirm-hash "$STAGE2_PLAN_HASH" \
     --backup "$BACKUP_DIR/topology-stage2.json"
   ```
   - Enable command gate on staging: `/overeni rezim zapnuto:True prikazy:True potvrdit:True`.
6. **Walk through all 6 representative accounts** against the matrix in Section 2 (including self-service verification in `welcome` → `welcome` disappears immediately, accessible manual verification `/overeni rucne`, native Onboarding check, Open Lab pause check, and private project isolation).
7. **Rehearse full deterministic rollback on staging & verify readback**:
   ```bash
   python3 scripts/community_reform.py --action rollback --guild "$STAGING_GUILD_ID" \
     --installer "$INSTALLER_DIR" --data "$DATA_DIR" \
     --owner-id "$OWNER_ID" --backup "$BACKUP_DIR/topology-stage2.json" --confirm-rollback
   python3 scripts/community_reform.py --action verify --guild "$STAGING_GUILD_ID" \
     --installer "$INSTALLER_DIR" --data "$DATA_DIR" --backup "$BACKUP_DIR/topology-stage2.json"
   ```
   - Confirm every role, role color, channel overwrite, and native onboarding state reports `still_original`.
