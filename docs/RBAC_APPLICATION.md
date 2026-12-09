# CYLAB Application-Level RBAC & Authorization Matrix

All application authorization in CYLAB is bound strictly to **mapped Discord role IDs** (`state/<guild>.json`), never decorative role display names. Sensitive mutations re-verify live Discord REST state (`fetch_guild`, `fetch_member`, `fetch_roles`, raw `_roles`) and fail closed on role revocation, ownership change, pending screening, or active timeout.

## 1. Core Security Invariants

- **Discord Ownership ≠ `Founder` role**: Owner-only platform controls check `guild.owner_id` (and fresh `bot.fetch_guild`). Holding `Founder` provides moderation protection and the existing verification exemption, and **never** grants owner-only operations.
- **Community Manager ≠ Private Desk / Audit / Admin**: `Community Manager` inherits `MODERATION_STAFF` moderation capabilities (`/moderace`, `/guard`, `/prehledy moderace`, moderation context menu, removing bad published knowledge) plus community/editorial management (`news`, `brief`, `security`, `events`, `/akce`, `/napady`, `/oceneni`), and can join `collab` tickets **only** when the requester explicitly grants specialist consent. It does **not** inherit base private ticket access (`support`, `safety`, `lab`), audit channels, or Control Centre access.
- **Verification Gate**: When the verification command gate is active (`VERIFICATION.is_command_gate_active()`), member workflows (`/cylab`, `/rozcestnik`, `/uceni`, `/vyzvy`, `/znalosti`, `/napady`, `/akce`, `/oceneni`, `/prehledy moje`, `/prehledy odznaky`, `/zeptat`, `/voice`, `/observatory novinky`, `/role`, `/profil`) require verified `Community` status (Discord owner and `MODERATION_STAFF`/`Founder`/`Directorate` are exempt). Recognition, Affiliation, Specialization, Subscription, and project `ACL · *` roles **never** bypass verification.
- **Always-Available Safety & Consent Controls**: `/ticket` (Community Desk), `/zacni`, `/napoveda`, `/overeni`, `/moderace moje`, `/moderace odvolani`, `/oceneni souhlas povolit:False`, and `/akce upozorneni povolit:False` remain reachable so members can always request help, appeal sanctions, or withdraw consent.
- **Timeout Isolation**: The audited member/staff mutation paths reject active timeouts; consent withdrawal, opt-out and safety/appeal paths remain available. This is not a proof of every callback or of live Discord state.

## 2. Canonical 39-Role × Application Capability Matrix

### Special Identity: Discord Server Owner (`guild.owner_id`)
- **Exclusive owner-only capabilities**:
  - `/spark stav`, `/spark rezim`, `/spark index`, `/spark obohaceni`, `/spark prehled`, `/spark prehledy`
  - `/jmenovat`, `/odvolat`, `/role-vlastnika`, `/system role-prava`
  - `/overeni spustit` (and gate management)
  - `/system centrum` (all owner mutations: panel init/resync, catalogs, webhooks, rules, brand migration, Guard rules, Audit Centre, retention, Dynamic Voice install, worker restarts, blocked-article discard)
  - `/system panely-obnovit`, `/system inicializovat-panely`, `/system panel-pripojit`, `/system vydavatel-pripojit`
  - `/system audit*`, `/system retence*`, `/system opravneni`, `/system automatizace`, `/system infrastruktura`, `/system sluzby`
  - `/guard nastavit`, `/guard odkazy`, `/guard pozvanky`, `/guard domena`, `/guard reakce`, `/guard vyjimka`, `/guard zpomalit`, `/guard obnovit`, `/guard omezeni*`
  - `/prehledy souhrn`, `/prehledy provoz`, `/prehledy digest`
  - `/redakcni-overit`, `/vyzvy lab-rezim`, `/vyzvy forum`, `/vyzvy forum-pripojit`, `/vyzvy startovni-balicek`
  - `/desk archiv-aktivovat`, `/desk vratit`, `/desk retence-ochrana`, `/desk minimalizovat`
  - `/voice aktivovat`, `/voice diagnostika`, `/voice uvolnit-rezervaci`, `/voice pripojit-kanal`, `/voice overit-zmenu`

### Governance (5 roles)

| Role | Discord Global Bits | Allowed Application Capabilities | Explicitly Denied |
|---|---|---|---|
| **Founder** | `0` | Protected from non-owner moderation & Guard reactions; bypasses verification gate; standard member workflows. | Owner-only ops, Control Centre, moderation, Guard, Desk tickets, editorial, team queues. |
| **Directorate** | `0` | Protected from non-owner moderation & Guard reactions; bypasses verification gate; **Editorial authoring & independent review for `news` (`CYLAB \| Directorate`)** (requires `#news` channel write ACL). | Owner-only ops, Control Centre, moderation, Guard, Desk tickets, `brief`/`security`/`events`/`journal`/`labaccess`, Education/Events queues. |
| **Administrator** | Delegated admin set (no standing `Administrator` bit) | Protected from non-owner moderation; `/system centrum` (**read-only** on Security/Workers/Setup mutations), `/system kontrola`, `/identita`; `/moderace` (incl. admin appeals/unban), `/guard` (queue/review/false-positive/close), `/prehledy moderace`; Community Desk base staff + admin override/reconcile; Editorial all 6 services (`news`, `brief`, `security`, `journal`, `events`, `labaccess`) & Observatory; `/akce` & `/akce prilezitosti` (admin override); `/vyzvy` & `/vyzvy lab`; `/znalosti` review & remove; `/napady` & `/oceneni` review. | All **owner-only** operations above (`/spark`, `/jmenovat`, `/system role-prava`, `/system audit`, `/system retence`, `/guard omezeni`, `/prehledy souhrn`/`provoz`/`digest`, `/redakcni-overit`, `/vyzvy lab-rezim`, Control Centre owner mutations). |
| **Community Manager** | `MANAGER_BITS` (`MODERATOR_BITS` + Events) | Protected from non-owner moderation; `MODERATION_STAFF` (`/moderace`, `/guard` queue/review, `/prehledy moderace`, moderation context menu); `/znalosti odstranit` (published only); Editorial `news`, `brief`, `security`, `events` & Observatory; `/akce` & `/akce prilezitosti` team; `/napady` & `/oceneni` review; Desk `collab` specialist **only with explicit requester consent**. | Base private Desk tickets (`support`, `safety`, `lab`), audit channels, `/system centrum`, `/system kontrola`, `/identita`, `/znalosti posoudit`, `/vyzvy` grading, `journal`/`labaccess` editorial, all owner-only ops. |
| **Moderator** | `MODERATOR_BITS` | Protected from non-owner moderation; `MODERATION_STAFF` (`/moderace`, `/guard` queue/review, `/prehledy moderace`, moderation context menu); Community Desk base staff (private tickets & `/ticket-fronta`); `/napady` & `/oceneni` review; `/znalosti odstranit` (published only). | `/system centrum`, `/system kontrola`, `/identita`, Editorial/Observatory, `/akce` creation, `/znalosti posoudit`, `/vyzvy` grading, all owner-only ops. |

### Teams (3 roles)

| Role | Discord Global Bits | Allowed Application Capabilities | Explicitly Denied |
|---|---|---|---|
| **Education Team** | `0` | `/vyzvy` (create, revise, approve/reject others' drafts, grade submissions, review queue, `/vyzvy lab` review); `/znalosti` (review queue, approve/return/remove). | Moderation, Guard, Desk tickets, Editorial/Observatory, `/akce` staff, `/napady`/`/oceneni` staff, Control Centre, owner-only ops. |
| **Events Team** | `0` | `/akce` (create, approve others' drafts, own roster & close); `/akce prilezitosti` (create/review/withdraw own); Editorial for `events` (`CYLAB \| Events`) only. | Moderation, Guard, Desk tickets, `news`/`brief`/`security`/`journal`/`labaccess` editorial, `/znalosti`/`/vyzvy` staff, Control Centre, owner-only ops. |
| **Infrastructure** | `0` | Editorial for `journal` (`CYLAB \| Lab Journal`) and `labaccess` (`CYLAB \| Open Lab`) only; `/vyzvy lab` request review; Desk `lab` specialist **only with explicit requester consent**. | Moderation, Guard, `support`/`safety`/`collab` tickets, `news`/`brief`/`security`/`events` editorial, `/znalosti`/`/akce`/`/napady`/`/oceneni` staff, Control Centre, owner-only ops. |

### Recognition (3 roles)

| Roles | Discord Global Bits | Allowed Application Capabilities | Explicitly Denied |
|---|---|---|---|
| **Honorary Member**, **Mentor**, **Contributor** | `0` | Visual recognition only. Same application access as a verified member (requires `Community` when gate is active). | Zero staff, moderation, editorial, ticket, admin, owner, or verification-bypass privileges. |

### Self-Assignable Profile Roles (21 roles via `/role`)

| Group | Roles | Allowed Application Capabilities | Explicitly Denied |
|---|---|---|---|
| **Affiliation (5)** | `Student · SŠ`, `Student · VŠ`, `Educator`, `IT Professional`, `Enthusiast` | Self-assignable via `/role` (`permissions=0`, zero channel overwrites); personalizes `/uceni doporuceni` & `/profil`. | Zero staff/admin/channel/verification-bypass privileges. |
| **Specialization (11)** | `Cybersecurity`, `Networking`, `Red Team`, `Blue Team`, `OSINT`, `Linux`, `Software Development`, `DevOps & Cloud`, `Homelab`, `Hardware`, `Artificial Intelligence` | Self-assignable via `/role`; personalizes `/uceni doporuceni` & `/profil`. | Zero staff/admin/channel/verification-bypass privileges. |
| **Subscriptions (5)** | `Notify · Announcements`, `Notify · Security Alerts`, `Notify · Tech News`, `Notify · CTF & Challenges`, `Notify · Community Events` | Self-assignable via `/role`; opt-in notification pings when configured. | Zero staff/admin/channel/verification-bypass privileges. |

### System & Access Control (7 roles)

| Role | Discord Global Bits | Allowed Application Capabilities | Explicitly Denied |
|---|---|---|---|
| **Community** | `0` | Verification gate role (`assignment: verified`, never self-assignable). Grants access to verified member commands (`/cylab`, `/rozcestnik`, `/uceni`, `/vyzvy`, `/znalosti`, `/napady`, `/akce`, `/oceneni`, `/prehledy moje`/`odznaky`, `/zeptat`, `/voice`, `/observatory novinky`, `/role`, `/profil`). | All staff, moderation, editorial, ticket-handling, admin, and owner operations. |
| **ACL · Editorial** | `0` | Editorial authoring & independent review for `news`, `brief`, `security`, `journal`; `/observatory fronta`/`detail`/`odlozit`/`tyden`/`digest`/`stav`; private `#editorial` channel access. | `events`/`labaccess` editorial, moderation, Guard, Desk tickets, `/znalosti`/`/vyzvy`/`/akce` staff, Control Centre, owner-only ops. |
| **ACL · Internal** | `0` | Private `#internal-chat` channel access only. | Zero cross-project access, zero bot staff/admin privileges, never bypasses verification. |
| **ACL · CYLAB** | `0` | Private `#cylab` project channel access only. | Zero cross-project access (`#cyris`/`#excon`/`#beta`/`#internal-chat`), zero bot staff privileges, never bypasses verification. |
| **ACL · CYRIS** | `0` | Private `#cyris` project channel access only. | Zero cross-project access, zero bot staff privileges, never bypasses verification. |
| **ACL · EXCON** | `0` | Private `#excon` project channel access only. | Zero cross-project access, zero bot staff privileges, never bypasses verification. |
| **ACL · Beta Testing** | `0` | Private `#beta` channel access only. | Zero cross-project access, zero bot staff privileges, never bypasses verification. |

## 3. Coordination Notes for Parallel Ownership Files (Not Modified in This PR)

- **`role_permissions.py` / `installer/config.py`**: `Directorate` is now authorized in application policy (`PUBLISH['news']`) for official announcements. Because `PublicationAccess.target()` verifies live channel write access (`view_channel` + `send_messages`) on `#news`, a `Directorate`-only member (who does not also hold `ACL · Editorial` or `Administrator`) receives the required `#news` write ACL through the integrated `static_public_rows` policy after `/system role-prava potvrdit:True`. The fresh installer remains a separate topology path.
- **`verification_service.py`**: `member_verified()` currently exempts `(*MODERATION_STAFF, 'Founder', 'Directorate')` from the `Community` role check; `Education Team`, `Events Team`, `Infrastructure`, and `ACL · Editorial` members should hold `Community` (normally granted at verification) to use member workflows when the gate is enabled.
