# Deploying SIFT on Render

This guide deploys SIFT as one Python web service with a Render Postgres database. No paid service, card or checkout is needed.

## What you need

- The `AlfinTG/SIFT` repo on GitHub `main`.
- A Render account connected to GitHub.
- About 10 minutes.

## Option A — Blueprint (render.yaml)

`render.yaml` defines:
- a free Python web service named `sift`
- a free Postgres database named `sift-db`
- `DATABASE_URL` wired from the database into the web service
- `SIFT_COOKIE_SECURE=1`
- `ADMIN_TOKEN` (you enter it in the Render dashboard; it is not stored in git)

Steps:

1. Open Render Dashboard → **New +** → **Blueprint**.
2. Pick `AlfinTG/SIFT`. Keep branch `main`. Apply the Blueprint.
3. Render asks for `ADMIN_TOKEN` (marked sync:false) and `SIFT_ADMIN_PATH` (marked sync:false, optional). Fill:
   - `ADMIN_TOKEN`: a long random value, for example from `openssl rand -hex 32`. Keep it private.
   - `SIFT_ADMIN_PATH`: an optional non-obvious path, for example `/ops-4f8c2a`. Leave empty to use `/sift-ops-console`.
4. If Render does not offer a free Postgres instance on your account, or the Blueprint stops on the database block, use **Option B** and delete the `databases:` block from your fork if needed. The web service itself stays on the free plan.
5. Wait for the deploy to finish. Open `https://<your-service>.onrender.com/api/health`. It must return `{"status":"ok","service":"sift"}`. Also open `/healthz`; it must show `"database":"ok"`.

## Option B — Manual web service + Postgres

1. Render Dashboard → **New +** → **PostgreSQL**.
   - Name: `sift-db`
   - Plan: Free (if available; otherwise the smallest plan is a paid service, so ask the owner first)
   - Database name: `sift`
   - User: `sift`
   - Region: same region as the web service
   - Create it and copy the **Internal Database URL**.
2. Render Dashboard → **New +** → **Web Service** → connect `AlfinTG/SIFT`.
   - Name: `sift`
   - Runtime: Python
   - Branch: `main`
   - Region: same as the database
   - Build command: `pip install -r requirements.txt`
   - Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - Health check path: `/api/health`
   - Plan: Free
3. Add environment variables on the web service:

| Key | Value | Required |
| --- | --- | --- |
| `DATABASE_URL` | Internal Database URL from step 1 | Yes, for Postgres |
| `SIFT_COOKIE_SECURE` | `1` | Yes on Render |
| `ADMIN_TOKEN` | long random secret | Yes, to use admin |
| `SIFT_ADMIN_PATH` | e.g. `/ops-4f8c2a` | Optional (default `/sift-ops-console`) |

4. Deploy. Tables are created automatically on startup. No manual migration step is needed.
5. Open `/api/health` and `/healthz`.

Optional tuning variables: `SIFT_PUBLIC_RATE_LIMIT` (120), `SIFT_KEY_RATE_LIMIT` (60), `SIFT_KEY_ISSUE_RATE_LIMIT` (10), `SIFT_AUTH_RATE_LIMIT` (40), `SIFT_CONTACT_RATE_LIMIT` (20), `SIFT_ADMIN_RATE_LIMIT` (20), `SIFT_LOG_LEVEL` (`INFO`).

Do not set `SIFT_DB_PATH` on Render when `DATABASE_URL` is set.

## First admin login

1. Make sure `ADMIN_TOKEN` is set and the service was redeployed after you set it.
2. Open `https://<your-service>.onrender.com/<SIFT_ADMIN_PATH>` (default `/sift-ops-console`).
3. Enter the same `ADMIN_TOKEN` value. The console shows accounts, key counts, daily usage totals, feedback totals and latest contact messages.
4. If `ADMIN_TOKEN` is empty, the page returns 404 by design.

## First customer account

1. Open `/account` → **Create account**.
2. Enter company name, email and a password of at least 8 characters.
3. Choose a plan label (Free demo / Starter / Growth). This is a label only; no payment is taken.
4. Press **Create a key**, copy it once, and try:

```bash
curl -s -X POST https://YOUR-SERVICE.onrender.com/api/v1/analyze \
  -H "Content-Type: application/json" \
  -H "X-API-Key: sift_live_..." \
  -d '{"message":"Your refund is pending. Scan the QR code and enter your UPI PIN immediately."}'
```

Check the response headers `X-SIFT-Plan`, `X-SIFT-Daily-Limit`, `X-SIFT-Daily-Used` and `X-SIFT-Daily-Remaining`. Refresh `/account` to see the usage meter move.

## Verify the deploy (5 minutes)

- [ ] `/api/health` returns `{"status":"ok","service":"sift"}`.
- [ ] `/healthz` returns 200 with `"database":"ok"`.
- [ ] `/account`: sign up, sign out, sign in again, then refresh and stay signed in.
- [ ] Create a key, run one check, see the usage count increase by 1.
- [ ] Rotate the key: the old key returns 401, the new key works.
- [ ] Revoke a key: it returns 401.
- [ ] Hit a daily limit on a test account (or check the 429 message with a low test limit locally). The error is friendly and includes `Retry-After`.
- [ ] `/sift-ops-console` (or your custom path) loads with the admin token and shows the new account and today's usage.
- [ ] Submit the form on `/contact`; it appears in the admin console and shows the team email.
- [ ] Confirm checked message text is not in the database (see below).

To check the database from a Render shell or local `psql`:

```sql
SELECT email, company_name, plan FROM accounts;
SELECT key_prefix, label, plan, revoked_at, request_count FROM api_keys;
SELECT day, SUM(checks) FROM key_usage GROUP BY day ORDER BY day DESC;
SELECT id, email, left(message, 40) FROM contact_messages ORDER BY id DESC LIMIT 5;
```

There is no table for checked messages or links. `feedback` has no message column.

## Local development

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export ADMIN_TOKEN=dev-admin-token
python -m uvicorn app.main:app --reload
```

Without `DATABASE_URL`, SIFT uses SQLite at `data/sift.sqlite3` (or `SIFT_DB_PATH`). Set `ADMIN_TOKEN=dev-admin-token`, then open `/sift-ops-console` and enter the token. Local cookies do not need `SIFT_COOKIE_SECURE=1` because the default is auto-detect.

## Notes and limits

- Render provides HTTPS, so `Secure` cookies work with `SIFT_COOKIE_SECURE=1`.
- Render's free Postgres has storage/time limits and may not include backups. Check the current Render terms before real customer data. Take a manual backup or upgrade before a paid pilot.
- Free web services sleep when idle. The first request after sleep can be slow. The database stays intact.
- Structured startup logs are one JSON line per start and shutdown, visible in Render logs. Passwords, keys, session tokens and the admin token are not logged.
- Payment checkout (Razorpay or Stripe) is documented as the next step and is not connected. No card is needed for this deployment.

## Next step after launch: payments

Do not wire checkout until the pilot terms and refund policy are ready. When you do:
1. Add Razorpay or Stripe Checkout on the account page.
2. Verify the payment webhook signature on the server.
3. Update the account `plan` only after a verified webhook, not from the browser.
4. Keep plan changes audit-logged and show prices and taxes clearly before payment.
