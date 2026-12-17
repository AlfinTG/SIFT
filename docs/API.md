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
| `POST /api/contact` | 20 / hour per IP | `SIFT_CONTACT_RATE_LIMIT` |
| `POST /api/auth/signup`, `/api/auth/login` | 40 / minute per IP | `SIFT_AUTH_RATE_LIMIT` |
| `POST /api/admin/login` | 20 / minute per IP | `SIFT_ADMIN_RATE_LIMIT` |

Responses include `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset` and `X-SIFT-API-Version: v1`. A `429` response includes `Retry-After`.

### Daily plan limits

Account keys share one daily quota by plan: Free demo 100 checks/day, Starter 2,000, Growth 20,000. Standalone demo keys from `POST /api/v1/keys` get 100 checks/day each. A single check costs 1; a batch costs the number of items and is rejected before running if it does not fit. Limits reset at midnight UTC. Responses include `X-SIFT-Plan`, `X-SIFT-Daily-Limit`, `X-SIFT-Daily-Used` and `X-SIFT-Daily-Remaining`. A daily-limit `429` has a clear message and `Retry-After`.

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
  "plan_label": "Free demo",
  "daily_limit_checks": 100,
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

## Accounts, keys, contact and feedback

Cookie-authenticated account endpoints use an `HttpOnly`, `SameSite=Lax` session cookie (`sift_session`) and accept the custom `X-SIFT-Request: web` header (or a matching `Origin`) for state changes.

| Method and path | What it does |
| --- | --- |
| `POST /api/auth/signup` | `{email, password, company_name}` creates an account (plan `demo`), sets the session cookie, returns the account. Duplicate email → `409`. |
| `POST /api/auth/login` | `{email, password}` signs in and sets the session cookie. Wrong details → `401` with a generic message. |
| `POST /api/auth/logout` | Deletes the server session and clears the cookie. |
| `GET /api/auth/me` | Returns the signed-in account (`id`, `email`, `company_name`, `plan`, `plan_label`, `daily_limit`, `created_at`). |
| `GET /api/account/keys` | Lists the account's keys with `today_checks`, `daily_limit`, `revoked_at`, plus `usage_today`, `daily_limit`, `active_keys`. Never returns secrets. |
| `POST /api/account/keys` | `{label}` creates a key for the signed-in account. Secret is returned once. Max 10 active keys. |
| `POST /api/account/keys/{id}/rotate` | Revokes the old key immediately and returns a new secret once. |
| `POST /api/account/keys/{id}/revoke` | Marks the key revoked (idempotent). |
| `PATCH /api/account/plan` | `{plan: "demo" | "starter" | "growth"}` changes the plan label and daily limit for the account and its active keys. No payment is charged. |
| `POST /api/feedback` | `{helpful, level, mode}` stores a feedback count without message text. |
| `POST /api/contact` | `{name, email, message}` stores the contact message and returns the team email. |
| `GET /healthz` | Checks the service and database (`{"status":"ok","service":"sift","database":"ok"}`). |

### Admin endpoints

Enabled only when `ADMIN_TOKEN` is set (otherwise `404`). The console page is served at `SIFT_ADMIN_PATH` (default `/sift-ops-console`). Admin requests use the `sift_admin` cookie from `POST /api/admin/login` (`{token}`), or an `X-Admin-Token` header.

- `POST /api/admin/login` — verifies the token in constant time and sets an `HttpOnly` cookie for 12 hours.
- `POST /api/admin/logout` — clears the admin cookie.
- `GET /api/admin/overview` — accounts, key counts, active keys, daily usage totals, feedback totals and latest contact messages.

## Errors

- `401` — missing, invalid or revoked API key: `{"detail": "API key required. ..."}`, `{"detail": "Invalid API key."}` or a revoked-key message. Also returned for account endpoints without a valid session or for admin endpoints without a valid token.
- `422` — validation error from FastAPI with `detail` array (blank input, too long, invalid incident status, empty batch, more than 25 items, duplicate ids).
- `429` — rate limit reached, with `Retry-After` header.
- `500` — unexpected server error; the app attempts to keep rules/URL checks working for model failures.

## Frontend usage

The web app calls `POST /api/analyze` with the same request shape. It renders `assessment`, the Evidence Trail, the model panel, URL checks, limits and next steps. History stays in browser `localStorage`; feedback state stays in the browser and the tap is counted on the server without message text. Screenshot OCR runs in the browser with Tesseract.js and sends only extracted text after the user confirms.

## Privacy

SIFT does not write submitted messages, links or results to a database. The database stores accounts (email, company name, plan label, salted scrypt password hash), hashed session tokens, hashed API keys with labels/counters/revoked time, per-key daily usage counts, feedback counts without message text, and contact form messages. It uses Postgres when `DATABASE_URL` is set and SQLite otherwise. Hosting logs may include standard request metadata such as IP and timestamp. See `docs/SECURITY.md` and `/privacy`.
