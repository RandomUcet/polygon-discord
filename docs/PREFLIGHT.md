# Read-only Discord preflight (development)

Use an already verified offline backup of the existing installation. No runtime import, no gateway connection, no setup, no command sync, no writes to the guild. Authenticated REST reads only. Can be run without starting a second gateway client; do not make a new backup of active legacy state. Explicit guild ID confirmation required. Keep token local (hidden prompt or environment); never share token, webhook URLs, raw API errors or private report. Example, after activating a Python environment with requirements installed:

```sh
python preflight.py --snapshot /private/backups/pre-upgrade --guild 1579192544305221632 --confirm-guild 1579192544305221632 --out /private/preflight.json
```

Reads actual bot membership, guild roles, channels, permission overwrites, managed webhook lists and the ticket-panel message; compares to installer and runtime IDs, case metadata and existing least-privilege projection. Checks old snapshot integrity again after run. Case table read-only; legacy cases without desk metadata treated as open only if recorded. No DB migrations. The report contains IDs and findings, not tokens, content or HTTP bodies. Output mode 0600 on POSIX; use private directory. No overwrite. A zero-finding report would not prove operation correctness: no user interactions, message sends, permission changes, threads, role/timeout actions, actual webhook delivery, voice or mobile UI verified. Snapshot may be stale. Discord REST reads are not atomic; current Administrator can bypass privacy. Optional unprovisioned audit noted as not verified. Do not remove Administrator automatically. This is a diagnostic step, not a production approval.

Next: isolated staging guild with separate maps/data, same app but no overlapping production runtime, actual role matrix and documented consent; test with human clients, then owner-approved migration. Do not run installer against existing guild as part of this test.
