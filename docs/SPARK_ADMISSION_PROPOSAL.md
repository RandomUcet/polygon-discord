# CYLAB 3.1 — Shared CYRIS / DGX Spark Admission Broker Contract

This document tracks the implemented CYRIS-side shared admission broker boundary required before enabling CYLAB Discord Spark Intelligence in production. **No CYRIS production environment is modified automatically.**

## Implemented CYRIS-Side Broker (`RandomUcet/CYRIS_v2` PR #270)
- Branch: `feature/cylab-spark-admission-broker` targeting `main` (disabled by default via `CYRIS_CYLAB_SPARK_ENABLED=false`).
- Reuses CYRIS's actual `AIAdmissionService` (`cyris:{ai-admission}:*` Redis Lua scheduler) — no second GPU scheduler.
- Zero database, exercise, case, or `AIContextService` dependencies (`CylabSparkBrokerService` injects only `ConfigService` and `AIAdmissionService`).
- Separate bearer token (`CYRIS_CYLAB_SPARK_TOKEN` / `POLYGON_SPARK_TOKEN`, min 24 chars, schema forbids reusing `CYRIS_MASTER_KEY`, never accepts CYRIS session cookies/JWTs).

## Exact Endpoint Contract
Configure CYLAB Discord with `POLYGON_SPARK_BROKER_URL=http://<cyris-api-internal-host>:4000/internal/cylab-spark/v1`:

- `GET /internal/cylab-spark/v1/health`
  - Probes real Redis `AIAdmissionService.detailedSnapshot()` and both pinned Spark `/v1/models` endpoints (`http://10.15.69.2:8000/v1`, `http://10.15.69.2:8001/v1`) verifying `nvidia/Qwen3.8-27B-NVFP4` and `Qwen/Qwen3-Embedding-8B` are loaded.
  - Returns `status` (`ok` | `degraded` | `maintenance`), `cyris_admission_connected`, `maintenance`, `degraded`, `cyris_support_waiting`, `cyris_regular_waiting`, `cyris_interactive_pressure`, `spark_chat_ready`, `spark_embedding_ready`.
- `POST /internal/cylab-spark/v1/chat/completions`
  - Allowlists only `CYRIS_CYLAB_SPARK_CHAT_MODEL`, caps `max_tokens <= CYRIS_CYLAB_SPARK_MAX_TOKENS` (default 600), enforces `stream: false` and `chat_template_kwargs: {enable_thinking: false}`, admits strictly in `background` lane with exclusive global scope `cylab-discord-spark` and `waitForCapacity=false` (immediately yields HTTP 429 when CYRIS `support`/`regular` has waiters or interactive pressure).
- `POST /internal/cylab-spark/v1/embeddings`
  - Allowlists only `CYRIS_CYLAB_SPARK_EMBEDDING_MODEL`, caps input length and response size, shares the same `background` admission guard and cancellation propagation.

## Physical Verification Gate (Required Before Production Activation)
1. Deploy merged CYRIS broker PR #270 on staging/internal CYRIS with an independent `CYRIS_CYLAB_SPARK_TOKEN` and private-VLAN routing to `10.15.69.2:8000-8001`.
2. Measure concurrent CYRIS `SUPPORT_REPLY` + `LEGAL_RESEARCH` latency alongside CYLAB Discord `background` requests on physical DGX Spark (`CYRIS_v2/docs/v2/ai01-spark-throughput.md` Stage 2 procedure).
3. Verify `GET /internal/cylab-spark/v1/health` returns `status: "ok"`, `0` starvation of CYRIS `support`/`regular`, and deterministic `429`/`503` degradation in Discord bot logs during CYRIS load or maintenance mode.
4. Only then set `POLYGON_SPARK_ENABLED=1`, `POLYGON_SPARK_BROKER_URL`, and `POLYGON_SPARK_TOKEN`, and activate via `/spark rezim zapnuto:True potvrdit:True`.
