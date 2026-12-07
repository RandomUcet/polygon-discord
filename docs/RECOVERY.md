# Offline recovery (development)

Stop the bot before backup. The same runtime-directory lock used by run.py prevents concurrent cooperative bot processes. No token, network, or Discord mutations. Only state.json, the eight known SQLite databases and the two installer ID maps are copied; unknown database names or installer fields are rejected. SQLite online-backup API captures committed WAL contents, then integrity/foreign-key/expected-table checks run. Missing databases are recorded explicitly (legacy installations may not have them). Snapshot directories are private on POSIX; secure filesystem and Windows ACL remain operator responsibility. SHA-256 detects accidental damage, not malicious tampering by someone who can change the manifest.

Example (development, not deployment instructions):
```sh
python3 recovery.py backup --data ./data --installer ~/Downloads/Polygon-Discord-Installer-1.0 --out ./backups/pre-upgrade
python3 recovery.py verify ./backups/pre-upgrade
python3 recovery.py restore ./backups/pre-upgrade --out ./restored-check
```

Create the output parent beforehand. For a different test guild use --guild before the subcommand. Restore creates a new directory containing runtime/, installer/state/ and manifest.json. It never writes to the live directories. Check the restored data and installer maps, keep the old live state untouched and perform a documented cutover only after staging validation. A snapshot preserves local IDs, not Discord channel contents, roles, permissions or messages deleted/edited on the server. It is not a Discord rollback. Stop all hosts using the same bot and all installer writers; local locking cannot stop an independent process or host. Backups include confidential records; keep offline encrypted storage and apply the eventual retention policy. No automated production migration/cutover yet.
