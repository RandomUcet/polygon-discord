# CYLAB Spark Intelligence — přímé DGX Spark API

CYLAB communicates directly with the OpenAI-compatible model servers. CYRIS, its broker, Redis and service token are not required. The legacy broker transport is optional only with explicit POLYGON_SPARK_TRANSPORT=broker; do not set it for normal CYLAB operation.

## Start

Export these variables in the terminal or service manager before starting production. A .env file is not automatically loaded by production.py.

```bash
export POLYGON_SPARK_ENABLED=1
export POLYGON_SPARK_CHAT_URL=http://10.15.69.2:8000/v1
export POLYGON_SPARK_EMBEDDING_URL=http://10.15.69.2:8001/v1
export POLYGON_SPARK_MAX_CONCURRENT=1
```

The addresses and default model IDs (nvidia/Qwen3.8-27B-NVFP4, Qwen/Qwen3-Embedding-8B) are the existing repository reference configuration, not a confirmed live probe. Override POLYGON_SPARK_CHAT_MODEL and POLYGON_SPARK_EMBEDDING_MODEL if the server advertises other model IDs. If vLLM requires authentication, export POLYGON_SPARK_API_KEY using a hidden prompt; optional POLYGON_SPARK_EMBEDDING_TOKEN overrides the embedding key. Do not send secrets to Discord. Without authentication, restrict access to the private LAN and authorized hosts.

Run /spark stav, check the fresh /models probes, /spark index, /spark rezim zapnuto:True potvrdit:True, and /zeptat. Disable using /spark rezim zapnuto:False potvrdit:True or the deployment flag. Offline lexical catalog remains available if models are down. All model calls have bounded local concurrency, request sizes and budgets; there is no cross-application GPU scheduling in direct mode. Keep one concurrent call and disable background work if resources are shared or under load. Existing databases and verification are preserved.

Physical GPU inference requires a live test from the deployed bot host. HTTP and model ID checks alone do not prove actual inference. No changes to CYRIS are required.


## Live DGX acceptance — feature freeze / #52

**Not executed by this PR.** Lead/operator runs this in disposable staging with separate local state and non-production Discord IDs. Do not copy production credentials or modify audit channels. Record candidate commit, UTC time, transport, model IDs, sanitized results, and pass/fail for each row. Do not include tokens, prompts containing private data, or response bodies in shared evidence.

| Check | Expected evidence |
|---|---|
| Configuration | Direct mode (unset or `POLYGON_SPARK_TRANSPORT=direct`); chat and optional embedding URLs and model IDs match actual `/models`; no CYRIS broker/token dependency. |
| Disabled startup | Both flags required; ordinary `/zeptat` returns public catalogue fallback without external inference when either flag is off. Owner status refresh is an explicit health diagnostic, not inference. |
| Real readiness | From staging bot host, run owner `/spark stav` and refresh; correct configured model reported. Wrong model, unreachable endpoint or rejected credential must not report healthy. |
| Real Q&A | Enable owner mode after deployment flag is on; sync index via owner panel; ask a known public catalogue question. Verify grounded sources, AI label only on validated model output, and a real completed chat request in DGX-side logs. |
| Embedding | If configured, confirm matching model and actual embedding request; temporarily omit embedding URL in staging configuration and verify chat still works using lexical retrieval. |
| Offline fallback | In isolated staging, point to an unavailable test endpoint or stop the disposable test service; verify catalogue fallback and navigation, no fake AI output, no stuck reservation. Restore configuration afterward. |
| Admission | Use distinct staging users and a deliberately slow test response; one active Q&A per user, bounded Q&A queue, no new inference dispatch after owner kill switch while queued; existing submitted request may finish. |
| Budget | With small owner-configured daily budget, confirm one durable debit for each chat/embedding submission, shared by editorial/digest/background paths; denied admissions do not debit. |
| Editorial | Generate private draft/enrichment; verify source attribution and no autonomous publication. Disable editorial/background modes and confirm queued work is denied before submission. |
| Recovery | After cancellation/timeout check subsequent requests and worker status. Restart staging with both switches off; verify persisted budget/settings and deterministic fallback. |
| Closeout | Restore disabled mode, confirm no live server/audit changes, attach redacted evidence and explicit operator approval to combined acceptance. |

### Dispatch and cancellation semantics

Policy and budget are checked under the local inference semaphore immediately before synchronous executor submission. Submitted HTTP calls cannot be guaranteed to stop remotely; cancelled waiters retain the local slot until the worker returns. The timeout is the HTTP client's socket timeout, not a hard remote GPU deadline. A process crash may leave a `started` debit; it remains counted for the UTC day. The daily budget is the persisted owner setting (shown in `/spark stav`), not a live GPU quota. Direct mode provides local bounds only; it does not reserve GPU capacity across applications. A bad explicit transport mode or invalid endpoint is a configuration error; an incomplete explicit broker configuration remains unavailable rather than falling through to direct.
