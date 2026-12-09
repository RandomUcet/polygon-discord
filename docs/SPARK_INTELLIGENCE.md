# CYLAB 3.1 — Integrated Spark Intelligence

Status: **implemented offline, hard-disabled by default (`POLYGON_SPARK_ENABLED=0` AND owner DB switch `enabled=0`)**. Physical DGX Spark inference and shared CYRIS/EXCON admission concurrency have **not** been executed live from this branch.

## Safety & Kill-Switch Precedence
- **Explicit disable always wins**: Spark is active ONLY when `POLYGON_SPARK_ENABLED=1` **AND** owner `/spark rezim zapnuto:True potvrdit:True` **AND** live `GET {POLYGON_SPARK_BROKER_URL}/health` confirms `status="ok"`, `cyris_admission_connected=true`, `maintenance=false`, `degraded=false`.
- **No direct Spark bypass**: `direct_verified` has been removed. All inference routes through the shared CYRIS low-priority admission broker ([SPARK_ADMISSION_PROPOSAL.md](SPARK_ADMISSION_PROPOSAL.md)).
- **Dynamic worker & health integration**: toggling `/spark rezim` starts/stops `spark_worker` and updates `WorkerHealth.cycles['spark'].enabled` cleanly without adding a competing Presence controller.
- **Backup & recovery**: all Spark tables (`spark_settings`, `spark_enrichments`, `spark_index`, `spark_jobs`, `spark_calls`, `spark_digests`, `spark_insights`) live in shared `editorial.sqlite3` and are classified in `recovery.py` (`unclassified_table_count == 0`).

## Capabilities
1. **Editorial Intelligence (`AI přehled`)**: Czech summary, *Proč je to důležité*, *Obranný dopad*, *Doporučené obranné kroky*, verified *Související zdroje CYLAB*, *Omezení zdroje*, semantic duplicate / advisory-update / conflict hints, staleness warning (>14 days), and concise + detailed digest drafts (`draft`-only). Authoritative CVE/CVSS/KEV/severity/URL metadata stays 100% deterministic.
2. **CYLAB Public Knowledge Q&A (`/zeptat`)**: ephemeral Components V2 answers strictly over published/authorized CYLAB content (zero private tickets, moderation evidence, challenge rubrics/drafts, restricted projects, or CYRIS data), with fresh member verification check and deterministic local catalog fallback.
3. **Proactive Bounded Insights (`/spark prehledy`)**: read-only Knowledge maintenance, Security Radar clustering, aggregated Community gap analysis, and Operational `WorkerHealth` summaries.
