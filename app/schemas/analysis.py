"""Typed API contracts for SIFT analysis, batch checks, and API keys."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator


MAX_MESSAGE_LENGTH = 10_000
MAX_URL_LENGTH = 2_048
MAX_BATCH_ITEMS = 25

IncidentStatus = Literal[
    "received_only",
    "clicked_link",
    "shared_personal_data",
    "shared_credentials",
    "made_payment",
]
Severity = Literal["informational", "low", "medium", "high", "critical"]
SignalSource = Literal["ml", "rule", "url"]
Confidence = Literal["high", "medium", "low"]


class AnalyzeRequest(BaseModel):
    """User-provided content for local analysis.

    The message limit accommodates long pasted conversations while preventing an
    unbounded request from consuming the local service. A request must contain a
    message, a directly entered URL, or both.
    """

    message: str = Field(default="", max_length=MAX_MESSAGE_LENGTH)
    url: str | None = Field(default=None, max_length=MAX_URL_LENGTH)
    include_url_inspection: bool = True
    incident_status: IncidentStatus = "received_only"

    @model_validator(mode="after")
    def has_analyzable_content(self) -> "AnalyzeRequest":
        if not self.message.strip() and not (self.url and self.url.strip()):
            raise ValueError("Provide a message or URL to analyze.")
        return self


class EvidenceSignal(BaseModel):
    source: SignalSource
    signal_id: str
    evidence: str
    reason: str
    severity: Severity
    recommended_action: str


class UrlInspection(BaseModel):
    submitted_url: str
    host: str | None = None
    scheme: str | None = None
    valid: bool
    signals: list[EvidenceSignal] = Field(default_factory=list)
    error: str | None = None


class Assessment(BaseModel):
    level: Literal["low_indicators", "moderate", "high", "critical"]
    summary: str
    uncertain: bool
    confidence: Confidence = "low"
    confidence_basis: str = ""
    contributing_sources: list[SignalSource] = Field(default_factory=list)


class ModelStatus(BaseModel):
    available: bool = False
    status: Literal["unavailable", "available", "error", "not_run"] = "unavailable"
    label: None = None
    prediction: Literal["SCAM", "LEGITIMATE"] | None = None
    score: float | None = Field(default=None, ge=0, le=1)
    score_name: Literal["model_score_not_calibrated_probability"] | None = None
    model_version: str | None = None
    limitation: str
    limitations: list[str] = Field(default_factory=list)


class AnalyzeResponse(BaseModel):
    assessment: Assessment
    model: ModelStatus
    signals: list[EvidenceSignal]
    urls: list[UrlInspection]
    limitations: list[str]
    next_steps: list[str]


class BatchItem(AnalyzeRequest):
    """One message or URL inside a partner batch request."""

    id: str = Field(default="", max_length=64)


class BatchRequest(BaseModel):
    items: list[BatchItem] = Field(min_length=1, max_length=MAX_BATCH_ITEMS)

    @model_validator(mode="after")
    def ensure_unique_ids(self) -> "BatchRequest":
        ids = [item.id for item in self.items if item.id.strip()]
        if len(ids) != len(set(ids)):
            raise ValueError("Batch item ids must be unique when provided.")
        return self


class BatchResult(AnalyzeResponse):
    id: str = ""


class BatchResponse(BaseModel):
    api_version: str = "v1"
    count: int
    results: list[BatchResult]


class KeyIssueRequest(BaseModel):
    label: str = Field(default="demo", max_length=60)


class KeyIssueResponse(BaseModel):
    api_key: str
    key_prefix: str
    label: str
    created_at: str
    plan: str = "demo"
    plan_label: str = "Free demo"
    daily_limit_checks: int = 100
    limit_per_minute: int
    note: str = "Copy this key now. SIFT stores only a hash of it and cannot show it again."
