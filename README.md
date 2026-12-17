# SIFT — Explainable Scam & Message Safety Check

SIFT is a FastAPI web app that inspects suspicious messages and links and explains the warning signs in plain language. It combines an independent, deterministic rule engine with a trained text classifier. Every result shows an Evidence Trail, safe next steps, and clear limits on what SIFT cannot verify.

**Live demo:** _Add the Render URL here before submission._ <!-- LIVE_DEMO_URL -->

> Privacy note: on the hosted app, the message is sent to the SIFT server for analysis and is not stored. SIFT does not open or visit submitted links. It reads link structure only.

## What SIFT does

- **Rule engine (deterministic, authoritative):** detects explicit scam patterns such as upfront job fees, UPI refund/PIN manipulation, credential requests, account pressure, reward-fee bait, and urgency. Protective warnings such as "Never share your OTP" are not treated as requests.
- **Text classifier (supporting evidence):** TF-IDF (word 1-2 grams + character 3-5 grams) with Logistic Regression, trained on the public UCI SMS Spam Collection. A SCAM prediction adds one medium-severity supporting signal. It never overrides a critical or high rule verdict. A missing artifact falls back to rules-only with no fabricated score.
- **URL structure check:** local parsing only. It flags shorteners, IP-address hosts, punycode, embedded credentials, deep subdomains, and encoded components. It never opens links, follows redirects, or runs DNS lookups.

## 3 sample checks

| Sample message | Expected risk level | Main evidence |
| --- | --- | --- |
| "Congratulations, you are shortlisted for an internship. Pay ₹799 as a registration fee today to confirm your seat." | **high** | Upfront job fee (rule), urgency (rule) |
| "Your refund is pending. Scan the QR code and enter your UPI PIN immediately to receive the amount." | **critical** | Credential request + UPI refund manipulation (rules), supporting model signal |
| "Security reminder: Never share your OTP, password, or UPI PIN with anyone." | **low_indicators** | No warning signs; protective advice is not flagged as a credential request |

## Model evaluation (measured, held-out)

The classifier was trained and tested on the public **UCI SMS Spam Collection v.1** (5,574 labeled English SMS messages; 4,827 legitimate/ham, 747 spam). Split: stratified random 80/20 train/test, random state 42 (4,459 train, 1,115 test). The artifact is committed at `ml/artifacts/message_classifier.joblib`.

| Class (test set) | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| SCAM (spam) | 0.9862 | 0.9597 | 0.9728 | 149 |
| LEGITIMATE (ham) | 0.9938 | 0.9979 | 0.9959 | 966 |

**Overall accuracy: 99.28% (1,107 / 1,115).** Confusion matrix: 964 true negatives, 2 false positives, 6 false negatives, 143 true positives.

**Limits:** these numbers are measured on the held-out **public SMS spam test set** (English SMS spam data from the UK/Singapore, published in 2011). Real Indian scam messages — UPI refunds, fake internships, KYC/OTP phishing, Hinglish or regional-language text — may differ, and accuracy on them is not measured here. The model does not verify senders, links, or claims, and its score is not a calibrated probability. Full details: [`docs/MODEL_EVALUATION.md`](docs/MODEL_EVALUATION.md) and [`docs/model_evaluation.json`](docs/model_evaluation.json).

Dataset source: <https://archive.ics.uci.edu/dataset/228/sms+spam+collection> (Almeida, Gómez Hidalgo, Yamakami, ACM DOCENG 2011). The dataset copy is committed at `ml/data/sms_spam/SMSSpamCollection`. Reproduce with:

```bash
python -m ml.download_sms_spam
python -m ml.train_public_sms
```

## Architecture

```
frontend/index.html + app.js + styles.css   (static UI, no build step)
            │ POST /api/analyze
            ▼
app/main.py (FastAPI)
            ▼
app/services/analyzer.py  ──►  rules.py        (deterministic, authoritative)
            │             ──►  url_inspector.py (local parsing only)
            │             ──►  classifier.py ──► ml/classifier.py ──► ml/artifacts/message_classifier.joblib
            ▼
Evidence Trail + assessment + model status + limitations + incident-aware next steps
```

- Explicit rules are independent and authoritative. A critical rule verdict can never be lowered by the model.
- A SCAM model prediction adds a medium-severity `model_scam_signal`; a LEGITIMATE prediction adds no signal and never suppresses rule or URL findings.
- If the artifact is missing or inference fails, the response reports `model.status` = `unavailable` or `error` with `prediction: null` and `score: null`.

## API example

```bash
curl -s -X POST http://127.0.0.1:8000/api/analyze \
  -H "Content-Type: application/json" \
  -d '{"message": "Your refund is pending. Scan the QR code and enter your UPI PIN immediately."}'
```

Health check:

```bash
curl -s http://127.0.0.1:8000/api/health
# {"status":"ok","service":"sift"}
```

The response contains `assessment`, `model` (`available`, `status`, `prediction`, `score`, `score_name`, `limitation`), `signals` (Evidence Trail, each with `source`, `signal_id`, `evidence`, `reason`, `severity`, `recommended_action`), `urls`, `limitations`, and `next_steps`. See [`docs/API.md`](docs/API.md) for the full contract, input limits, and validation errors.

## For teams / API use

SIFT can be called from a chat app, support tool, or training workflow through one JSON endpoint:

- `POST /api/analyze` accepts `message` (up to 10,000 characters), optional `url` (up to 2,048 characters), `include_url_inspection`, and `incident_status` (`received_only`, `clicked_link`, `shared_personal_data`, `shared_credentials`, `made_payment`) to tailor next steps.
- The response is structured and typed, so your UI can render the Evidence Trail, show the model status, and list the limits.
- SIFT does not store submitted messages. For production use, put your own retention, auth, and rate-limit controls in front of it, and treat every risk level as an indicator, not proof.
- Do not use SIFT as the only check before a payment or credential sharing. Verify through official channels.

## Run locally

Use Python 3.11 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/`.

## Tests

```bash
python -m pytest
```

The suite covers rules, URL parsing, the API contract, ML integration and model/rule interaction, artifact fallback, the frontend contract, and evaluation-report sanity checks.

## Deployment (Render)

`render.yaml` is included. It installs `requirements.txt` and starts:

```bash
uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Health check path: `/api/health`. Push the repo, create a Render Blueprint or Web Service from `AlfinTG/SIFT`, and connect the `main` branch. The committed model artifact is included in the deployment, so the ML engine starts with no extra training step.

## Offline dataset and training notes

Earlier synthetic-dataset review tooling (`ml/prepare_dataset.py`, `ml/dataset_review.py`, `ml/consolidate_review.py`, `ml/train.py`, `ml/evaluate.py`) and its audit trail remain in the repo under `ml/` and `docs/ML_EXECUTION_REPORT.md`. The live model now uses the public UCI SMS Spam Collection through `ml/train_public_sms.py`.

## Limits

- SIFT has not verified the sender, domain ownership, website reputation, page contents, or whether a claimed event is real.
- URL checks are structural only; SIFT never opens links.
- A low-indicator result does not mean a message is safe.
- The model was trained on public English SMS spam data; real Indian scam messages may differ.
