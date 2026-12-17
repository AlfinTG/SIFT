# SIFT — Scam check for UPI-era India

**Sift the scam before you pay.** SIFT checks suspicious SMS, WhatsApp messages and links and explains the warning signs in plain language. It combines a deterministic rule engine, a trained text classifier and a local link structure check. Every result shows an Evidence Trail, safe next steps and clear limits.

Live service: deploy this repo with `render.yaml` (see [Deployment](#deployment-render)). Product brief for reviewers: [`PRODUCT.md`](PRODUCT.md).

> **Privacy:** on the hosted app, your message goes to the SIFT server for analysis and is not stored. Links are read by structure only and never opened. Recent checks stay in your browser. The account email, salted password hash, hashed API keys, daily usage counts, feedback taps (no message text) and contact form messages are stored in the app database.

## What is in the product

- **Check a message, link or screenshot** from one mobile-first page.
  - Message tab: paste text or load a sample.
  - Link tab: structure-only check (shorteners, IP hosts, punycode, embedded credentials, deep subdomains, encoded components).
  - Screenshot tab: text is read in your browser with Tesseract OCR; the image is not uploaded.
- **Evidence-first result**: risk level, evidence-strength label, plain-language summary, incident-specific next steps, each signal with the phrase that triggered it, model status, and “what SIFT cannot verify”.
- **Local history and feedback** in `localStorage` (last 8 checks). Clear with one button. Feedback taps are also counted without message text.
- **Team accounts**: email + password sign-up/sign-in, salted scrypt password hashes, `HttpOnly` session cookies, logout, `/account` page with company name, plan label, usage meter and API key create/rotate/revoke.
- **Plans with real limits**: Free demo 100 checks/day, Starter 2,000, Growth 20,000 (account-wide daily quota, enforced by the API; labels only, no payment charged yet).
- **Database**: Postgres when `DATABASE_URL` is set, SQLite fallback for local dev and tests. Tables are created on startup. Checked messages and links are never stored.
- **Safe reporting guidance** for `cybercrime.gov.in` and helpline `1930`.
- **Product pages**: `/how-it-works`, `/for-banks`, `/pricing`, `/privacy`, `/security`, `/terms`, `/faq`, `/contact`, `/account`. Internal ops console at `SIFT_ADMIN_PATH` (default `/sift-ops-console`, needs `ADMIN_TOKEN`).
- **Partner API v1**: demo API keys (stored hashed), single check, batch check (up to 25 items), rate limits, daily plan limits, `/api/meta` and OpenAPI docs at `/docs`.

## Measured model accuracy

The classifier is TF-IDF (word 1–2 grams + character 3–5 grams) with Logistic Regression, trained on the public **UCI SMS Spam Collection v.1** (5,574 labeled English SMS: 4,827 legitimate, 747 spam). Split: stratified random 80/20 (4,459 train, 1,115 held-out test, random state 42). The artifact is committed at `ml/artifacts/message_classifier.joblib`.

| Class (held-out test set) | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| SCAM (spam) | 0.9862 | 0.9597 | 0.9728 | 149 |
| LEGITIMATE (ham) | 0.9938 | 0.9979 | 0.9959 | 966 |

**Overall accuracy: 99.28% (1,107 / 1,115).** Confusion matrix: 964 true negatives, 2 false positives, 6 false negatives, 143 true positives.

**Limits:** measured only on the held-out **public SMS spam test set** (English SMS from the UK/Singapore, 2011). Real Indian scam messages — UPI refunds, fake internships, KYC/OTP phishing, Hinglish or regional-language text — may differ, and accuracy on them is not measured here. The score is not a calibrated probability and never overrides rule findings. Full report: [`docs/MODEL_EVALUATION.md`](docs/MODEL_EVALUATION.md) and [`docs/model_evaluation.json`](docs/model_evaluation.json).

Dataset: <https://archive.ics.uci.edu/dataset/228/sms+spam+collection> (Almeida, Gómez Hidalgo, Yamakami, ACM DOCENG 2011). Reproduce:

```bash
python -m ml.download_sms_spam
python -m ml.train_public_sms
```

## Architecture

```
frontend/*.html + styles.css + account.css + app.js + teams.js + account.js + contact.js + admin.js
        │  POST /api/analyze  (public single check)
        │  POST /api/v1/analyze | /api/v1/batch (API key)
        │  /api/auth/*, /api/account/*, /api/contact, /api/feedback, /api/admin/*
        ▼
app/main.py (FastAPI 1.0.0)
  ├─ rules.py          deterministic, authoritative (6 rules)
  ├─ classifier.py ──► ml/classifier.py ──► ml/artifacts/message_classifier.joblib
  ├─ url_inspector.py  local parsing only, never opens links
  ├─ accounts.py       accounts, scrypt password hashes, hashed sessions, admin overview
  ├─ keystore.py       hashed API keys, plans, rotation/revocation, daily usage counts
  ├─ sift_db.py        Postgres (DATABASE_URL) or SQLite; auto tables + column migrations
  ├─ plans.py          Free demo / Starter / Growth labels and daily limits
  ├─ ratelimit.py      in-memory per-IP / per-key minute limits
  └─ guidance.py       incident-aware next steps
```

- **Rules are authoritative.** A critical rule verdict can never be lowered by the model.
- **Model adds support only.** A SCAM prediction adds one medium signal; a LEGITIMATE prediction adds none and never hides rules.
- **Fallback is honest.** Missing/unreadable artifact → `model.status = "unavailable"` or `"error"`, `prediction: null`, `score: null`, no `ml` signal.
- **No message storage.** Message text and results are processed in memory. Only API key hashes and counters are stored.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/`. Interactive API docs: `http://127.0.0.1:8000/docs`. Health: `/api/health`. Meta: `/api/meta`.

## API examples

Public single check (no key, rate-limited):

```bash
curl -s -X POST http://127.0.0.1:8000/api/analyze \
  -H "Content-Type: application/json" \
  -d '{"message":"Your refund is pending. Scan the QR code and enter your UPI PIN immediately."}'
```

Issue a demo key (shown once, stored hashed):

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/keys \
  -H "Content-Type: application/json" \
  -d '{"label":"support-desk-pilot"}'
```

Partner single check and batch (up to 25 items):

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/analyze \
  -H "Content-Type: application/json" -H "X-API-Key: sift_live_..." \
  -d '{"message":"Pay ₹799 registration fee for this internship today."}'

curl -s -X POST http://127.0.0.1:8000/api/v1/batch \
  -H "Content-Type: application/json" -H "X-API-Key: sift_live_..." \
  -d '{"items":[{"id":"ticket-1","message":"Your KYC will expire today. Share OTP."}]}'
```

Full reference: [`docs/API.md`](docs/API.md). The live demo on `/for-banks` creates a key and runs a batch check in the browser.

## Tests and CI

```bash
python -m pytest -q --cov=app --cov-report=term-missing
```

The suite covers rules, URL parsing, API contract, model + rule interaction, fallback, public evaluation sanity, API keys, batch validation, rate limits, product pages, frontend contracts, sign-up/sign-in/logout, password and session hashing, key creation/rotation/revocation, daily plan limits, contact/feedback storage, admin auth and launch pages. CI (`.github/workflows/ci.yml`) runs tests, coverage, uploads `coverage.xml` and checks that the service starts and answers `/api/health`.

## Deployment (Render)

`render.yaml` defines one free Python web service plus a free Postgres database (`sift-db`) and wires `DATABASE_URL` in. Full steps, manual fallback and first admin login are in [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

| Setting | Value |
| --- | --- |
| Runtime | Python (3.11+) |
| Build command | `pip install -r requirements.txt` |
| Start command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Health check path | `/api/health` (also `/healthz`, which checks the database) |
| Plan | free |
| Required env (Postgres) | `DATABASE_URL`, `SIFT_COOKIE_SECURE=1`, `ADMIN_TOKEN` |
| Optional env | `SIFT_ADMIN_PATH` (default `/sift-ops-console`), `SIFT_PUBLIC_RATE_LIMIT` (120), `SIFT_KEY_RATE_LIMIT` (60), `SIFT_KEY_ISSUE_RATE_LIMIT` (10), `SIFT_AUTH_RATE_LIMIT` (40), `SIFT_CONTACT_RATE_LIMIT` (20), `SIFT_ADMIN_RATE_LIMIT` (20), `SIFT_LOG_LEVEL` |

Notes for Render:
- The model artifact is committed, so no training step is needed at build time.
- Without `DATABASE_URL` the app falls back to SQLite at `SIFT_DB_PATH` (default `data/sift.sqlite3`). On Render free, local disk is ephemeral, so attach Postgres for accounts and usage to survive restarts.
- Free Postgres has account limits and may expire; check Render's current terms. Never commit keys or tokens.
- Payment checkout (Razorpay/Stripe) is the next step and is not connected. Plan labels charge no money.

## Screenshots

Captured from the running app: [`docs/screenshots/home-desktop.png`](docs/screenshots/home-desktop.png), [`home-mobile.png`](docs/screenshots/home-mobile.png), [`home-result-desktop.png`](docs/screenshots/home-result-desktop.png), [`for-banks.png`](docs/screenshots/for-banks.png), [`how-it-works.png`](docs/screenshots/how-it-works.png).

## Project docs

- [`PRODUCT.md`](PRODUCT.md) — vision, users, market hypothesis, go-to-market, roadmap, honest status
- [`docs/API.md`](docs/API.md) — API v1 reference and error format
- [`docs/MODEL_EVALUATION.md`](docs/MODEL_EVALUATION.md) — full evaluation and limits
- [`docs/SECURITY.md`](docs/SECURITY.md) — security notes, key rotation, incident steps and responsible disclosure
- [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) — exact Render steps (web service + Postgres, env vars, first admin login)
- [`LAUNCH_CHECKLIST.md`](LAUNCH_CHECKLIST.md) — pre-launch checks
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — local setup, rules for data and claims
- [`LICENSE`](LICENSE) — MIT License

## Limits

- SIFT has not verified the sender, domain ownership, website reputation, page contents, or whether a claimed event is real.
- URL checks are structural only; links are never opened.
- A low-indicator result does not mean a message is safe.
- The model was trained on public English SMS spam data; real Indian scam messages may differ.
- SIFT is an independent product by Alfin Tom George. It is not affiliated with any bank, payment app or government body.
