# Security notes

SIFT is an early-stage scam-message and link checker. It is not a certified fraud detection system, and it does not verify senders, websites or claims. These notes describe how the service is built, how to rotate keys, and what to do if something goes wrong.

## Reporting a vulnerability

Email **alfintomgeorge10747@gmail.com** with a short description, steps to reproduce and impact. Please do not access other users' data, run disruptive traffic, or test against real victim messages. We aim to reply within 72 hours. There is no paid bug bounty.

## Data handling

- Submitted messages, links and analysis results are processed in memory for the request and are **not** written to the database or application logs.
- Local browser history (`localStorage`) stays on the user's device and can be cleared from the UI.
- Feedback: the helpful / not-helpful state stays in the browser. The tap is also counted in the database with only the rating, risk level and mode — never the checked text.
- Screenshot OCR runs in the browser with Tesseract.js. The image is not uploaded to SIFT.
- SIFT does not open submitted links, follow redirects, query DNS or call external reputation or AI services.
- Contact form messages (name, email, message) are saved so the team can reply.
- The hosting platform (Render) may keep standard request logs such as IP address, path, status and time. The app does not build user profiles from them.

### What the database stores

The app uses Postgres when `DATABASE_URL` is set, and SQLite (`data/sift.sqlite3` or `SIFT_DB_PATH`) for local development and tests. Tables are created on startup, with additive column migrations for older SQLite files.

| Table | Stores |
| --- | --- |
| `accounts` | Email, company/team name, plan label, creation time and a salted **scrypt hash** of the password (never plain text). |
| `sessions` | SHA-256 hash of each session token, account id, creation and expiry time. The raw token lives only in the `HttpOnly` cookie. |
| `api_keys` | SHA-256 hash of each key, 16-character prefix, label, plan, account id, timestamps, request count and revoked time. Never the full key. |
| `key_usage` | `(key_id, day, checks)` per UTC day. Used to enforce daily plan limits and show usage. |
| `feedback` | Rating (helpful or not), risk level, mode and time. No message text. |
| `contact_messages` | Name, email, message and time from the contact form. |

## Accounts and sessions

- Passwords are hashed with `hashlib.scrypt` (N=16384, r=8, p=1), a random 16-byte salt per account and a 32-byte key. Comparison is constant-time.
- Password rules: at least 8 characters, maximum 128. Emails are stored lowercased and must be unique.
- Session tokens are random (`secrets.token_urlsafe(32)`), valid for 30 days, and stored only as SHA-256 hashes.
- Cookie `sift_session`: `HttpOnly`, `SameSite=Lax`, `Path=/`, and `Secure` on HTTPS or when `SIFT_COOKIE_SECURE=1`. Set `SIFT_COOKIE_SECURE=1` on Render.
- Logout deletes the session row on the server and clears the cookie. Rotating a leaked session is done by changing the password manually in the database and deleting the account's `sessions` rows (there is no password-reset UI yet; see limits).
- State-changing account and contact calls require the custom `X-SIFT-Request: web` header from the SIFT frontend, or a matching `Origin`/`Referer`. A cross-site form cannot send that header, and the app has no CORS middleware, so this works with `SameSite=Lax` cookies as basic CSRF protection.
- Signup and login are rate-limited per IP (`SIFT_AUTH_RATE_LIMIT`, default 40 per minute).
- Errors do not say whether an email exists. Wrong login returns one generic message.

## API keys and rotation

- Keys are generated with `secrets.token_urlsafe(24)` and prefixed `sift_live_`.
- Only a SHA-256 hash, prefix, label, plan, timestamps and counters are stored. Keys are shown once.
- Keys are sent in `X-API-Key` or `Authorization: Bearer`. Always use HTTPS in production (Render provides HTTPS).
- Account keys can be created, rotated and revoked on `/account`, or through the account API:
  - `POST /api/account/keys` creates a key for the signed-in account (max 10 active keys).
  - `POST /api/account/keys/{id}/rotate` revokes the old key immediately and returns a new secret once. Label and plan stay the same.
  - `POST /api/account/keys/{id}/revoke` marks the key revoked. Revoked keys get HTTP 401.
- Standalone demo keys from `POST /api/v1/keys` still work for the `/for-banks` demo. They are not tied to an account and get their own 100 checks/day limit.
- **If a key leaks:** sign in, open `/account`, press **Rotate** on the key (or **Revoke** if it is not needed), copy the new key, update the caller, then check `today_checks` and `last_used_at` on the key row. If you suspect misuse, revoke instead of rotating and contact the team.
- Do not commit keys, paste them in issues or email them, or log the `X-API-Key` header at your proxy.

## Usage limits and abuse controls

- Daily plan limits are enforced by the API from the `key_usage` table: Free demo 100, Starter 2,000, Growth 20,000 checks per day per account. A batch counts each item and is rejected before running if it does not fit.
- Daily limits reset at midnight UTC. Daily responses include `X-SIFT-Plan`, `X-SIFT-Daily-Limit`, `X-SIFT-Daily-Used` and `X-SIFT-Daily-Remaining`. A limit hit returns HTTP 429 with `Retry-After`.
- Per-minute limits are in-memory and fit one Render instance:
  - Public single checks: 120/min per IP (`SIFT_PUBLIC_RATE_LIMIT`).
  - Partner API calls: 60/min per key (`SIFT_KEY_RATE_LIMIT`).
  - Standalone demo key creation: 10/hour per IP (`SIFT_KEY_ISSUE_RATE_LIMIT`).
  - Contact form: 20/hour per IP (`SIFT_CONTACT_RATE_LIMIT`).
  - Feedback: 60/min per IP.
  - Admin login: 20/min per IP (`SIFT_ADMIN_RATE_LIMIT`).
- Before scaling to multiple instances, move the per-minute limiter to Redis or another shared store.
- Batch endpoint: maximum 25 items per call; each item has the same 10,000-character message and 2,048-character URL limits.

## Admin console

- The internal ops console is served at `SIFT_ADMIN_PATH` (default `/sift-ops-console`). It shows accounts, key counts, daily usage totals, feedback totals and latest contact messages. It never shows message text, passwords, hashes or full keys.
- If `ADMIN_TOKEN` is not set, the console page and admin APIs return 404. Set a long random token (for example `openssl rand -hex 32`) in the Render environment.
- Admin login compares the token in constant time and sets an `HttpOnly`, `SameSite=Lax` cookie valid for 12 hours (`Secure` on HTTPS). Scripts can also send `X-Admin-Token: <token>`.
- Change `ADMIN_TOKEN` in Render and redeploy to invalidate existing admin cookies. Rotate it if it leaks. Do not put the token in a URL or commit it.
- Pick a non-obvious `SIFT_ADMIN_PATH` too. The token is the real protection; the path only reduces noise.

## Incident response steps

1. **Stay calm and contain.** If a key leaks, revoke it on `/account` (or mark `revoked_at` in the database) so it stops working immediately. If an account password leaks, delete that account's rows from `sessions`, set a new scrypt hash, and tell the account owner. If `ADMIN_TOKEN` leaks, replace it in Render env vars and redeploy; all admin cookies become invalid.
2. **Check what was touched.** Look at `api_keys` (`revoked_at`, `last_used_at`, `request_count`), `key_usage` daily counts, and Render request logs. Message text is not stored, so there is no message corpus to leak from the app database.
3. **Rotate secrets.** Rotate Postgres credentials from Render if you suspect database access. Rotate `ADMIN_TOKEN` and any connected GitHub secrets. Never reuse the old values.
4. **Protect users.** If an active key was abused, tell the affected account owner what happened, which key was revoked and when. If contact data was exposed, email affected people plainly. If money or accounts may be at risk, advise calling their bank and reporting at cybercrime.gov.in or 1930.
5. **Fix and verify.** Patch the cause, add a test if possible, redeploy, and confirm `/healthz`, sign-in, key auth and admin access behave correctly.
6. **Write it down.** Record the time, what happened, what changed and follow-up work. Keep it short and honest.
7. **Legal and reporting.** If personal data or financial data may have been exposed, take advice on whether Indian IT Act / DPDP notification duties apply. Do not hide an incident.

## Input safety

- Request bodies are validated with Pydantic; message and URL lengths are bounded. All SQL uses parameters, never string-built queries.
- The frontend creates DOM nodes with `textContent` and does not use `innerHTML` for API data or user data.
- URL inspection uses Python's `urllib.parse` only and never performs network access.
- Errors from the model fall back to the rules-only engine and never fabricate a score.

## Known limits and risks

- Model accuracy is measured on the public UCI SMS Spam Collection held-out split (99.28%). Real Indian scam messages may differ.
- A low-indicator result is not proof of safety. Users must still verify through official channels.
- There is no email verification, password reset, two-factor sign-in or billing identity check yet. Add these before a paid rollout.
- Plan labels are self-selected and no payment is processed. Add Razorpay or Stripe checkout and signed webhooks as the next step.
- On Render's free plan, a free Postgres database has account limits and can expire; check the Render dashboard. Back up data before any migration.
- Per-minute rate limits are in-memory; daily usage limits are stored in the database.
- The CI workflow checks tests, coverage and service startup; it does not perform a penetration test.

## Safe deployment checklist

- Confirm `render.yaml` start command uses `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
- Confirm the health check path is `/api/health`; `/healthz` also checks the database.
- Set `DATABASE_URL` from a Render Postgres instance, `SIFT_COOKIE_SECURE=1`, a long random `ADMIN_TOKEN`, and a non-default `SIFT_ADMIN_PATH`.
- Do not add message logging in proxy or platform settings.
- Keep `SIFT_DB_PATH` unset on Render when `DATABASE_URL` is set.
- Monitor the public key-issue endpoint and tighten rate limits if abused.
- Run the checks in `LAUNCH_CHECKLIST.md` after each deploy.
