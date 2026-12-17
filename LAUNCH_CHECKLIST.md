# SIFT launch checklist

Use this before sharing the live link with a bank, fintech team or reviewer.

## Product and pages
- [ ] Home page check works for message, link and screenshot (desktop and phone).
- [ ] Result shows verdict, evidence, next steps and honest limits.
- [ ] `/how-it-works`, `/for-banks`, `/pricing`, `/faq`, `/contact` load and have no broken links.
- [ ] `/privacy`, `/terms`, `/security` load and match what the app really does.
- [ ] Headings and copy are plain, warm and free of fake claims, fake customers or fake numbers.
- [ ] `/account` sign-up, sign-in, sign-out and refresh-stays-signed-in work.
- [ ] History clear button works on the home page.

## Accounts and keys
- [ ] Sign-up rejects a duplicate email and a short password.
- [ ] Sign-in with the wrong password gives a generic error.
- [ ] Password is stored as a salted scrypt hash, never plain text.
- [ ] Session cookie has `HttpOnly`, `SameSite=Lax` and `Secure` on Render.
- [ ] Logout stops the old cookie from working.
- [ ] Create a key on `/account`; the key is shown once and only a hash is stored.
- [ ] Rotate a key: old key returns 401 and the new key works.
- [ ] Revoke a key: it returns 401.
- [ ] Up to 10 active keys; the 11th is refused with a clear message.

## Usage and limits
- [ ] Daily usage is recorded per key per UTC day in `key_usage`.
- [ ] Free demo limit is 100 checks/day, Starter 2,000, Growth 20,000.
- [ ] The account usage meter matches the database for today.
- [ ] Hitting the daily limit returns HTTP 429 with a friendly message and `Retry-After`.
- [ ] A batch that does not fit the remaining quota is rejected before it runs.
- [ ] Changing the plan label changes the daily limit right away and charges no money.
- [ ] Per-minute rate limits return 429 when exceeded.

## Privacy and security
- [ ] Checked message text and links are not in the database or app logs.
- [ ] Feedback rows contain only rating, level, mode and time.
- [ ] Contact messages are saved and visible to the admin only.
- [ ] `/sift-ops-console` (or `SIFT_ADMIN_PATH`) returns 404 when `ADMIN_TOKEN` is empty.
- [ ] Admin login works with `ADMIN_TOKEN`; wrong token gives 401; logout clears the cookie.
- [ ] `ADMIN_TOKEN` is long, random, secret, and not in git.
- [ ] `SIFT_COOKIE_SECURE=1` on Render.
- [ ] No API keys, passwords, tokens or `.env` files in the repo or screenshots.

## Database and ops
- [ ] `DATABASE_URL` points to Render Postgres; `/healthz` shows `"database":"ok"`.
- [ ] New tables are created on startup; an older SQLite DB upgrades its `api_keys` columns.
- [ ] Restart or redeploy keeps accounts, keys and usage counts.
- [ ] Startup log is one JSON line and contains no secrets.
- [ ] Render health check path is `/api/health` and the plan is free.
- [ ] Backup plan noted (Render database limits checked).

## Tests and CI
- [ ] `python -m pytest -q --cov=app --cov-report=term-missing` passes locally.
- [ ] GitHub Actions CI is green on the latest `main` commit.
- [ ] `git diff` of remote `main` matches the local commit.

## Before a paid rollout (not done yet)
- [ ] Email verification, password reset and two-factor sign-in.
- [ ] Razorpay or Stripe Checkout with signed webhook verification.
- [ ] Written refund, tax and invoice policy.
- [ ] Shared rate-limit store (Redis) if running more than one instance.
- [ ] Database backups and a written incident drill.
- [ ] Real Indian scam message evaluation set before making broader accuracy claims.
