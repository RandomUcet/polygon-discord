# CYLAB — Physical Community Consolidation (Runtime & Fresh Installer)

> **Historical target, superseded for the live guild (2026-12-09).** The owner retained suggestions, journal, opportunities, paused Open Lab, Community Desk, all 17 audit streams and Dynamic Voice. Four public categories remain; the user-reported completed retirement was 44 roles (96 → 52 including managed/default roles and retained legacy assignments). This is not a new live inventory. The 39-role catalog below is a fresh-install target, not a deletion target for production. Initial Archive is owner-managed. Do not execute historical consolidation proposals on the live server.

This document maps the physically consolidated CYLAB Discord topology (**14 public channels + 10 essential private channels, 39 roles, zero decorative separators, zero `CYLAB LIVE` stats channels**) and explains runtime compatibility during the transition from the legacy 28-channel / 94-role deployment.

ChatGPT owns the live guild inventory (`scripts/prune_inventory.py`), physical deletion approval, and live execution. **No live Discord objects or production installer maps are modified by this PR, and the original migration backup remains untouched.**

---

## 1. Channel & Category Consolidation Map

| Category | Retained Public / Support Channels | Physically Retired Channels (Consolidated Into) |
| --- | --- | --- |
| `00 / CYLAB` (`info`) | `welcome` (entry-only, hidden after verification), `rules`, `directory`, `news` | — |
| `01 / KOMUNITA` (`commons`) | `general`, `help` (forum), `lobby` (voice) | `intro`, `discussion`, `off`, `suggestions` → `general` + `/napady`; `after`, `talks`, `workroom` → `lobby` + Dynamic Voice |
| `02 / VZDĚLÁVÁNÍ` (`knowledge`) | `archive` (forum), `challenges` (forum), `brief`, `security` | — |
| `03 / PROJEKTY & AKCE` (`lab`) | `projects` (forum), `events`, `opportunities` (forum) | `show`, `development`, `cct`, `journal` → `projects` (tags `Showcase`, `Vývoj`, `CzechCybertron`, `Lab Journal`); `schools` → `opportunities` (tag `Školy a spolupráce`); `labaccess` paused (`Challenges.lab_enabled() == False`) |
| `04 / PODPORA` (`feedback`) | Runtime `panel` (`otevřít-ticket`) | `support` → `panel` + `rules`; `04 / NETWORK` category removed |
| *(Retired)* `CYLAB LIVE` | **Removed** — replaced by Identity & Presence (`identity.py` / `presence_worker`) | `live` category, `members` voice, `online` voice |
| `90 / OPERATIONS` (`staff`) | `staff-chat`, `modlog`, `discordupdates`, `editorial`, `staffvoice` | Preserved intact |
| `91 / PROJECT ACCESS` (`internal`) | `internal-chat`, `cylab`, `cyris`, `excon`, `beta` | Preserved intact |

**Result**: **14 public channels** (`13` visible to verified members + `panel` after `welcome` hides) + **10 essential private channels** (down from 28 public installer + 3 `CYLAB LIVE` + 10 private).

---

## 2. Role & Authorization Consolidation Map (94 → 39 Roles)

- **Removed all 8 decorative role separators** (`── GOVERNANCE ──`, `── TEAMS ──`, `── RECOGNITION ──`, `── AFFILIATION ──`, `── SPECIALIZATION ──`, `── SUBSCRIPTIONS ──`, `── HISTORY ──`, `── SYSTEM ──`).
- **Retained 39 functional roles** (matching `installer/roles.json` and `topology_migration.ACTIVE_ROLE_CATALOG`):
  - **Governance (5)**: `Founder`, `Directorate`, `Administrator`, `Community Manager`, `Moderator`
  - **Functional Teams (3)**: `Education Team`, `Events Team`, `Infrastructure`
  - **Recognition (3)**: `Honorary Member`, `Mentor`, `Contributor`
  - **Self-Service Affiliation (5)**: `Student · SŠ`, `Student · VŠ`, `Educator`, `IT Professional`, `Enthusiast`
  - **Self-Service Specialization (11)**: `Cybersecurity`, `Networking`, `Red Team`, `Blue Team`, `OSINT`, `Linux`, `Software Development`, `DevOps & Cloud`, `Homelab`, `Hardware`, `Artificial Intelligence`
  - **Self-Service Notifications (5)**: `Notify · Announcements`, `Notify · Security Alerts`, `Notify · Tech News`, `Notify · CTF & Challenges`, `Notify · Community Events`
  - **System & Project ACL (7)**: `Community` (`assignment: verified`), `ACL · Editorial`, `ACL · Internal`, `ACL · CYLAB`, `ACL · CYRIS`, `ACL · EXCON`, `ACL · Beta Testing`

### Explicit Security Boundaries (Zero Silent Privilege Transfers)
| Retired Role | Previous Runtime Usage | Replacement Authorization Boundary | Live Migration Requirement |
| --- | --- | --- | --- |
| `Media & Design`, `Research` | `PUBLISH['news'|'brief'|'security']` | `ACL · Editorial` (+ `Community Manager`, `Administrator`) | Owner explicitly reviews and appoints eligible editors to `ACL · Editorial` via `/jmenovat`; never auto-transferred. |
| `Engineering` | `desk.SPECIALISTS['lab']`, `PUBLISH['journal']` | `Infrastructure` (`lab`), `ACL · Editorial` (`journal` if present) | Close or revoke any active `lab` routed ticket carrying `Engineering` before deleting the role; never auto-transferred. |
| `Core Team`, `Community Staff`, `Partnerships` | Redundant staff/local-mod catch-alls | `Directorate`/`ACL · Internal`, `Moderator`/`Community Manager`, `Events Team` | Review live holders in `scripts/prune_inventory.py` before removal; never auto-transferred. |
| `SYS · Linked Account`, `Polygon Fellow`, `Knowledge Author`, `Pioneer`, `Alumni`, 5 `HISTORY` roles (`Pizza Division`, …), 30 retired profile/notify roles | No runtime authorization | Retired | Verify zero unexpected channel ACL overwrites via `scripts/prune_inventory.py`. |

---

## 3. Runtime Dependency Changes

- **`core.py`**:
  - `REQUIRED_PUBLISH = {'news', 'brief', 'security', 'events'}`; `OPTIONAL_PUBLISH = {'journal', 'labaccess'}` (supported if still mapped on pre-pruning guilds, not required on pruned/fresh guilds).
  - `ROLE_KEYS` reduced to 6 core roles (`Administrator`, `Community Manager`, `Moderator`, `ACL · Editorial`, `Events Team`, `Infrastructure`).
  - `CHANNEL_KEYS` reduced to 9 core keys (`feedback`, `general`, `rules`, `directory`, `help`, `news`, `brief`, `security`, `events`).
- **`bot.py`, `permission_audit.py`, `permission_audit_ui.py`, `production.py`**:
  - `CYLAB LIVE` (`live`, `members`, `online`) is no longer created by `setup()` and is removed from `production.FOUNDATION`.
  - Legacy `stats` worker runs only when `live`/`members`/`online` exist in `state.json`; otherwise disabled cleanly in `WorkerHealth` while Identity & Presence (`presence_worker`) provides live status and member counts.
  - Optional panels (`ideas`, `labaccess`) are skipped cleanly when their channels are absent.
- **`culture_ui.py`, `navigator.py`, `navigator_ui.py`**: `/napady` falls back cleanly to `general` visibility when `suggestions` is deleted.
- **`recognition.py`, `recognition_ui.py`**: Starboard accepts `general` text messages plus public forum posts in `projects` and `help` (while remaining backward-compatible with legacy `show`/`discussion`/`development` if still mapped).
- **`community_roles.py`**: `GROUPS` and `ALLOWED` point directly to the 21-role compact catalog (`COMPACT_GROUPS` / `COMPACT_ALLOWED`).
- **`staff_appointments.py`**: `POSITIONS` reduced to 8 coherent roles (`Founder`, `Directorate`, `Community Manager`, `Moderator`, `Education Team`, `Events Team`, `Infrastructure`, `ACL · Editorial`).
- **`installer/`**: `roles.json` (39 roles), `config.py` (14 public + 10 private channels, 7-channel valid onboarding `DEFAULTS`, 4 active `WEBHOOKS`), `install.py`, and `upgrade.py` all match the physically consolidated topology.

---

## 4. Upgrade Procedure (Existing Production Server)

1. **Preserve original backup & deploy compatible runtime first**:
   - Keep the existing pre-migration snapshot/backup untouched.
   - Because `load_install()` and `permission_audit.py` remain backward-compatible with extra legacy keys, deploy and verify the consolidated runtime **before** deleting any live Discord objects.
2. **Run ChatGPT's read-only retirement inventory (`scripts/prune_inventory.py`)**:
   - Confirm zero unexpected message/thread/webhook/ACL/holder dependencies on every channel and role scheduled for deletion, and resolve any open `lab` ticket routed to `Engineering` and any editor needing `ACL · Editorial`.
3. **Owner-approved physical deletion & installer map reconciliation (owned by ChatGPT)**:
   - Update Discord Native Onboarding first to remove retired channels/roles from `default_channel_ids` and `prompts`.
   - Delete approved obsolete channels/categories (including `CYLAB LIVE`, `members`, `online`) and retired roles; remove their keys from `{guild}.json`, `{guild}-server.json`, and `{guild}` `state.json` (`live`, `members`, `online`, `entry_ideas`, `entry_labaccess`, `publisher_journal`, `publisher_labaccess`).
4. **Fresh post-pruning backup, rehearsal & preflight**:
   - Take a new verified backup (`recovery.py backup`), run candidate-bound offline rehearsal (`prepare_upgrade.py`), run read-only `preflight.py`, and confirm `0` unexpected findings before restarting the service.
