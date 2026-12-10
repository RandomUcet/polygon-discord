# Release policy

Work on feature branches and draft PRs; development commits and CI are not releases. No automatic production deployment from main. Next public/stable deployment is one consolidated, tested upgrade. The live bot remains on the user's existing installed version until they choose to upgrade.

Required evidence before stable release:

- [ ] Product scope in PRODUCT.md implemented or explicitly renegotiated with owner.
- [ ] All CI jobs pass, including import of real discord.py, installer tests and Docker build.
- [ ] Persistent data migrations, backup and restore, repeat-run and restart tests pass.
- [ ] Staging guild test with distinct ordinary members, moderator, editorial team and owner; expected denial for every unauthorized action.
- [ ] All panels, forms, messages and errors reviewed in Czech on desktop and mobile, including existing messages updated rather than duplicated.
- [ ] No mandatory new privileged intents unless feature requirement and justification documented. No standing Administrator; tested scoped channel and role privileges.
- [ ] Rate limits, duplicate interactions, invalid data, missing permissions, partial API failures and reconnect tested.
- [ ] Privacy/retention documented, logs contain no secrets or unneeded ticket content; external feeds use approved sources.
- [ ] Each integration tested with its actual API or clearly disabled; no invented status.
- [ ] Release artifacts built from one verified commit; rollback tested and owner approves production migration.

Current baseline: 2.0 source imported; 1.0 live connection previously confirmed by owner. 2.0 has not been live-verified. Current repository preparation is not a request to install any update.

Development change: `run.py` now acquires a state-directory process lock before loading the bot; local and container entry points use it. The lock prevents two processes sharing the same local state, not two hosts with different state directories. Subprocess contention and recovery tested locally; live restart remains a release gate.

## Consolidation quality review

See [QUALITY.md](QUALITY.md) for cross-module defects, required evidence and review order. It supplements, never replaces, the original release gates.

Use [ACCEPTANCE.md](ACCEPTANCE.md) for the staging role matrix and evidence protocol. It does not mark any gate complete.

## Unified 3.1 production workflow

The owner can start a confirmed upgrade with `python -m production --guild <guild> --confirm-guild <guild> --installer <path> --data <path> --upgrade`. One durable backup is created in the data parent's `backups` folder; the rehearsal is temporary and cleaned up after the process ends. Existing explicit snapshot/rehearsal startup remains supported. `/overeni spustit potvrdit:True` is the single public verification activation command. It disables native onboarding, configures mapped public channel visibility, preserves rules and Desk access, and does not change audit or internal ACLs. Existing members without Community can verify using the same panel. Spark remains opt-in; direct DGX Spark is the default transport, with an explicit optional legacy broker mode. Physical endpoint and model acceptance remains required. Live acceptance is still required; no deploy is implicit.
