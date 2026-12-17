"""Orchestration and documented evidence-fusion rules for SIFT."""

from app.schemas.analysis import AnalyzeRequest, AnalyzeResponse, Assessment, EvidenceSignal, ModelStatus
from app.services.classifier import MLInferenceResult, run_ml_inference
from app.services.guidance import next_steps_for
from app.services.rules import analyze_message_rules
from app.services.url_inspector import extract_urls, inspect_url


LIMITATIONS = [
    "The local text model was trained on public SMS spam data (UCI SMS Spam Collection). It adds supporting evidence only, never overrides explicit rule findings, and its score is not a calibrated fraud probability.",
    "SIFT has not verified the sender's identity, domain ownership, website reputation, page contents, or whether a claimed event is real.",
    "URL inspection is local structural parsing only. SIFT does not open URLs, follow redirects, perform DNS lookups, or use live reputation checks.",
    "A low-indicator result does not mean a message or website is safe or verified.",
]


def _confidence_basis(severities: set[str], signals: list[EvidenceSignal]) -> tuple[str, str]:
    sources = sorted({signal.source for signal in signals})
    source_text = ", ".join(sources) if sources else "no engine"
    if "critical" in severities:
        return "high", f"High-concern evidence: {len(signals)} signal(s) from {source_text}, including an explicit critical rule. This is an evidence-strength label, not a probability."
    if "high" in severities:
        return "high", f"Strong evidence: {len(signals)} signal(s) from {source_text}, including at least one high-severity rule. This is an evidence-strength label, not a probability."
    if "medium" in severities:
        return "medium", f"Moderate evidence: {len(signals)} signal(s) from {source_text}. Verify independently before you act."
    if signals:
        return "low", f"Low-strength evidence: {len(signals)} minor signal(s) from {source_text}."
    return "low", "No strong warning signs were found by the available checks. This is not proof of safety."


def _assessment(signals: list[EvidenceSignal]) -> Assessment:
    """Fuse deterministic evidence without converting it into a fraud probability."""

    severities = {signal.severity for signal in signals}
    sources = sorted({signal.source for signal in signals})
    confidence, basis = _confidence_basis(severities, signals)
    if "critical" in severities:
        return Assessment(level="critical", summary="A critical warning sign was detected. Do not act on the request until you verify it independently.", uncertain=True, confidence=confidence, confidence_basis=basis, contributing_sources=sources)
    if "high" in severities:
        return Assessment(level="high", summary="Several warning signs or a high-concern indicator were detected.", uncertain=True, confidence=confidence, confidence_basis=basis, contributing_sources=sources)
    if "medium" in severities:
        return Assessment(level="moderate", summary="Some structural, contextual, or model indicators deserve careful review.", uncertain=True, confidence=confidence, confidence_basis=basis, contributing_sources=sources)
    return Assessment(level="low_indicators", summary="Few or no strong indicators were detected by the available local checks. This does not verify safety.", uncertain=True, confidence=confidence, confidence_basis=basis, contributing_sources=sources)


def _model_status(result: MLInferenceResult) -> ModelStatus:
    return ModelStatus(
        available=result.available,
        status=result.status,  # type: ignore[arg-type]
        prediction=result.prediction,  # type: ignore[arg-type]
        score=result.score,
        score_name=result.score_name,  # type: ignore[arg-type]
        model_version=result.model_version,
        limitation=result.limitation,
        limitations=[result.limitation] if result.limitation else [],
    )


def _ml_signal(result: MLInferenceResult) -> EvidenceSignal | None:
    """Represent a SCAM prediction as supporting evidence, never as text proof."""

    if not result.available or result.prediction != "SCAM" or result.score is None:
        return None
    return EvidenceSignal(
        source="ml",
        signal_id="model_scam_signal",
        evidence="",
        reason="The local text model found a scam-like pattern. Treat this as a supporting signal alongside the evidence shown elsewhere.",
        severity="medium",
        recommended_action="Do not rely on the model score alone. Verify the claim through an independently found official channel.",
    )


def analyze(request: AnalyzeRequest) -> AnalyzeResponse:
    """Run the available local engines without retaining the submitted content."""

    rule_signals = analyze_message_rules(request.message)
    inference = run_ml_inference(request.message)
    submitted_urls: list[str] = []
    if request.include_url_inspection:
        submitted_urls.extend(extract_urls(request.message))
        if request.url and request.url.strip():
            submitted_urls.append(request.url.strip())

    # Preserve first-seen order while avoiding duplicate inspections.
    unique_urls = list(dict.fromkeys(submitted_urls))
    inspections = [inspect_url(url) for url in unique_urls]
    url_signals = [signal for inspection in inspections for signal in inspection.signals]
    model_signal = _ml_signal(inference)
    signals = [*rule_signals, *url_signals, *([model_signal] if model_signal else [])]

    return AnalyzeResponse(
        assessment=_assessment(signals),
        model=_model_status(inference),
        signals=signals,
        urls=inspections,
        limitations=LIMITATIONS,
        next_steps=next_steps_for(request.incident_status),
    )
