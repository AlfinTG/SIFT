# Security notes

SIFT is an early-stage scam-message and link checker. It is not a certified fraud detection system, and it does not verify senders, websites or claims. These notes describe how the service is built and what to check before you rely on it.

## Reporting a vulnerability

Email **alfintomgeorge10747@gmail.com** with a short description, steps to reproduce and impact. Please do not access other users' data, run disruptive traffic, or test against real victim messages. We aim to reply within 72 hours.

## Data handling

- Submitted messages, links and analysis results are processed in memory for the request and are not written to a database by the application.
- Local browser history and helpfulness feedback are stored only in the user's `localStorage` and can be cleared from the UI.
- Screenshot OCR runs in the browser with Tesseract.js. The image is not uploaded to SIFT.
- SIFT does not open submitted links, follow redirects, query DNS or call external reputation or AI services.
- The hosted platform (Render) may keep standard request logs such as IP address, path, status and time. The app does not build user profiles from them.

## API keys

- Demo keys are generated with `secrets.token_urlsafe` and prefixed `sift_live_`.
- Only a SHA-256 hash, a 16-character prefix, label, timestamps and usage counters are stored in SQLite (`data/sift.sqlite3` by default, or `SIFT_DB_PATH`).
- Keys are shown once. Do not commit keys or share them in public issues.
- API keys are sent in `X-API-Key` or `Authorization: Bearer`. Always use HTTPS in production (Render provides HTTPS).

## Abuse controls

- Public single checks: 120 requests per minute per IP by default (`SIFT_PUBLIC_RATE_LIMIT`).
- Partner API calls: 60 requests per minute per key by default (`SIFT_KEY_RATE_LIMIT`).
- Demo key creation: 10 requests per hour per IP by default (`SIFT_KEY_ISSUE_RATE_LIMIT`).
- Batch endpoint: maximum 25 items per call; each item has the same 10,000-character message and 2,048-character URL limits.
- Rate limiting is in-memory and fits one Render instance. Use Redis or another shared store before scaling to multiple instances.

## Input safety

- Request bodies are validated with Pydantic; message and URL lengths are bounded.
- The frontend creates DOM nodes with `textContent` and does not use `innerHTML` for API data.
- URL inspection uses Python's `urllib.parse` only and never performs network access.
- Errors from the model fall back to the rules-only engine and never fabricate a score.

## Known limits and risks

- Model accuracy is measured on the public UCI SMS Spam Collection held-out split (99.28%). Real Indian scam messages may differ.
- A low-indicator result is not proof of safety. Users must still verify through official channels.
- Demo API keys are self-serve and not tied to a verified business identity. Add billing, identity checks and an audit trail before a paid rollout.
- SQLite on Render's free plan uses ephemeral disk, so issued keys can disappear after a restart or redeploy. Use a persistent disk or managed database for a production pilot.
- The CI workflow checks tests, coverage and service startup; it does not perform a penetration test.

## Safe deployment checklist

- Confirm `render.yaml` start command uses `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
- Confirm health check path is `/api/health`.
- Do not add message logging in proxy or platform settings.
- Set a persistent `SIFT_DB_PATH` only if you need keys to survive restarts, and back up that file as secret material.
- Monitor the public key-issue endpoint and tighten rate limits if abused.
