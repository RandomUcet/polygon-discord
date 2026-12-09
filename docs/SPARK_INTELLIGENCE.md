# CYLAB Spark Intelligence — přímé DGX Spark API

CYLAB communicates directly with the OpenAI-compatible model servers. CYRIS, its broker, Redis and service token are not required. The legacy broker transport is optional only with explicit POLYGON_SPARK_TRANSPORT=broker; do not set it for normal CYLAB operation.

## Start

Export these variables in the terminal or service manager before starting production. A .env file is not automatically loaded by production.py.

```bash
export POLYGON_SPARK_ENABLED=1
export POLYGON_SPARK_CHAT_URL=http://10.15.69.2:8000/v1
export POLYGON_SPARK_EMBEDDING_URL=http://10.15.69.2:8001/v1
export POLYGON_SPARK_MAX_CONCURRENT=1
````

The addresses and default model IDs (nvidia/Qwen3.8-27B-NVFP4, Qwen/Qwen3-Embedding-8B) are the existing repository reference configuration, not a confirmed live probe. Override POLYGON_SPARK_CHAT_MODEL and POLYGON_SPARK_EMBEDDING_MODEL if the server advertises other model IDs. If vLLM requires authentication, export POLYGON_SPARK_API_KEY using a hidden prompt; optional POLYGON_SPARK_EMBEDDING_TOKEN overrides the embedding key. Do not send secrets to Discord. Without authentication, restrict access to the private LAN and authorized hosts.

Run /spark stav, check the fresh /models probes, /spark index, /spark rezim zapnuto:True potvrdit:True, and /zeptat. Disable using /spark rezim zapnuto:False potvrdit:True or the deployment flag. Offline lexical catalog remains available if models are down. All model calls have bounded local concurrency, request sizes and budgets; there is no cross-application GPU scheduling in direct mode. Keep one concurrent call and disable background work if resources are shared or under load. Existing databases and verification are preserved.

Physical GPU inference requires a live test from the deployed bot host. HTTP and model ID checks alone do not prove actual inference. No changes to CYRIS are required.
