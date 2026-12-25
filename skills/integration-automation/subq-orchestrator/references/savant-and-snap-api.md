# SubQ Savant 1.5 & SubQ Snap 1.3 API: Ground-Truth Measurements (2026-12-25)

All OpenRouter behaviors below were verified live against `https://openrouter.ai/api/v1` on 2026-12-25 (with direct `api.subq.ai` baselines from 2026-12-04).

## 1. OpenRouter Default Catalog (`https://openrouter.ai/api/v1`)

| Model ID | Family | Endpoint | Context Window | Max Output | List In / 1M | List Cached / 1M | List Out / 1M |
|---|---|---|---|---|---|---|---|
| `subquadratic/subq-savant-1.5` | Savant 1.5 | `POST /api/v1/chat/completions` | 4,194,304 | **32,768** | $0.10 *(promo $0.05)* | $0.01 *(promo $0.005)* | $0.50 *(promo $0.25)* |
| `subquadratic/subq-snap-1.3` | Snap 1.3 | `POST /api/v1/decisions` | 393,216 (384K) | 0 | $0.04 *(promo $0.02)* | $0.04 | $0.00 |

*(Note: Subquadratic ran a 50% token discount through 2026-12-27 11:59 PM PST. `savant_client.py` overlays live OpenRouter `/api/v1/models` pricing and `top_provider.max_completion_tokens` from the 24h cache populated by `status` or `models --refresh`, and prefers OpenRouter's exact reported `usage.cost` for ledger accounting.)*

### Direct SubQ API Fallback (`https://api.subq.ai/v1`, `--via subq`)

| Model ID | Family | Endpoint | Context Window | Max Output | List In / 1M | List Cached / 1M | List Out / 1M |
|---|---|---|---|---|---|---|---|
| `subq-savant-1.5` | Savant 1.5 | `POST /v1/chat/completions` | 4,194,304 | 131,072+ | $0.10 | $0.01 | $0.50 |
| `subq-savant-latest` | Savant (moving alias) | `POST /v1/chat/completions` | 4,194,304 | 131,072+ | $0.10 | $0.01 | $0.50 |
| `subq-savant-1.4` | Savant 1.4 | `POST /v1/chat/completions` | 4,194,304 | 131,072+ | $0.10 | $0.01 | $0.50 |
| `subq-snap-1.3` / `subq-snap-latest` | Snap 1.3 | `POST /v1/systemone` | 393,216 (384K) | 0 | $0.04 ($0.08 img) | $0.04 | $0.00 |

*(Note: `subq-snap-1.2`, `subq-snap-1.1`, and `subq-snap-preview` were retired on 2026-12-07 and transparently route to Snap 1.3.)*

## 2. Measured Capabilities on `subquadratic/subq-savant-1.5` (OpenRouter, 2026-12-25)

| Probe | Result | Exact API Observation |
|---|---|---|
| OpenRouter `/models` metadata | Verified | Canonical slug `subquadratic/subq-savant-1.5-20261221`, single upstream provider `Subquadratic`, `context_length: 4194304`, `top_provider.max_completion_tokens: 32768`, `supports_implicit_caching: true`, `input_modalities: ["text", "image", "file"]`. |
| Reasoning object & efforts | Verified | Mandatory (`none` rejected). OpenRouter lists all 6 efforts (`minimal`, `low`, `medium`, `high`, `xhigh`, `max`, default `high`). `savant_client.py` sends `"reasoning": {"effort": effort}` on OpenRouter and `"reasoning_effort": effort` on direct SubQ. |
| Privacy routing | Verified | `"provider": {"data_collection": "deny"}` returns `HTTP 200` on both `subquadratic/subq-savant-1.5` (`/chat/completions`) and `subquadratic/subq-snap-1.3` (`/decisions`), and is sent by default on OpenRouter. |
| SSE streaming + exact billing | Verified | `"stream": true, "stream_options": {"include_usage": true}` emits full `usage`: `prompt_tokens`, `completion_tokens`, `prompt_tokens_details.cached_tokens`, `completion_tokens_details.reasoning_tokens`, `cost`, and `cost_details`. |
| **32,768-token OpenRouter output cap** | **Important constraint** | OpenRouter caps combined `reasoning + visible answer` at **32,768 tokens** (SubQ Savant 1.5 averaged ~276K output tokens at `max` effort on Artificial Analysis). Use `--reasoning low` or `--reasoning medium` on OpenRouter for broad/complex prompts so reasoning does not exhaust 32,768 tokens and return empty (`finish_reason=length`). Switch to `--via subq` if a single answer genuinely requires >32K output tokens. |
| Strict `json_schema` | Verified | `response_format: {"type": "json_schema", "json_schema": {"name": "answer", "strict": true, "schema": {...}}}` returned exact valid JSON (`{"sum": 42}`). |
| Temperature | Fixed at `1` | Omit `temperature`; OpenRouter drops it and SubQ rejects any value other than `1`. |
| Images & PDFs | Supported natively | `input_modalities` includes `"image"` and `"file"`. For PDFs on OpenRouter, `savant_client.py` attaches `"plugins": [{"id": "file-parser", "pdf": {"engine": "native"}}]` so OpenRouter never silently bills paid PDF OCR. |
| Direct SubQ reverse-proxy ceiling (`--via subq`) | **~1,800s (30m)** | `api.subq.ai`'s `req_proxy_*` cleanly terminates SSE streams at ~1,800s regardless of client `--timeout`; on >1.5M-token direct SubQ calls, pass `--reasoning low` and `--pack-order size-desc`. |

## 3. Measured `POST /api/v1/decisions` Schema (`subquadratic/subq-snap-1.3`, OpenRouter)

SubQ Snap 1.3 (released 2026-12-07) raised limits from 128 -> **256 questions**, 4 -> **16 images**, and 255 -> **2,500 options per choice**, with lower latency and improved probability calibration. On OpenRouter, Snap uses `POST /api/v1/decisions` (not `/v1/systemone`).

Request:
```json
{
  "model": "subquadratic/subq-snap-1.3",
  "state": "<context_pack>...</context_pack>",
  "questions": {
    "touches_auth": {"type": "noul", "instructions": "..."},
    "risk_tier": {"type": "choice", "instructions": "...", "criteria": {"security_review": "...", "trivial": "..."}},
    "urgency": {"type": "score", "instructions": "...", "criteria": ["Minimal", "Standard", "Thorough"]}
  }
}
```

Verified live OpenRouter response (`200 OK`, 2026-12-25):
```json
{
  "model": "subquadratic/subq-snap-1.3-20261216",
  "answers": {
    "is_blue": {"type": "noul", "noul": 0.9998927116394043}
  },
  "usage": {
    "input_tokens": 94,
    "output_tokens": 0,
    "cost": 0.00000188,
    "is_byok": false
  },
  "id": "gen-dec-...",
  "provider": "Subquadratic"
}
```
- `answers.<key>` returns:
  - `noul`: `{"type": "noul", "noul": 0.9999}` (float probability of yes).
  - `choice`: `{"type": "choice", "choice": "security_review", "probabilities": {...}, "confidence": 0.9916}`.
  - `score`: `{"type": "score", "score": 1.8378, "legend": {"0": "...", "1": "...", "2": "..."}, "probabilities": {...}, "confidence": 0.7566}`.
- `id` in the JSON body serves as `request_id` on OpenRouter (since OpenRouter does not set an `x-request-id` header).
