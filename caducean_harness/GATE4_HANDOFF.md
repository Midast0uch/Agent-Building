# Gate 4 Handoff — **SUPERSEDED**

> **Status:** This document is the starting point for the 2026-06-06 Gate 4
> work session. The work is **complete**. For the actual results, see
> `output/GATE4_REPORT.md`. This handoff is kept as a historical record
> only — do not follow its "what the next session needs to verify" section,
> it's all done.

**Status (original):** Scaffold ready. Not executed this session (per user instruction).

## What's in place

| File | Purpose |
|------|---------|
| `caducean_harness/.env` | Local secrets (gitignored). Holds `CHUTES_API_KEY` and `OLLAMA_CLOUD_KEY`. |
| `caducean_harness/env_loader.py` | Minimal `.env` loader. `load_env()`, `require_env(key)`. No new deps. |
| `caducean_harness/llm_taskkernel.py` | LLM-backed `step_fn` factory. Tag-based output schema (`<expand>`, `<compress>`, `<done/>`). |
| `caducean_harness/gate4_runner.py` | 4-condition runner scaffold (CLI: `python _run.py gate4 --smoke`). |
| `output/progress.json` | `next_focus` updated to reflect Gate 4 readiness. |

## What the next session needs to verify (5 minutes)

### 1. Confirm the Chutes model name

```bash
python -c "
import urllib.request, json, os
from env_loader import load_env; load_env()
key = os.environ['CHUTES_API_KEY']
req = urllib.request.Request('https://api.chutes.ai/v1/models',
    headers={'Authorization': f'Bearer {key}'})
print(json.dumps(json.loads(urllib.request.urlopen(req, timeout=15).read()), indent=2)[:2000])
"
```

Look for a model name containing `minimax` and `2.5` or `M2.5`. Update `CONDITIONS` in `gate4_runner.py`:
```python
cfg = LLMConfig(backend="chutes", model="<exact name here>", api_key_env="CHUTES_API_KEY", ...)
```

### 2. Confirm Ollama cloud routing

```bash
python -c "
import urllib.request, json, os
from env_loader import load_env; load_env()
key = os.environ['OLLAMA_CLOUD_KEY']
data = json.dumps({'model':'kimi-k2.5:cloud','messages':[{'role':'user','content':'OK'}],'stream':False,'options':{'num_predict':10}}).encode()
req = urllib.request.Request('http://localhost:11434/api/chat', data=data, headers={'Authorization': f'Bearer {key}','Content-Type':'application/json'})
print(urllib.request.urlopen(req, timeout=60).read().decode()[:500])
"
```

If `kimi-k2.5:cloud` returns a response, the routing works. If it 401s, the key is for ollama.com (cloud) but the local server is not configured to forward — check Ollama settings.

### 3. Smoke test (one trial)

```bash
python "C:/Users/midas/AGENT/caducean_harness/_run.py" gate4 --smoke --condition caducean_minimax_m25 --scenario happy_path
```

Expected: a single JSONL line in `output/gate4_results.jsonl`. Latency 5-30s.

### 4. The two key checks the user asked for

> "compare how they perform with and without the engine to see the discernable difference and have two different models in size for comparative results"

After the smoke, run the full matrix:
```bash
python "C:/Users/midas/AGENT/caducean_harness/_run.py" gate4 --seeds 3
```

Then summarize per (condition, scenario):
- **Natural exit rate** (target: caducean > counter)
- **Mean steps to done** (target: caducean < counter)
- **Total latency** (target: caducean < counter)
- **Quality** (heuristic: did the final text actually solve the task?)

The **discernable difference** the user wants: caducean should produce fewer, more efficient calls. Counter should either ramble (BUDGET exit) or stop early with low-quality output.

The **two model sizes** for comparative results:
- `minimax-M2.5` — smaller, faster, more prone to drift
- `kimi-k2.5:cloud` — larger, slower, more stable

If the caducean advantage shows on both, the math is universal. If only on one, that tells us something about model-architecture dependence.

## Files NOT yet created (deferred)

- `_run.py` does not yet have a `gate4` subcommand — add it by editing `cmd_gate4` in `harness.py`, or call `gate4_runner.main()` directly.

## Open questions for next session

1. Exact Chutes model ID for "minimax 2.5" — list via `/v1/models` to confirm.
2. Whether the local Ollama server forwards cloud model requests with the bearer token, or whether the key needs to be set elsewhere in Ollama's config.
3. Quality heuristic: currently a binary "did <done/> emit". Could upgrade to "did the final excerpt actually solve the task" via a second LLM call (or a simple keyword check). For first pass, binary is fine.
