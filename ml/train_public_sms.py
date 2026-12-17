"""Train and evaluate SIFT's classifier on the public UCI SMS Spam Collection.

The dataset is 5,574 labeled SMS messages (ham/spam). We map ham -> LEGITIMATE
and spam -> SCAM. Splits are stratified and reproducible. The model artifact
uses the same contract as ``ml.classifier`` so the FastAPI app can load it.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import train_test_split

from ml.classifier import Dataset, Prediction, build_pipeline, evaluate_pipeline, save_artifact
from ml.download_sms_spam import DATASET_URL, DEFAULT_DATA_PATH, download_dataset


REPORT_MARKDOWN_PATH = Path("docs/MODEL_EVALUATION.md")
REPORT_JSON_PATH = Path("docs/model_evaluation.json")
ARTIFACT_PATH = Path("ml/artifacts/message_classifier.joblib")
LABEL_MAP = {"ham": "LEGITIMATE", "spam": "SCAM"}
TEST_SIZE = 0.2
RANDOM_STATE = 42


def load_sms_rows(path: Path = DEFAULT_DATA_PATH) -> list[dict[str, str]]:
    """Read ``label<TAB>text`` rows into the canonical SIFT row shape."""

    rows: list[dict[str, str]] = []
    for index, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        if not line.strip():
            continue
        label, _, text = line.partition("\t")
        mapped = LABEL_MAP.get(label.strip().lower())
        if mapped is None or not text.strip():
            continue
        sample_id = f"sms-{index:04d}"
        rows.append({"sample_id": sample_id, "message_text": text.strip(), "label": mapped, "template_family": sample_id})
    if not rows:
        raise ValueError(f"no rows loaded from {path}")
    return rows


def stratified_split(rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    train_rows, test_rows = train_test_split(
        rows, test_size=TEST_SIZE, random_state=RANDOM_STATE, stratify=[row["label"] for row in rows]
    )
    return list(train_rows), list(test_rows)


def _class_metrics(report: dict[str, object], label: str) -> dict[str, float]:
    classification = report["classification_report"]  # type: ignore[index]
    entry = classification[label]  # type: ignore[index]
    return {
        "precision": round(float(entry["precision"]), 4),
        "recall": round(float(entry["recall"]), 4),
        "f1": round(float(entry["f1-score"]), 4),
        "support": int(entry["support"]),
    }


def evaluate_and_save(
    *,
    dataset_path: Path = DEFAULT_DATA_PATH,
    artifact_path: Path = ARTIFACT_PATH,
    markdown_path: Path = REPORT_MARKDOWN_PATH,
    json_path: Path = REPORT_JSON_PATH,
) -> dict[str, object]:
    rows = load_sms_rows(dataset_path)
    train_rows, test_rows = stratified_split(rows)
    train_dataset = Dataset(train_rows)
    test_dataset = Dataset(test_rows)

    pipeline = build_pipeline()
    pipeline.fit(train_dataset.messages, train_dataset.labels)

    test_report = evaluate_pipeline(pipeline, test_dataset)
    test_predictions = pipeline.predict(test_dataset.messages)
    accuracy = float(accuracy_score(test_dataset.labels, test_predictions))
    matrix = confusion_matrix(test_dataset.labels, test_predictions, labels=["LEGITIMATE", "SCAM"])

    result: dict[str, object] = {
        "dataset": {
            "name": "UCI SMS Spam Collection v.1",
            "source_url": DATASET_URL,
            "repository_page": "https://archive.ics.uci.edu/dataset/228/sms+spam+collection",
            "citation": "Almeida, T.A., Gomez Hidalgo, J.M., Yamakami, A. (2011). Contributions to the Study of SMS Spam Filtering: New Collection and Results. ACM DOCENG'11.",
            "total_rows": len(rows),
            "class_distribution": {"LEGITIMATE": sum(row["label"] == "LEGITIMATE" for row in rows), "SCAM": sum(row["label"] == "SCAM" for row in rows)},
        },
        "split": {
            "method": "stratified random 80/20 train/test split (sklearn train_test_split, shuffled)",
            "random_state": RANDOM_STATE,
            "train_rows": len(train_rows),
            "test_rows": len(test_rows),
            "train_class_distribution": {"LEGITIMATE": sum(row["label"] == "LEGITIMATE" for row in train_rows), "SCAM": sum(row["label"] == "SCAM" for row in train_rows)},
            "test_class_distribution": {"LEGITIMATE": sum(row["label"] == "LEGITIMATE" for row in test_rows), "SCAM": sum(row["label"] == "SCAM" for row in test_rows)},
        },
        "model": {
            "description": "TF-IDF (word 1-2 grams + character 3-5 grams) with Logistic Regression (class_weight=balanced)",
            "artifact": str(artifact_path),
        },
        "test_metrics": {
            "accuracy": round(accuracy, 4),
            "SCAM": _class_metrics(test_report, "SCAM"),
            "LEGITIMATE": _class_metrics(test_report, "LEGITIMATE"),
            "confusion_matrix": {
                "labels": ["LEGITIMATE", "SCAM"],
                "rows_actual_columns_predicted": matrix.tolist(),
                "true_negative": int(matrix[0][0]),
                "false_positive": int(matrix[0][1]),
                "false_negative": int(matrix[1][0]),
                "true_positive": int(matrix[1][1]),
            },
            "false_positive_count": test_report["false_positive_count"],
            "false_negative_count": test_report["false_negative_count"],
        },
        "limitations": [
            "The model was trained and tested on public English SMS spam data (UCI SMS Spam Collection, collected mainly in the UK/Singapore and published in 2011).",
            "Real Indian scam messages (UPI refunds, fake internships, KYC and OTP phishing, Hinglish or regional-language text) may differ and may look different, so accuracy on them is not measured here.",
            "This is a random row split on one public dataset, not an independent live-traffic benchmark. Messages from the same bulk campaigns may appear in both splits.",
            "Model scores are not calibrated probabilities. A model prediction is supporting evidence only and never overrides explicit rule findings.",
            "The classifier covers SMS-style English text only. It does not verify senders, links, or whether a claimed event is real.",
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }

    save_artifact(
        artifact_path,
        pipeline,
        training_sample_ids=[row["sample_id"] for row in train_rows],
    )
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(render_markdown(result), encoding="utf-8")

    # Smoke check: the saved artifact must load through the same contract as the app.
    from ml.classifier import predict_message

    smoke: Prediction = predict_message(artifact_path, "Congratulations! You won a free prize. Pay a small fee today.")
    result["artifact_smoke_prediction"] = {"label": smoke.label, "score": round(smoke.score, 4)}
    return result


def render_markdown(result: dict[str, object]) -> str:
    dataset = result["dataset"]  # type: ignore[assignment]
    split = result["split"]  # type: ignore[assignment]
    metrics = result["test_metrics"]  # type: ignore[assignment]
    scam = metrics["SCAM"]
    legit = metrics["LEGITIMATE"]
    matrix = metrics["confusion_matrix"]
    rows = matrix["rows_actual_columns_predicted"]
    return f"""# SIFT model evaluation

## Dataset

- **Dataset:** {dataset['name']}
- **Source URL:** {dataset['source_url']}
- **Dataset page:** {dataset['repository_page']}
- **Citation:** {dataset['citation']}
- **Total labeled rows:** {dataset['total_rows']} (LEGITIMATE/ham: {dataset['class_distribution']['LEGITIMATE']}, SCAM/spam: {dataset['class_distribution']['SCAM']})

## Model

- TF-IDF features: word 1-2 grams plus character 3-5 grams (`char_wb`).
- Classifier: scikit-learn Logistic Regression with `class_weight="balanced"`.
- Artifact: `{result['model']['artifact']}` (joblib, loaded by the FastAPI app on each analysis request).

## Split method

- {split['method']}
- Random state: `{split['random_state']}`
- Train rows: {split['train_rows']} (LEGITIMATE: {split['train_class_distribution']['LEGITIMATE']}, SCAM: {split['train_class_distribution']['SCAM']})
- Held-out test rows: {split['test_rows']} (LEGITIMATE: {split['test_class_distribution']['LEGITIMATE']}, SCAM: {split['test_class_distribution']['SCAM']})

## Measured results on the held-out test set

| Class | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| SCAM (spam) | {scam['precision']:.4f} | {scam['recall']:.4f} | {scam['f1']:.4f} | {scam['support']} |
| LEGITIMATE (ham) | {legit['precision']:.4f} | {legit['recall']:.4f} | {legit['f1']:.4f} | {legit['support']} |

- **Overall accuracy: {metrics['accuracy']:.4f} ({metrics['accuracy'] * 100:.2f}%)**

### Confusion matrix (held-out test set)

| Actual \\ Predicted | LEGITIMATE | SCAM |
| --- | --- | --- |
| LEGITIMATE | {rows[0][0]} (true negative) | {rows[0][1]} (false positive) |
| SCAM | {rows[1][0]} (false negative) | {rows[1][1]} (true positive) |

- False positives (ham flagged as spam): {metrics['false_positive_count']}
- False negatives (spam missed): {metrics['false_negative_count']}

## What this number means

The accuracy above is measured only on the held-out split of the **public SMS spam test set** (UCI SMS Spam Collection). It shows that the text model separates English SMS spam from ordinary SMS on this dataset. It is not a claim about every scam message.

## Limits

""" + "\n".join(f"- {item}" for item in result["limitations"]) + f"""

## Reproduce

```bash
python -m ml.download_sms_spam
python -m ml.train_public_sms
```

The committed dataset copy is at `ml/data/sms_spam/SMSSpamCollection`. The machine-readable report is `docs/model_evaluation.json`.
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Train SIFT on the public UCI SMS Spam Collection.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATA_PATH)
    parser.add_argument("--artifact", type=Path, default=ARTIFACT_PATH)
    parser.add_argument("--markdown-report", type=Path, default=REPORT_MARKDOWN_PATH)
    parser.add_argument("--json-report", type=Path, default=REPORT_JSON_PATH)
    arguments = parser.parse_args()

    if not arguments.dataset.is_file():
        download_dataset(arguments.dataset)
    result = evaluate_and_save(
        dataset_path=arguments.dataset,
        artifact_path=arguments.artifact,
        markdown_path=arguments.markdown_report,
        json_path=arguments.json_report,
    )
    metrics = result["test_metrics"]
    print(f"Saved artifact: {arguments.artifact}")
    print(f"Saved report: {arguments.markdown_report}")
    print(f"Test accuracy: {metrics['accuracy']:.4f}")
    print(f"SCAM precision/recall/F1: {metrics['SCAM']['precision']:.4f} / {metrics['SCAM']['recall']:.4f} / {metrics['SCAM']['f1']:.4f}")
    print(f"LEGITIMATE precision/recall/F1: {metrics['LEGITIMATE']['precision']:.4f} / {metrics['LEGITIMATE']['recall']:.4f} / {metrics['LEGITIMATE']['f1']:.4f}")


if __name__ == "__main__":
    main()
