# CYLAB 3.1 — Shared CYRIS / DGX Spark Admission Broker Proposal

This document defines the exact, minimal CYRIS-side integration boundary required before enabling CYLAB Discord Spark Intelligence in production. **No CYRIS production files are modified by this PR.**

## Verified CYRIS v2 Baseline
- `RandomUcet/CYRIS_v2/deploy/spark/setup.sh`:
  - Chat: `nvidia/Qwen3.8-27B-NVFP4` at `http://10.15.69.2:8000/v1` (`chat_template_kwargs.enable_thinking = false`)
  - Embedding: `Qwen/Qwen3-Embedding-8B` at `http://10.15.69.2:8001/v1` (4096-dim finite float vector)
- `RandomUcet/CYRIS_v2/apps/api/src/modules/ai/ai-admission.service.ts`:
  - Shared Redis Lua admission (`cyris:{ai-admission}:*`) enforcing 3-tier priority: `support > regular > background`, plus `interactive-active-until` hold (`15s`) and `CYRIS_AI_MAX_CONCURRENT`.

## Required Broker Contract (Isolated Low-Priority Service)
Deploy a thin HTTP admission broker (or isolated NestJS controller in a separate CYRIS PR) backed by the same CYRIS Redis instance (`cyris:{ai-admission}:*`) with **zero access to CYRIS PostgreSQL or exercise context**:

1. **Authentication & Isolation**:
   - Separate bearer token (`POLYGON_SPARK_TOKEN`), never reusing CYRIS admin/user JWTs or `CYRIS_MASTER_KEY`.
   - Internal network only (bound to private VLAN interface); no public internet ingress, no redirects, no cloud fallback.
2. **Priority Mapping**:
   - Every Discord bot request enters CYRIS Redis admission strictly in the **`background`** lane (`maxPending` capped, `waitForCapacity=false` or short bounded wait).
   - Immediately yields (`HTTP 429`) whenever CYRIS `support` or `regular` queues are non-empty or `interactive-active-until` is active and GPU capacity is saturated.
   - Propagates client disconnect / request timeout cancellation to upstream vLLM immediately to protect GPU KV cache.
3. **Endpoints**:
   - `GET /v1/health`: returns `{"status": "ok", "cyris_admission_connected": true, "maintenance": false, "degraded": false, "cyris_support_waiting": 0, "cyris_regular_waiting": 0}`.
     - Returns `maintenance: true` during CzechCybertron live exercises if operator activates maintenance freeze.
     - Returns `degraded: true` if Redis admission or DGX Spark vLLM probe fails.
   - `POST /v1/chat/completions`: forwards strictly allowlisted `nvidia/Qwen3.8-27B-NVFP4` payload with bounded `max_tokens <= 600` after acquiring a CYRIS `background` slot.
   - `POST /v1/embeddings`: forwards strictly allowlisted `Qwen/Qwen3-Embedding-8B` payload after acquiring a CYRIS `background` slot.

## Physical Verification Gate (Required Before Activation)
1. Measure concurrent CYRIS `SUPPORT_REPLY` + `LEGAL_RESEARCH` latency alongside Discord `background` requests on physical DGX Spark (`CYRIS_v2/docs/v2/ai01-spark-throughput.md` Stage 2 procedure).
2. Confirm `0` starvation of CYRIS `support` lane and clean `429`/`503` degradation in Discord bot logs.
3. Only then set `POLYGON_SPARK_ENABLED=1`, `POLYGON_SPARK_BROKER_URL`, and `POLYGON_SPARK_TOKEN`, and activate via `/spark rezim zapnuto:True potvrdit:True`.
