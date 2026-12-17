# SIFT model evaluation

## Dataset

- **Dataset:** UCI SMS Spam Collection v.1
- **Source URL:** https://archive.ics.uci.edu/static/public/228/sms+spam+collection.zip
- **Dataset page:** https://archive.ics.uci.edu/dataset/228/sms+spam+collection
- **Citation:** Almeida, T.A., Gomez Hidalgo, J.M., Yamakami, A. (2011). Contributions to the Study of SMS Spam Filtering: New Collection and Results. ACM DOCENG'11.
- **Total labeled rows:** 5574 (LEGITIMATE/ham: 4827, SCAM/spam: 747)

## Model

- TF-IDF features: word 1-2 grams plus character 3-5 grams (`char_wb`).
- Classifier: scikit-learn Logistic Regression with `class_weight="balanced"`.
- Artifact: `ml/artifacts/message_classifier.joblib` (joblib, loaded by the FastAPI app on each analysis request).

## Split method

- stratified random 80/20 train/test split (sklearn train_test_split, shuffled)
- Random state: `42`
- Train rows: 4459 (LEGITIMATE: 3861, SCAM: 598)
- Held-out test rows: 1115 (LEGITIMATE: 966, SCAM: 149)

## Measured results on the held-out test set

| Class | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| SCAM (spam) | 0.9862 | 0.9597 | 0.9728 | 149 |
| LEGITIMATE (ham) | 0.9938 | 0.9979 | 0.9959 | 966 |

- **Overall accuracy: 0.9928 (99.28%)**

### Confusion matrix (held-out test set)

| Actual \ Predicted | LEGITIMATE | SCAM |
| --- | --- | --- |
| LEGITIMATE | 964 (true negative) | 2 (false positive) |
| SCAM | 6 (false negative) | 143 (true positive) |

- False positives (ham flagged as spam): 2
- False negatives (spam missed): 6

## What this number means

The accuracy above is measured only on the held-out split of the **public SMS spam test set** (UCI SMS Spam Collection). It shows that the text model separates English SMS spam from ordinary SMS on this dataset. It is not a claim about every scam message.

## Limits

- The model was trained and tested on public English SMS spam data (UCI SMS Spam Collection, collected mainly in the UK/Singapore and published in 2011).
- Real Indian scam messages (UPI refunds, fake internships, KYC and OTP phishing, Hinglish or regional-language text) may differ and may look different, so accuracy on them is not measured here.
- This is a random row split on one public dataset, not an independent live-traffic benchmark. Messages from the same bulk campaigns may appear in both splits.
- Model scores are not calibrated probabilities. A model prediction is supporting evidence only and never overrides explicit rule findings.
- The classifier covers SMS-style English text only. It does not verify senders, links, or whether a claimed event is real.

## Reproduce

```bash
python -m ml.download_sms_spam
python -m ml.train_public_sms
```

The committed dataset copy is at `ml/data/sms_spam/SMSSpamCollection`. The machine-readable report is `docs/model_evaluation.json`.
