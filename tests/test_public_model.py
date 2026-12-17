"""Tests for the committed public-SMS model, fallback, and evaluation report."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.services.classifier import MODEL_ARTIFACT_PATH, MLInferenceResult, run_ml_inference
from ml.classifier import load_artifact, predict_message
from ml.train_public_sms import load_sms_rows


ROOT = Path(__file__).resolve().parent.parent
REPORT_JSON = ROOT / "docs" / "model_evaluation.json"
REPORT_MD = ROOT / "docs" / "MODEL_EVALUATION.md"
DATASET = ROOT / "ml" / "data" / "sms_spam" / "SMSSpamCollection"
client = TestClient(app)


def test_committed_artifact_loads_and_predicts() -> None:
    artifact = load_artifact(MODEL_ARTIFACT_PATH)
    assert "pipeline" in artifact
    assert len(artifact["training_sample_ids"]) == 4459

    spam = predict_message(MODEL_ARTIFACT_PATH, "WINNER!! You have won a £1000 prize. Call now to claim.")
    legit = predict_message(MODEL_ARTIFACT_PATH, "See you at 7 for dinner?")
    assert spam.label == "SCAM"
    assert 0.0 <= spam.score <= 1.0
    assert legit.label == "LEGITIMATE"
    assert 0.0 <= legit.score <= 1.0


def test_model_loads_in_api_and_adds_supporting_evidence_only() -> None:
    response = client.post(
        "/api/analyze",
        json={"message": "Your refund is pending. Scan the QR code and enter your UPI PIN immediately to receive the amount."},
    )
    body = response.json()
    assert body["model"]["available"] is True
    assert body["model"]["status"] == "available"
    assert body["model"]["prediction"] == "SCAM"
    assert body["model"]["score_name"] == "model_score_not_calibrated_probability"
    assert body["assessment"]["level"] == "critical"
    ml_signals = [signal for signal in body["signals"] if signal["source"] == "ml"]
    assert len(ml_signals) == 1
    assert ml_signals[0]["severity"] == "medium"
    assert "rule" in body["assessment"]["contributing_sources"]


def test_legitimate_model_prediction_never_suppresses_rules() -> None:
    message = "Congratulations, you are shortlisted for an internship. Pay ₹799 as a registration fee today to confirm your seat."
    response = client.post("/api/analyze", json={"message": message})
    body = response.json()
    assert body["model"]["available"] is True
    assert body["model"]["prediction"] == "LEGITIMATE"
    assert body["assessment"]["level"] == "high"
    assert any(signal["signal_id"] == "upfront_job_fee" for signal in body["signals"])
    assert not any(signal["source"] == "ml" for signal in body["signals"])


def test_missing_artifact_falls_back_to_rules_without_fabricated_score(tmp_path: Path) -> None:
    missing = tmp_path / "missing.joblib"
    result = run_ml_inference("Pay a fee today", artifact_path=missing)
    assert result.available is False
    assert result.status == "unavailable"
    assert result.prediction is None
    assert result.score is None
    assert "rules-only fallback" in result.limitation


def test_api_fallback_has_no_model_prediction(monkeypatch) -> None:
    def unavailable(_: str) -> MLInferenceResult:
        return MLInferenceResult(False, "unavailable", limitation="The local classifier artifact is not available; the rules-only fallback is active.")

    monkeypatch.setattr("app.services.analyzer.run_ml_inference", unavailable)
    body = client.post("/api/analyze", json={"message": "Pay ₹799 registration fee for this internship today."}).json()
    assert body["model"]["available"] is False
    assert body["model"]["prediction"] is None
    assert body["model"]["score"] is None
    assert body["assessment"]["level"] == "high"
    assert not any(signal["source"] == "ml" for signal in body["signals"])


def test_committed_dataset_and_evaluation_report_are_sane() -> None:
    rows = load_sms_rows(DATASET)
    assert len(rows) == 5574
    assert sum(row["label"] == "SCAM" for row in rows) == 747
    assert sum(row["label"] == "LEGITIMATE" for row in rows) == 4827

    report = json.loads(REPORT_JSON.read_text(encoding="utf-8"))
    dataset = report["dataset"]
    split = report["split"]
    metrics = report["test_metrics"]
    matrix = metrics["confusion_matrix"]

    assert dataset["total_rows"] == 5574
    assert split["train_rows"] + split["test_rows"] == 5574
    assert split["test_rows"] == 1115
    assert "stratified" in split["method"]
    assert metrics["accuracy"] > 0.90
    assert 0.0 < metrics["SCAM"]["precision"] <= 1.0
    assert 0.0 < metrics["SCAM"]["recall"] <= 1.0
    assert 0.0 < metrics["LEGITIMATE"]["precision"] <= 1.0
    assert 0.0 < metrics["LEGITIMATE"]["recall"] <= 1.0

    rows_matrix = matrix["rows_actual_columns_predicted"]
    total = sum(sum(row) for row in rows_matrix)
    correct = rows_matrix[0][0] + rows_matrix[1][1]
    assert total == split["test_rows"]
    assert abs(metrics["accuracy"] - correct / total) < 0.0001
    assert sum(rows_matrix[0]) == split["test_class_distribution"]["LEGITIMATE"]
    assert sum(rows_matrix[1]) == split["test_class_distribution"]["SCAM"]

    markdown = REPORT_MD.read_text(encoding="utf-8")
    assert "public SMS spam test set" in markdown
    assert "may differ" in markdown
    assert f"{metrics['accuracy']:.4f}" in markdown
    assert len(report["limitations"]) >= 3
