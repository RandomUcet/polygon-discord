# CYLAB 3.1 — Spark Intelligence Operator Guide

> **Verification boundary:** All Spark Intelligence code, CYRIS broker client compatibility, interactive Discord Components V2 workflows, and SQLite persistence have been implemented and verified offline with mocked CYRIS broker responses. **Physical DGX Spark GPU inference and live CYRIS/EXCON admission concurrency have NOT been executed from this repository environment** and must be verified on the target host before enabling Spark in production.

## 1. Safety Model & Activation Precedence

Spark Intelligence is **hard-disabled by default**. Real inference runs only when **all three** conditions hold simultaneously:

1. **Deployment switch (`.env`)**: `POLYGON_SPARK_ENABLED=1`
2. **Owner runtime switch (SQLite)**: `/spark rezim zapnuto:True potvrdit:True` (or the **Zapnout Spark** button in `/spark stav`)
3. **Live CYRIS shared admission broker health**: `GET {POLYGON_SPARK_BROKER_URL}/health` confirms `status="ok"`, `cyris_admission_connected=true`, `spark_chat_ready=true`, `maintenance=false`, `degraded=false`, and matching `chat_model`.

Explicit disable from **either** `.env` (`POLYGON_SPARK_ENABLED=0`) **or** the owner (`/spark rezim zapnuto:False potvrdit:True` / **Vypnout Spark** button) immediately stops new inference and stops `spark_worker`. Failure or unavailability of Spark or the CYRIS broker **never** blocks normal Discord commands, moderation, Community Desk, Observatory publication, or `/zeptat` (which falls back deterministically to the local published CYLAB catalog).

## 2. Exact Configuration

### CYRIS side (`RandomUcet/CYRIS_v2`, PR #270 — `CylabSparkBrokerController`)
Enable the isolated low-priority broker endpoints exposed at `/internal/cylab-spark/v1`:
- `GET /internal/cylab-spark/v1/health`
- `POST /internal/cylab-spark/v1/chat/completions`
- `POST /internal/cylab-spark/v1/embeddings`

Required CYRIS environment variables:
- `CYRIS_CYLAB_SPARK_ENABLED=true`
- `CYRIS_CYLAB_SPARK_TOKEN=<random 32+ char secret, NOT a CYRIS user/admin credential>`
- `CYRIS_CYLAB_SPARK_CHAT_MODEL=nvidia/Qwen3.8-27B-NVFP4`
- `CYRIS_CYLAB_SPARK_EMBEDDING_MODEL=Qwen/Qwen3-Embedding-8B`
- `CYRIS_CYLAB_SPARK_CHAT_URL` and `CYRIS_CYLAB_SPARK_EMBEDDING_URL` pointing to your configured private Spark vLLM endpoints.

### CYLAB Bot side (`.env`)
```env
POLYGON_SPARK_ENABLED=0
POLYGON_SPARK_BROKER_URL=http://<cyris-api-internal-host>/internal/cylab-spark/v1
POLYGON_SPARK_TOKEN=<same isolated token as CYRIS_CYLAB_SPARK_TOKEN>
POLYGON_SPARK_CHAT_MODEL=nvidia/Qwen3.8-27B-NVFP4
POLYGON_SPARK_EMBEDDING_MODEL=Qwen/Qwen3-Embedding-8B
POLYGON_SPARK_DAILY_BUDGET=120
```
Optional tuning variables (bounded in `spark.py`):
- `POLYGON_SPARK_TIMEOUT=25` (5–60 s)
- `POLYGON_SPARK_MAX_CONCURRENT=1` (1–2)
- `POLYGON_SPARK_MAX_QUEUE=8` (1–16)
- `POLYGON_SPARK_COOLDOWN=20` (5–120 s per user)

> Do not invent or expose public internet URLs for the broker; keep traffic on the private internal network. `direct_verified` bypass does not exist.

## 3. Activation & Verification Steps

1. Deploy CYRIS with the CYLAB Spark broker enabled and verify `GET /internal/cylab-spark/v1/health` returns `status="ok"` and `cyris_admission_connected=true` using `Authorization: Bearer <token>`.
2. Set `POLYGON_SPARK_BROKER_URL`, `POLYGON_SPARK_TOKEN`, and `POLYGON_SPARK_ENABLED=1` in the CYLAB bot `.env`, then restart the bot service.
3. In Discord (as server owner), run **`/spark stav`** (or open `/system centrum` → **Diagnostika a obnova** → **Spark Intelligence**):
   - Confirm the broker probe shows `ok (ověřeno)` and matching models.
   - Click **Synchronizovat index** (or run `/spark index`) to index published CYLAB content.
   - Click **Zapnout Spark** → **Potvrdit zapnutí Spark** (or run `/spark rezim zapnuto:True potvrdit:True`).
4. Verify end-to-end:
   - Member Q&A: run `/zeptat` or click **Zeptat se CYLAB** in `/cylab` or `/rozcestnik`; verify citations reference real published CYLAB entries and action buttons match your visible channels.
   - Editorial enrichment: run `/spark obohaceni polozka_id:<id> sluzba:security` and open the item in `/observatory detail` or `/observatory novinky`; verify **AI přehled** is clearly separated from authoritative metadata.
   - Proactive analysis: click **Proaktivní analýza** in `/spark stav` (or run `/spark prehledy`) and inspect all four read-only tabs (`Znalosti`, `Bezpečnost`, `Komunita`, `Provoz`).
5. Emergency kill switch: click **Vypnout Spark** in `/spark stav`, or run `/spark rezim zapnuto:False potvrdit:True`, or set `POLYGON_SPARK_ENABLED=0` and restart.

## 4. Available Interfaces & Commands

### For verified members
- **`/zeptat <otazka>`** — ephemeral Components V2 structured answer over published CYLAB content only, with verified citations, permission-filtered navigation buttons, and **Další dotaz** follow-up modal.
- **Direct UI entry points**: **Zeptat se CYLAB** button in `/cylab` (start view) and `/rozcestnik` (overview & education tab); cached **AI přehled** section inside `/observatory novinky` item detail when enabled.

### For server owner
- **`/spark stav`** — interactive Components V2 Spark Admin Centre (live broker probe, enable/disable kill switch, index sync, per-module toggles for `editorial`/`qa`/`background`, and proactive insights launcher).
- **`/spark rezim`** — explicit CLI toggle with `potvrdit:True` and optional per-module flags (`redakce`, `dotazy`, `pozadi`).
- **`/spark index`** — rebuild local public-content index (`learning`, `knowledge`, `challenges`, `events`, `opportunities`, organization/rules/services).
- **`/spark obohaceni`** — inspect or generate cached **AI přehled** for an Observatory/Security Radar item.
- **`/spark prehled`** — generate a `draft`-only concise + detailed editorial digest preview (never auto-published).
- **`/spark prehledy`** — 4-domain read-only proactive analysis (`Znalosti`, `Bezpečnost`, `Komunita`, `Provoz`).

## 5. Data Privacy & Persistence

- **Zero private context sent to models**: `build_public_corpus()` indexes strictly published public catalog records and organization/rules/services summaries. Private tickets, moderation evidence, Guard incidents, audit channels, challenge solutions/rubrics, private project channels, credentials, and CYRIS exercise data are never indexed or submitted.
- **Persistence & backup**: all Spark tables (`spark_settings`, `spark_enrichments`, `spark_index`, `spark_jobs`, `spark_calls`, `spark_digests`, `spark_insights`) reside in `editorial.sqlite3` and are classified in `recovery.py`.
- **CYRIS priority**: when the broker reports `cyris_interactive_pressure=true`, background enrichment and incremental chunk embeddings defer automatically; HTTP `429`/`503`/`504` responses trigger clean deterministic fallback without retries.

## Existing production runtime (3.1.1)

The production entrypoint reads **exported environment variables**; creating a `.env` file alone does not load it. Set the three Spark environment variables in the service manager or shell before startup. Do not copy tokens into Discord. For a terminal deployment, use `read -rs -p 'CYRIS broker token: ' POLYGON_SPARK_TOKEN; export POLYGON_SPARK_TOKEN; echo` and export the verified internal broker URL and enable flag. CYRIS PR #270 must be deployed on the actual CYRIS API first. `/spark index` is local and can be used without the broker. `/zeptat` can return local catalog results when inference is unavailable.
