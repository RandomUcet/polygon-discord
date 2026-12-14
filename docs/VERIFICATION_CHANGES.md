# CYLAB — owner-controlled verification changes

Verification is a grant of the existing mapped Community role, not a freeze of the Discord server.

## Routine changes

- Rename a channel or reorder it in Discord without touching its permission overwrites: no new approval.
- Duplicate an approved text/forum channel into the same category: if the complete live overwrite set matches the source and Community has only member rights, verification continues without approval. The bot does not create, rename, delete, or edit the copy.
- Custom text/forum channel in an existing public community category: use normal Discord settings to hide @everyone and allow Community only non-administrative channel rights; then /overeni kanal kanal:<channel> potvrdit:True. The command records approval only. It never writes channel ACLs or moves channels.
- Approved optional custom channels can be deleted or have their Community overwrite removed without preventing verification. Core service channels remain required for the built-in service bindings.
- Community may carry the optional global permissions Create Invite and Change Nickname; neither is an administrator/moderator privilege. /system role-prava preserves those choices. Other global grants are not automatically approved. In managed writable public text channels, invite permission is inherited from the live global role, not pinned in the overwrite. A one-time /system role-prava reconciliation after this upgrade removes the previous explicit invite denial there. Read-only and named private channels retain invite denial. Additional custom channels use the owner's own ACLs.
- Within an approved channel, ordinary member allow/deny changes are accepted, provided Community retains VIEW_CHANNEL and no privileged bits are introduced. A deliberate removal of a required service channel's Community visibility is still reported and can require repair of the service binding.

## Deliberate security boundaries

The owner-only adoption command is scoped to new, unmapped text/forum channels in categories already containing canonical community services. It rejects the protected installer/runtime object IDs. It does not enroll audit, ticket or project channels. A nonmatching new channel outside this scope with a Community overwrite remains a blocking finding, rather than silently authorizing access to private data. An exact public clone must have the same type, category and entire overwrite set. Global VIEW_CHANNEL, moderation, roles, channels, webhooks, administrator and any other non-allowlisted Community bits are still forbidden. Native onboarding role bypass, wrong guild/owner, bot hierarchy, entry ACL and fresh readback checks are retained. The verification challenge is anti-spam friction, not identity proof.

/system role-prava is an explicit canonical reconciliation, not an automatic nightly reset. It may restore canonical ACLs on built-in channels if invoked; the bot does not perform that operation merely because someone edits Discord settings. Custom channel ACLs are preserved. No audit-channel writes.
