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
