# CYLAB 3.1 — Integrated Spark Intelligence

Status: **implemented offline, disabled by default (`POLYGON_SPARK_ENABLED=0`)**. Physical DGX Spark inference and shared CYRIS/EXCON admission concurrency have **not** been executed or verified live from this branch.

## Configured DGX Spark Target (from `RandomUcet/CYRIS_v2/deploy/spark/setup.sh`)
- Chat model: `nvidia/Qwen3.8-27B-NVFP4` (`http://10.15.69.2:8000/v1`, OpenAI-compatible vLLM with `chat_template_kwargs.enable_thinking = false`)
- Embedding model: `Qwen/Qwen3-Embedding-8B` (`http://10.15.69.2:8001/v1`, 4096-dim finite float vector; falls back to chat endpoint if embedding endpoint is omitted)

## Integrated Capabilities (Not a Chatbot)
1. **Source-grounded editorial enrichment (`AI přehled`)** for Observatory & Security Radar:
   - Structured Czech summary, *Proč je to důležité*, *Obranný dopad* and *Doporučené obranné kroky* (Security Radar), and verified *Související zdroje CYLAB* (IDs selected strictly from published CYLAB learning/knowledge/challenge catalogs).
   - Authoritative metadata (CVE, CVSS, KEV, severity, affected technologies, publisher, timestamp, source URL) stays 100% deterministic from `observatory.py` and is never generated or overwritten by the model.
   - Cached in `editorial.sqlite3` (shared with `Observatory`, automatically covered by existing backup/restore) keyed by `(item_id, source_fingerprint)` — any change in source facts invalidates cached enrichment automatically.
   - Preserves existing two-person editorial approval, publication receipts, deduplication and reconciliation.
2. **Structured CYLAB public knowledge Q&A (`/zeptat`)**:
   - Ephemeral Components V2 response grounded strictly in published, authorized CYLAB content (organization, rules, services, published Knowledge, published Learning, public Challenge metadata without solutions/rubrics, published Events and Opportunities).
   - Never receives private tickets, moderation evidence, Guard incidents, audit logs, restricted project channels, or CYRIS exercise data.
   - Returns allowlisted read-only navigation buttons only; degrades cleanly to deterministic local catalog retrieval whenever Spark is disabled, unconfigured, busy, timed out, or returns malformed output.
3. **Bounded background intelligence (`spark_worker`)**:
   - Deduplicated SQLite job queue (`enrich_item`, `refresh_index`), editorial digest drafting (`draft`-only, never auto-published), capped at 3 items/cycle and daily call budget (`POLYGON_SPARK_DAILY_BUDGET=120`).
   - Idle no-op when disabled.

## Production Activation Blockers
1. Deploy and verify a **shared low-priority admission broker** (`POLYGON_SPARK_BROKER_URL` + isolated `POLYGON_SPARK_TOKEN`, never reusing CYRIS admin credentials) so CYRIS/EXCON `support` and `regular` lanes retain strict priority over Discord workloads.
2. Measure physical DGX Spark latency and mixed-workload fairness under concurrent CYRIS EXCON support load (`CYRIS_v2/docs/v2/ai01-spark-throughput.md`).
3. Keep `POLYGON_SPARK_ENABLED=0` until owner explicitly confirms activation via `/spark rezim zapnuto:True potvrdit:True` and verifies live Components V2 rendering in staging.
