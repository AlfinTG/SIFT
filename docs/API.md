# SIFT API reference (v1)

SIFT checks suspicious messages and links and returns structured evidence. It does not store submitted messages or links, open URLs, follow redirects, query DNS, or call external reputation/AI services. Interactive OpenAPI docs are available at `/docs`.

Base URL: the origin where the service is deployed. All request and response bodies are JSON.

## Authentication

- `POST /api/analyze` is public and rate-limited by IP.
- `POST /api/v1/analyze` and `POST /api/v1/batch` require a demo API key.
- Send the key in `X-API-Key: sift_live_...` or `Authorization: Bearer sift_live_...`.
- Issue a demo key with `POST /api/v1/keys`. The key is shown once; only a SHA-256 hash, prefix, label and usage counters are stored.

## Rate limits

| Endpoint | Limit (default) | Header/bucket |
| --- | --- | --- |
| `POST /api/analyze` | 120 / minute per IP | `SIFT_PUBLIC_RATE_LIMIT` |
| `POST /api/v1/analyze`, `/api/v1/batch` | 60 / minute per key | `SIFT_KEY_RATE_LIMIT` |
| `POST /api/v1/keys` | 10 / hour per IP | `SIFT_KEY_ISSUE_RATE_LIMIT` |

Responses include `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset` and `X-SIFT-API-Version: v1`. A `429` response includes `Retry-After`.

## Endpoints

### `GET /api/health`

```json
{"status": "ok", "service": "sift"}
```

### `GET /api/meta`

Returns product and API version, model availability, measured evaluation summary, rule list, input limits, rate limits and the privacy statement.

### `POST /api/analyze` (public, no key)

Request body:

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message` | string | No | Up to 10,000 characters. A non-blank `message` or `url` is required. |
| `url` | string or null | No | Up to 2,048 characters. Parsed only when URL inspection is enabled. |
| `include_url_inspection` | boolean | No | Defaults to `true`. |
| `incident_status` | string | No | `received_only` (default), `clicked_link`, `shared_personal_data`, `shared_credentials`, `made_payment`. Changes `next_steps`. |

Example:

```json
{
  "message": "Your refund is pending. Scan the QR code and enter your UPI PIN immediately.",
  "incident_status": "received_only"
}
```

Response body:

| Field | Type | Meaning |
| --- | --- | --- |
| `assessment.level` | `low_indicators` \| `moderate` \| `high` \| `critical` | Overall risk level. Not a fraud probability. |
| `assessment.summary` | string | One-line plain-language summary. |
| `assessment.uncertain` | boolean | Always `true`; SIFT does not verify safety. |
| `assessment.confidence` | `high` \| `medium` \| `low` | Strength of the evidence found (not a probability). |
| `assessment.confidence_basis` | string | Plain-language explanation of the confidence label. |
| `assessment.contributing_sources` | array | Sources that contributed: `rule`, `url`, `ml`. |
| `model.available` | boolean | Whether the local model produced a prediction. |
| `model.status` | `available` \| `unavailable` \| `error` \| `not_run` | Model state. |
| `model.prediction` | `SCAM` \| `LEGITIMATE` \| null | Null in fallback mode. |
| `model.score` | number \| null | Uncalibrated score 0–1; `score_name` is `model_score_not_calibrated_probability`. |
| `model.model_version` | string \| null | Artifact filename when available. |
| `model.limitation`, `model.limitations` | string, array | Model scope/fallback explanation. |
| `signals` | array | Evidence Trail. Each has `source`, `signal_id`, `evidence`, `reason`, `severity`, `recommended_action`. |
| `urls` | array | Per-URL structural inspection with `valid`, `host`, `scheme`, `signals`, `error`. |
| `limitations` | array | What SIFT cannot verify. |
| `next_steps` | array | Safe actions for the chosen incident status. |

Rules are authoritative. A SCAM model prediction adds one medium supporting signal; a LEGITIMATE prediction adds no signal and never suppresses rule or URL findings. Missing or unreadable artifacts return `model.available: false`, `prediction: null`, `score: null` and no `ml` signal.

### `POST /api/v1/keys` (public demo)

Request: `{"label": "support-desk-pilot"}` (`label` optional, max 60 chars).

Response (`201`):

```json
{
  "api_key": "sift_live_...",
  "key_prefix": "sift_live_abcd12",
  "label": "support-desk-pilot",
  "created_at": "2026-12-17T12:00:00+00:00",
  "plan": "demo",
  "limit_per_minute": 60,
  "note": "Copy this key now. SIFT stores only a hash of it and cannot show it again."
}
```

### `POST /api/v1/analyze` (API key)

Same request and response as `POST /api/analyze`, with `X-API-Key` or Bearer auth. Rate limit is per key.

### `POST /api/v1/batch` (API key)

Checks 1 to 25 items in one call. Each item extends the single-check request with an optional `id` (max 64 chars; must be unique when provided). Response:

```json
{
  "api_version": "v1",
  "count": 2,
  "results": [
    {
      "id": "ticket-1",
      "assessment": { "...": "same shape as single analysis" },
      "model": { "...": "..." },
      "signals": [],
      "urls": [],
      "limitations": [],
      "next_steps": []
    }
  ]
}
```

Example:

```bash
curl -X POST https://YOUR-SERVICE.onrender.com/api/v1/batch \
  -H "Content-Type: application/json" \
  -H "X-API-Key: sift_live_..." \
  -d '{"items":[{"id":"ticket-1","message":"Pay ₹799 registration fee for this internship today."},{"id":"ticket-2","url":"https://bit.ly/offer"}]}'
```

## Errors

- `401` — missing or invalid API key: `{"detail": "API key required. ..."}` or `{"detail": "Invalid API key."}`.
- `422` — validation error from FastAPI with `detail` array (blank input, too long, invalid incident status, empty batch, more than 25 items, duplicate ids).
- `429` — rate limit reached, with `Retry-After` header.
- `500` — unexpected server error; the app attempts to keep rules/URL checks working for model failures.

## Frontend usage

The web app calls `POST /api/analyze` with the same request shape. It renders `assessment`, the Evidence Trail, the model panel, URL checks, limits and next steps. History and feedback stay in browser `localStorage`. Screenshot OCR runs in the browser with Tesseract.js and sends only extracted text after the user confirms.

## Privacy

SIFT does not write submitted messages, links or results to a database. API keys are stored hashed in SQLite. Hosting logs may include standard request metadata such as IP and timestamp. See `docs/SECURITY.md` and `/privacy`.
