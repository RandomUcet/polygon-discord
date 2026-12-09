# CYLAB — Discord RBAC policy

Canonical policy for the 39 retained functional roles. The real owner is an account-level Discord privilege, not a role. Roles combine additively under Discord's overwrite precedence; this table shows the contribution of each role, not the privileges of a particular user with additional roles or a member-specific restriction.

## Global baseline

`@everyone`: VIEW_CHANNEL, SEND_MESSAGES, READ_MESSAGE_HISTORY, ADD_REACTIONS, EMBED_LINKS, ATTACH_FILES, USE_EXTERNAL_EMOJIS, CONNECT, SPEAK, STREAM, USE_VAD, CHANGE_NICKNAME, USE_APPLICATION_COMMANDS, REQUEST_TO_SPEAK, CREATE_PUBLIC_THREADS, SEND_MESSAGES_IN_THREADS, USE_EXTERNAL_STICKERS. On managed static public channels the usage mask is explicitly denied to @everyone and restored only for intended access. The welcome/rules/desk allow reading and application commands; after verification the welcome is hidden unless a staff exemption also applies. No public private-thread creation or invite permission is added. No managed role has the Discord ADMINISTRATOR bit. Administrator is a named role with explicitly listed server permissions, not owner access.

## Individual roles

| Role | Exact global permission contribution | Public access contribution | Publisher write contribution | Named private channels |
|---|---|---|---|---|
| Founder | 0 | Existing staff gate exemption | — | — |
| Directorate | 0 | Existing staff gate exemption | news | — |
| Administrator | VIEW_AUDIT_LOG, MANAGE_MESSAGES, MANAGE_THREADS, KICK_MEMBERS, BAN_MEMBERS, MODERATE_MEMBERS, MANAGE_NICKNAMES, MUTE_MEMBERS, DEAFEN_MEMBERS, MOVE_MEMBERS, MANAGE_CHANNELS, MANAGE_GUILD, MANAGE_ROLES, MANAGE_WEBHOOKS, MANAGE_GUILD_EXPRESSIONS, MANAGE_EVENTS, CREATE_EVENTS | Existing staff gate exemption | news, brief, security, events, journal, labaccess | staff-chat, staffvoice, editorial, internal-chat, cylab, cyris, excon, beta |
| Community Manager | VIEW_AUDIT_LOG, MANAGE_MESSAGES, MANAGE_THREADS, KICK_MEMBERS, BAN_MEMBERS, MODERATE_MEMBERS, MANAGE_NICKNAMES, MUTE_MEMBERS, DEAFEN_MEMBERS, MOVE_MEMBERS, MANAGE_EVENTS, CREATE_EVENTS | Existing staff gate exemption | news, brief, security, events | staff-chat, staffvoice, editorial |
| Moderator | VIEW_AUDIT_LOG, MANAGE_MESSAGES, MANAGE_THREADS, KICK_MEMBERS, BAN_MEMBERS, MODERATE_MEMBERS, MANAGE_NICKNAMES, MUTE_MEMBERS, DEAFEN_MEMBERS, MOVE_MEMBERS | Existing staff gate exemption | — | staff-chat, staffvoice, editorial |
| Education Team | 0 | None; requires Community | — | — |
| Events Team | 0 | None; requires Community | events | — |
| Infrastructure | 0 | None; requires Community | journal, labaccess | — |
| Honorary Member | 0 | None; requires Community | — | — |
| Mentor | 0 | None; requires Community | — | — |
| Contributor | 0 | None; requires Community | — | — |
| Student · SŠ | 0 | None; requires Community | — | — |
| Student · VŠ | 0 | None; requires Community | — | — |
| Educator | 0 | None; requires Community | — | — |
| IT Professional | 0 | None; requires Community | — | — |
| Enthusiast | 0 | None; requires Community | — | — |
| Cybersecurity | 0 | None; requires Community | — | — |
| Networking | 0 | None; requires Community | — | — |
| Red Team | 0 | None; requires Community | — | — |
| Blue Team | 0 | None; requires Community | — | — |
| OSINT | 0 | None; requires Community | — | — |
| Linux | 0 | None; requires Community | — | — |
| Software Development | 0 | None; requires Community | — | — |
| DevOps & Cloud | 0 | None; requires Community | — | — |
| Homelab | 0 | None; requires Community | — | — |
| Hardware | 0 | None; requires Community | — | — |
| Artificial Intelligence | 0 | None; requires Community | — | — |
| Notify · Announcements | 0 | None; requires Community | — | — |
| Notify · Security Alerts | 0 | None; requires Community | — | — |
| Notify · Tech News | 0 | None; requires Community | — | — |
| Notify · CTF & Challenges | 0 | None; requires Community | — | — |
| Notify · Community Events | 0 | None; requires Community | — | — |
| Community | 0 | Verified member | — | — |
| ACL · Editorial | 0 | None; requires Community | news, brief, security, journal | editorial |
| ACL · Internal | 0 | None; requires Community | — | internal-chat |
| ACL · CYLAB | 0 | None; requires Community | — | cylab |
| ACL · CYRIS | 0 | None; requires Community | — | cyris |
| ACL · EXCON | 0 | None; requires Community | — | excon |
| ACL · Beta Testing | 0 | None; requires Community | — | beta |

Publisher write grants do not grant VIEW_CHANNEL by themselves. Staff gate exemption is not owner authorization. Open Lab is hidden from Community while paused; Administrator may inspect it, and Infrastructure may publish only when enabled. Application commands and authorization are tracked separately in RBAC_APPLICATION.md.

## Static managed surfaces

| Surface | Unverified | Community | Additional rights |
|---|---|---|---|
| welcome | Read + commands | Hidden | Staff exemption; bot writes |
| rules, panel (Desk) | Read + commands | Read + commands | Bot writes |
| directory | Hidden | Read + commands | Bot writes |
| news, brief, security, events, journal | Hidden | Read + commands | Publisher-specific role writes; bot writes |
| general | Hidden | Read, write, threads, attachments, reactions, commands | Staff exemption |
| help, suggestions, archive, challenges, projects, opportunities | Hidden | Read, create posts/threads, write, attachments, reactions, commands | Staff exemption |
| lobby | Hidden | Connect, speak, stream, voice activity, read, commands | Staff exemption |
| labaccess | Hidden | Hidden while paused; read when enabled | Administrator can inspect paused service; configured writers when enabled |
| Dynamic Voice category + entry | Hidden | Visible; voice usage from @everyone baseline | Bot-managed room ACLs; locked/private modes retain their separate policy |
| staff-chat, staffvoice | Hidden | Hidden | Administrator, Community Manager, Moderator |
| editorial | Hidden | Hidden | Staff roles above and ACL · Editorial |
| internal-chat, cylab, cyris, excon, beta | Hidden | Hidden | Administrator and matching ACL only |

## Production reconciliation

`/system role-prava` returns the exact CSV for every actual live role × channel, including protected categories and audit channels. It contains actual and target global masks, explicit allow/deny masks and raw aggregated role-only and role-plus-Community masks. Human-readable practical capabilities are channel-type-aware projections; private-thread membership, member-specific ACLs, timeout and ownership are not inferred. Individual ACL counts are included, not member identities. Unmapped and integration-managed roles are never silently assigned a new purpose. Known mapped legacy roles have zero global privileges. The baseline change is refused if it would newly reveal a channel outside the managed scope.

`/system role-prava potvrdit:True` applies the explicit policy only to mapped canonical roles, recognized legacy roles, the safe baseline, and named managed channels. It removes noncanonical role and individual allow overrides on those managed static channels; preserves individual denies. It never writes the audit category, its 17 channels, modlog/Discord updates, private ticket instances, or other unmanaged categories. Dynamic rooms keep their managed access mode. Existing membership is preserved. Reported discrepancies outside this scope require an owner decision, not a claim that the server is already compliant.

The bot verifies changed role masks and channel ACLs via fresh Discord reads. A CI pass proves the policy against simulated Discord objects, not a successful live application. The final live matrix is the evidence for deployment acceptance.
