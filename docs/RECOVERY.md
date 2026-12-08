# Offline recovery (development)

Stop the bot before backup. The same runtime-directory lock used by run.py prevents concurrent cooperative bot processes. No token, network, or Discord mutations. Only state.json, the eight known SQLite databases and the two installer ID maps are copied; unknown database names or installer fields are rejected. SQLite online-backup API captures committed WAL contents, then integrity/foreign-key/expected-table checks run. Missing databases are recorded explicitly (legacy installations may not have them). Snapshot directories are private on POSIX; secure filesystem and Windows ACL remain operator responsibility. SHA-256 detects accidental damage, not malicious tampering by someone who can change the manifest.

Example (development, not deployment instructions):
```sh
python3 recovery.py backup --data ./data --installer ~/Downloads/Polygon-Discord-Installer-1.0 --out ./backups/pre-upgrade
python3 recovery.py verify ./backups/pre-upgrade
python3 recovery.py restore ./backups/pre-upgrade --out ./restored-check
```

Create the output parent beforehand. For a different test guild use --guild before the subcommand. Restore creates a new directory containing runtime/, installer/state/ and manifest.json. It never writes to the live directories. Check the restored data and installer maps, keep the old live state untouched and perform a documented cutover only after staging validation. A snapshot preserves local IDs, not Discord channel contents, roles, permissions or messages deleted/edited on the server. It is not a Discord rollback. Stop all hosts using the same bot and all installer writers; local locking cannot stop an independent process or host. Backups include confidential records; keep offline encrypted storage and apply the eventual retention policy. No automated production migration/cutover yet.

## Privacy inventory (offline)
Run `python3 recovery.py --guild GUILD_ID inventory /private/backups/snapshot --out /private/reports/inventory.json` with a verified snapshot and new output path outside it. Counts known tables in all eight stores, flags missing databases/tables and counts unclassified tables without naming them. Where a known timestamp exists, age bands relative to the snapshot date are <30, 30–89, 90–364, >=365 days; null, invalid and future timestamps are separate. Counts explicit audit and Desk notes holds. Does not export row values, IDs, content, source paths or unknown table names. The output is still private operational metadata. The snapshot is reverified after reading; no connection, data changes or deletion eligibility claims. Legacy schemas without timestamps remain unknown. Not a complete audit of external copies, backups or a GDPR compliance determination.
