# SubQ Savant & SubQ Snap API: Ground-Truth Measurements (2026-12-04)

All behaviors below were verified live against `https://api.subq.ai/v1` on 2026-12-04.

## 1. Live `/v1/models` Catalog (`api.subq.ai`)

| Model ID | Family | Context Window | Input / 1M | Cached / 1M | Output / 1M |
|---|---|---|---|---|---|
| `subq-savant-1.4` | Savant | 4,194,304 | $0.10 | $0.01 | $0.50 |
| `subq-savant-latest` | Savant | 4,194,304 | $0.10 | $0.01 | $0.50 |
| `subq-snap-latest` | Snap | 384,000 | $0.04 ($0.08 img) | $0.04 | $0.00 |
| `subq-snap-1.2` | Snap | 384,000 | $0.04 ($0.08 img) | $0.04 | $0.00 |
| `subq-snap-1.1` | Snap | 384,000 | $0.04 ($0.08 img) | $0.04 | $0.00 |
| `subq-snap-preview` | Snap | 384,000 | $0.04 ($0.08 img) | $0.04 | $0.00 |

*(Note: Documentation mentions `subq-snap-1.3`, while `/v1/models` currently serves `subq-snap-latest`, `1.2`, `1.1`, and `preview`. Always alias `snap` -> `subq-snap-latest`.)*

## 2. Measured Capabilities on `subq-savant-1.4`

| Probe | Result | Exact API Observation |
|---|---|---|
| SSE streaming + usage | Verified | Passing `"stream": true, "stream_options": {"include_usage": true}` emits a penultimate chunk with `choices: []` and full `usage`: `prompt_tokens`, `completion_tokens`, `prompt_tokens_details.cached_tokens`, and `completion_tokens_details.reasoning_tokens`. Response header carries `x-request-id`. |
| Reasoning effort | Verified | Mandatory (`"none"` -> HTTP 400). Canonical values: `"low"`, `"high"` (default), `"max"`. Reasoning tokens count inside `completion_tokens`. Server **ignores** `max_reasoning_tokens` and `reasoning.max_tokens`—no wire-level reasoning-token cap exists. |
| Redacted SSE reasoning | Verified | During thinking, `api.subq.ai` streams `209`-byte `{"delta": {"reasoning": null}}` chunks (~2.5 reasoning tokens/chunk), followed by one encrypted `"reasoning": "rt1.0..."` transition token on the first visible `content` chunk. |
| Reverse-proxy stream ceiling | **~1,800s (30m)** | `req_proxy_*` sends `: keepalive` every 15s and cleanly terminates HTTP/1.1 chunked streams (`0\r\n\r\n`, no `[DONE]`, no `usage`) at ~1,800s regardless of client `--timeout`. On ~2M–4M-token packs (~12–16 tok/s decode), use `--reasoning low` so `reasoning + answer` completes well under ~23K tokens / 30 min. |
| Token cap field | Verified | Send `max_tokens` (never `max_completion_tokens`). Omit `temperature` (fixed at `1`). |
| Strict `json_schema` | Verified | `response_format: {"type": "json_schema", "json_schema": {"name": "answer", "strict": true, "schema": {...}}}` returned exact valid JSON (`{"parity": "odd", "sum": 42}`). |
| Image attachment | Verified | Standard `{"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}` works natively; `prompt_tokens_details.multimodal_tokens.image` reports image token count. |
| PDF attachment | Verified | Standard `{"type": "file", "file": {"filename": "test.pdf", "file_data": "data:application/pdf;base64,..."}}` extracted embedded PDF text (`MINOAN KOTHAR`) directly with no plugin header needed. |
| Automatic prefix caching | **99.1% cache hit** | Two consecutive calls sharing a 3,328-token `<context_pack>` prefix with different `<task>` suffixes reported `cached_tokens: 0` on call 1 and `cached_tokens: 3328` (out of `3358` total prompt tokens) on call 2—with **no `cache_control` blocks required**. |

## 3. Measured `POST /v1/systemone` Schema (`subq-snap-latest`)

Request:
```json
{
  "model": "subq-snap-latest",
  "state": "<context_pack>...</context_pack>",
  "questions": {
    "touches_auth": {"type": "noul", "instructions": "..."},
    "risk_tier": {"type": "choice", "instructions": "...", "criteria": {"security_review": "...", "trivial": "..."}},
    "urgency": {"type": "score", "instructions": "...", "criteria": ["Minimal", "Standard", "Thorough"]}
  }
}
```

Response (`200 OK`):
- `answers.<key>` returns:
  - `noul`: `{"type": "noul", "noul": 0.9756}` (float probability of yes; no separate `confidence` field).
  - `choice`: `{"type": "choice", "choice": "security_review", "probabilities": {...}, "confidence": 0.9916}`.
  - `score`: `{"type": "score", "score": 1.8378, "legend": {"0": "...", "1": "...", "2": "..."}, "probabilities": {"0": ..., "1": ..., "2": ...}, "confidence": 0.7566}`.
- `usage`: `{"input_tokens": 207, "output_tokens": 0}`.
