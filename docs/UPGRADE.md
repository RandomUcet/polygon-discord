# Offline migration rehearsal — development only

Do not install or launch this development candidate on the existing Discord guild. Stop the old bot and every other process using its token and state before making a real backup. Existing 1.0 does not necessarily honor the new process lock. Preserve the old program directory, original runtime and installer maps. The final release still requires actual staging and owner approval.

Using the candidate Python environment with requirements installed:
```sh
python recovery.py backup --data /path/to/old/data --installer /path/to/old/installer --out /private/backups/pre-upgrade
python recovery.py verify /private/backups/pre-upgrade
python prepare_upgrade.py --snapshot /private/backups/pre-upgrade --out /private/backups/rehearsal
```

All output parents must exist. Rehearsal is a separate copy; validates the snapshot, initializes actual integrated runtime and all eight SQLite stores in a token-free subprocess, checks integrity and foreign keys, checks that existing table row counts did not decrease, verifies unchanged installer/runtime ID maps, and re-verifies the original snapshot. No Discord login, command synchronization, webhook execution, channel mutation, or live readiness claim. Copies may contain private records; use private encrypted storage. The report records original manifest and before/after counts (not row contents). Counts alone cannot prove semantic preservation; recovery may change interrupted delivery status, and final acceptance needs representative fixtures.

The candidate directory is NOT a valid pre-migration snapshot and does not retain its old manifest as a live manifest. The original verified snapshot is the rollback source. The local launcher supports an explicit --data path, and both start.py and run.py refuse direct startup of the rehearsal layout. This is a guardrail, not a security boundary against a local operator modifying files. No automatic switch, token copying, server installation, or release publication. If the real legacy installation lacks state.json or has unsupported database/schema fields, stop and inventory rather than inventing IDs or starting over.

Rollback rehearsal means restoring the original snapshot to a new directory and verifying its hashes; it cannot reverse Discord-side mutations. Final cutover must separately record server-side changes, stop all running copies, and validate actual source version and state. No production deployment now.

Development live entrypoints are staging-only, including the container. Offline rehearsal still accepts the production guild without login. Production startup requires a future reviewed release change; do not bypass the guard.

## Candidate-bound rehearsal
New upgrade reports include a SHA-256 fingerprint of the candidate's top-level non-test Python sources and requirements.txt. `production.py` checks this before starting, including service mode. Older reports without the fingerprint are rejected; generate a new rehearsal using the exact candidate you intend to run. This does not certify installed dependencies or assets, and is not a cryptographic signature. Do not edit runtime source after rehearsal. No live topology migration is authorized by rehearsal.

## Read-only topology inventory while the old bot runs
From the candidate checkout with dependencies installed, use the same local `DISCORD_TOKEN` environment variable or the hidden prompt. The command logs in to REST only; it does not connect to the Gateway, modify channels/roles, enumerate members, or stop the existing runtime. The report includes IDs and permissions; protect it locally.

```sh
umask 077
mkdir -p "$HOME/cylab-reports"
python -m scripts.community_reform \
  --installer "$HOME/polygon-discord/installer" \
  --data "$HOME/polygon-discord/data" \
  --include-role-colors --format json > "$HOME/cylab-reports/topology-$(date +%Y%m%d-%H%M%S).json"
```

This is a proposal, not the migration itself. Member review, native onboarding write compatibility and verification activation remain separate gates. Do not apply a stage-2 gate before the integrated migration is approved.
