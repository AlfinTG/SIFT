# SIFT API contract

SIFT exposes an analysis API backed by a deterministic rule engine, a local text classifier, and structural URL parsing. It does not store submitted message content, open submitted URLs, follow redirects, query DNS, or call reputation services.

## Start locally

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

The API is available at `http://127.0.0.1:8000`. Check it with `GET /api/health`.

## Analyze content

`POST /api/analyze`

### Request body

| Field | Type | Required | Details |
| --- | --- | --- | --- |
| `message` | string | No | Up to 10,000 characters. A non-blank `message` or `url` is required. |
| `url` | string or null | No | Up to 2,048 characters. It is structurally parsed only when URL inspection is enabled. |
| `include_url_inspection` | boolean | No | Defaults to `true`. Set to `false` to skip extraction and inspection. |
| `incident_status` | string | No | Defaults to `received_only`. Allowed values: `received_only`, `clicked_link`, `shared_personal_data`, `shared_credentials`, `made_payment`. |

Example request:

```json
{
  "message": "Your refund is pending. Scan the QR code and enter your UPI PIN immediately.",
  "incident_status": "received_only"
}
```

### Response body

| Field | Type | Frontend use |
| --- | --- | --- |
| `assessment.level` | `low_indicators` \| `moderate` \| `high` \| `critical` | Overall risk level. It is not a fraud probability. |
| `assessment.summary` | string | Risk summary. |
| `assessment.uncertain` | boolean | Always render the result as uncertain; SIFT does not verify safety. |
| `assessment.contributing_sources` | array | Signal sources that contributed to the overall assessment. |
| `model.available` | boolean | Whether a local model prediction was produced for this request. |
| `model.status` | `available` \| `unavailable` \| `error` \| `not_run` | Local ML inference state. |
| `model.prediction` | `SCAM` \| `LEGITIMATE` \| null | Prediction only when `available` is true; never fabricated in fallback mode. |
| `model.score`, `model.score_name` | number/null, fixed descriptor/null | An uncalibrated model score, never a fraud probability. |
| `model.model_version` | string/null | Local artifact filename when inference succeeds. |
| `model.limitation`, `model.limitations` | string, array | Scope and failure/fallback explanations. |
| `signals` | array | Unified evidence trail. Filter by `source`: `rule`, `url`, or `ml`. |
| `signals[].evidence` | string | Exact evidence snippet for display. |
| `signals[].reason` | string | Plain-language explanation. |
| `signals[].recommended_action` | string | Safe recommended action for that finding. |
| `urls` | array | One local structural inspection per supplied/extracted HTTP(S) URL. A valid inspection has `host`, `scheme`, and `signals`; an invalid one has `valid: false` and `error`. |
| `limitations` | array of strings | Mandatory scope and safety caveats. |
| `next_steps` | array of strings | Incident-aware safe actions. |

Rule and URL engines remain independent. A SCAM ML prediction adds only a medium-severity supporting signal; it cannot create a critical assessment or override explicit deterministic rule evidence. A LEGITIMATE ML prediction does not suppress rule or URL evidence.

Actual response when the model artifact is active:

```json
{
  "assessment": {
    "level": "critical",
    "summary": "A critical warning sign was detected. Do not act on the request until you verify it independently.",
    "uncertain": true,
    "contributing_sources": ["ml", "rule"]
  },
  "model": {
    "available": true,
    "status": "available",
    "label": null,
    "prediction": "SCAM",
    "score": 0.601,
    "score_name": "model_score_not_calibrated_probability",
    "model_version": "message_classifier.joblib",
    "limitation": "The local text model ran on this message. Its score is an uncalibrated model score, not a probability or proof that a message is fraudulent. It is supporting evidence only and never overrides explicit rule findings.",
    "limitations": ["The local text model ran on this message. Its score is an uncalibrated model score, not a probability or proof that a message is fraudulent. It is supporting evidence only and never overrides explicit rule findings."]
  },
  "signals": [
    {
      "source": "rule",
      "signal_id": "credential_disclosure_request",
      "evidence": "enter your UPI PIN",
      "reason": "The message asks you to disclose a security credential. Legitimate support should not ask for these details in a message.",
      "severity": "critical",
      "recommended_action": "Do not share the credential. Contact the service through its official app or a contact method you find independently."
    },
    {
      "source": "rule",
      "signal_id": "upi_refund_manipulation",
      "evidence": "Scan the QR code",
      "reason": "The message pairs a refund or payment claim with an action that can authorize a payment or expose a PIN.",
      "severity": "critical",
      "recommended_action": "Do not scan the QR code, enter a UPI PIN, or approve a collect request. Check the transaction only in the official payment app."
    },
    {
      "source": "ml",
      "signal_id": "model_scam_signal",
      "evidence": "",
      "reason": "The local text model found a scam-like pattern. Treat this as a supporting signal alongside the evidence shown elsewhere.",
      "severity": "medium",
      "recommended_action": "Do not rely on the model score alone. Verify the claim through an independently found official channel."
    }
  ],
  "urls": [],
  "limitations": [
    "The local text model was trained on public SMS spam data (UCI SMS Spam Collection). It adds supporting evidence only, never overrides explicit rule findings, and its score is not a calibrated fraud probability.",
    "SIFT has not verified the sender's identity, domain ownership, website reputation, page contents, or whether a claimed event is real.",
    "URL inspection is local structural parsing only. SIFT does not open URLs, follow redirects, perform DNS lookups, or use live reputation checks.",
    "A low-indicator result does not mean a message or website is safe or verified."
  ],
  "next_steps": [
    "Do not reply, pay, scan a QR code, or open the link from the message.",
    "Verify the claim through an official app, website, or contact method you find independently."
  ]
}
```

If the artifact is missing or unreadable, the response reports `model.available: false`, `model.status: "unavailable"` (or `"error"`), `prediction: null`, and `score: null`, and uses no `ml` signals.

### Error responses

Validation errors return `422 Unprocessable Entity` with FastAPI's `detail` array. For example, a blank message with no URL returns:

```json
{
  "detail": [
    {
      "type": "value_error",
      "loc": ["body"],
      "msg": "Value error, Provide a message or URL to analyze.",
      "input": {"message": "   "},
      "ctx": {"error": {}}
    }
  ]
}
```

Messages over 10,000 characters, URLs over 2,048 characters, unsupported field types, and invalid `incident_status` values also return `422`.

## Frontend integration

1. Submit the current form values to `/api/analyze` as JSON.
2. Render `assessment.level`, `assessment.summary`, and the uncertainty notice first.
3. Show ML status from `model`. Show prediction/score only when `model.available` is true, and label the score as uncalibrated—not a probability or proof.
4. Render `signals` as the Evidence Trail. Show each evidence snippet, reason, severity, and recommended action.
5. Render `urls` separately, including per-URL parse errors. Do not attempt to open URLs to enrich the result.
6. Always render `next_steps` and `limitations`, including on `low_indicators` results.

For reusable demo content and expected outputs, see `tests/fixtures/demo_scenarios.json`. Those fixtures are regression/demo material only, not training data.

## Model artifact and evaluation

The adapter looks only for `ml/artifacts/message_classifier.joblib` and runs it locally through `ml.classifier.predict_message`; it never sends a scanned message to another service or stores it. The committed artifact is trained on the public UCI SMS Spam Collection. Its held-out test accuracy is 99.28% on the public SMS spam test set (spam precision 98.62%, spam recall 95.97%). Real Indian scam messages may differ. See [`docs/MODEL_EVALUATION.md`](MODEL_EVALUATION.md) for the full report.

Retrain and regenerate the report with:

```bash
python -m ml.download_sms_spam
python -m ml.train_public_sms
python -m pytest
```
