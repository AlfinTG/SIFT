"""SIFT web service: public checks, partner API, and the static product site."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.schemas.analysis import (
    AnalyzeRequest,
    AnalyzeResponse,
    BatchItem,
    BatchRequest,
    BatchResponse,
    BatchResult,
    KeyIssueRequest,
    KeyIssueResponse,
    MAX_BATCH_ITEMS,
    MAX_MESSAGE_LENGTH,
    MAX_URL_LENGTH,
)
from app.services.analyzer import analyze
from app.services import keystore
from app.services.ratelimit import RateLimiter
from app.services.rules import RULE_ENGINE_VERSION, RULE_IDS
from app.services.classifier import MODEL_ARTIFACT_PATH


PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
EVALUATION_JSON_PATH = PROJECT_ROOT / "docs" / "model_evaluation.json"
PRODUCT_VERSION = "1.0.0"
API_VERSION = "v1"


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, str(default))))
    except ValueError:
        return default


PUBLIC_RATE_LIMIT = _env_int("SIFT_PUBLIC_RATE_LIMIT", 120)
KEY_RATE_LIMIT = _env_int("SIFT_KEY_RATE_LIMIT", 60)
KEY_ISSUE_RATE_LIMIT = _env_int("SIFT_KEY_ISSUE_RATE_LIMIT", 10)

public_limiter = RateLimiter(PUBLIC_RATE_LIMIT, 60)
key_limiter = RateLimiter(KEY_RATE_LIMIT, 60)
issue_limiter = RateLimiter(KEY_ISSUE_RATE_LIMIT, 3600)

app = FastAPI(
    title="SIFT API",
    description="Evidence-first scam message and link checks for India. Model scores are supporting evidence only.",
    version=PRODUCT_VERSION,
)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _apply_rate(
    response: Response,
    request: Request,
    limiter: RateLimiter,
    bucket: str,
) -> None:
    decision = limiter.check(f"{bucket}:{_client_ip(request)}")
    response.headers["X-RateLimit-Limit"] = str(decision.limit)
    response.headers["X-RateLimit-Remaining"] = str(decision.remaining)
    response.headers["X-RateLimit-Reset"] = str(decision.reset_seconds)
    response.headers["X-SIFT-API-Version"] = API_VERSION
    if not decision.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit reached. Wait a moment and try again.",
            headers={"Retry-After": str(decision.reset_seconds)},
        )


def _extract_api_key(x_api_key: str | None, authorization: str | None) -> str:
    if x_api_key and x_api_key.strip():
        return x_api_key.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return ""


def require_api_key(
    request: Request,
    response: Response,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, object]:
    candidate = _extract_api_key(x_api_key, authorization)
    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key required. Send it in the X-API-Key header. Request a demo key at POST /api/v1/keys.",
        )
    key_info = keystore.verify_key(candidate)
    if key_info is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key.")
    decision = key_limiter.check(f"key:{keystore.hash_key(candidate)}")
    response.headers["X-RateLimit-Limit"] = str(decision.limit)
    response.headers["X-RateLimit-Remaining"] = str(decision.remaining)
    response.headers["X-RateLimit-Reset"] = str(decision.reset_seconds)
    response.headers["X-SIFT-API-Version"] = API_VERSION
    if not decision.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="API key rate limit reached. Slow down and retry after the reset window.",
            headers={"Retry-After": str(decision.reset_seconds)},
        )
    return {"prefix": key_info["key_prefix"], "label": key_info["label"]}


def _evaluation_summary() -> dict[str, object]:
    fallback = {
        "dataset": "UCI SMS Spam Collection v.1",
        "test_rows": 1115,
        "accuracy": None,
        "scam_precision": None,
        "scam_recall": None,
        "scam_f1": None,
        "legitimate_precision": None,
        "legitimate_recall": None,
    }
    try:
        report = json.loads(EVALUATION_JSON_PATH.read_text(encoding="utf-8"))
        metrics = report["test_metrics"]
        return {
            "dataset": report["dataset"]["name"],
            "source_url": report["dataset"]["source_url"],
            "test_rows": report["split"]["test_rows"],
            "accuracy": metrics["accuracy"],
            "scam_precision": metrics["SCAM"]["precision"],
            "scam_recall": metrics["SCAM"]["recall"],
            "scam_f1": metrics["SCAM"]["f1"],
            "legitimate_precision": metrics["LEGITIMATE"]["precision"],
            "legitimate_recall": metrics["LEGITIMATE"]["recall"],
            "attack_precision": metrics["SCAM"]["precision"],
            "note": "Measured on the held-out public SMS spam test set. Real Indian scam messages may differ.",
        }
    except Exception:
        return fallback


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "sift"}


@app.get("/api/meta")
def meta() -> dict[str, object]:
    return {
        "service": "sift",
        "product_version": PRODUCT_VERSION,
        "api_version": API_VERSION,
        "model": {
            "name": "TF-IDF + Logistic Regression",
            "artifact": MODEL_ARTIFACT_PATH.name,
            "available": MODEL_ARTIFACT_PATH.is_file(),
            "evaluation": _evaluation_summary(),
        },
        "rules": {"version": RULE_ENGINE_VERSION, "count": len(RULE_IDS), "ids": RULE_IDS},
        "limits": {
            "max_message_length": MAX_MESSAGE_LENGTH,
            "max_url_length": MAX_URL_LENGTH,
            "max_batch_items": MAX_BATCH_ITEMS,
        },
        "rates": {
            "public_per_minute": PUBLIC_RATE_LIMIT,
            "api_key_per_minute": KEY_RATE_LIMIT,
            "key_issue_per_hour": KEY_ISSUE_RATE_LIMIT,
        },
        "privacy": "SIFT does not store submitted messages or links. Local browser history stays on the user's device.",
    }


@app.post("/api/analyze", response_model=AnalyzeResponse)
def analyze_content(request: AnalyzeRequest, response: Response, http_request: Request) -> AnalyzeResponse:
    """Public, rate-limited single check. Nothing is stored."""

    _apply_rate(response, http_request, public_limiter, "public")
    return analyze(request)


@app.post("/api/v1/analyze", response_model=AnalyzeResponse)
def analyze_v1(
    request: AnalyzeRequest,
    response: Response,
    _: Annotated[dict[str, object], Depends(require_api_key)],
) -> AnalyzeResponse:
    """Partner single check. Requires an API key."""

    return analyze(request)


@app.post("/api/v1/batch", response_model=BatchResponse)
def analyze_batch(
    request: BatchRequest,
    response: Response,
    _: Annotated[dict[str, object], Depends(require_api_key)],
) -> BatchResponse:
    """Partner batch check for support desks. Requires an API key."""

    results: list[BatchResult] = []
    for index, item in enumerate(request.items):
        base = AnalyzeRequest(
            message=item.message,
            url=item.url,
            include_url_inspection=item.include_url_inspection,
            incident_status=item.incident_status,
        )
        analysis = analyze(base)
        results.append(BatchResult(id=item.id or f"item-{index + 1}", **analysis.model_dump()))
    response.headers["X-SIFT-API-Version"] = API_VERSION
    return BatchResponse(count=len(results), results=results)


@app.post("/api/v1/keys", response_model=KeyIssueResponse, status_code=status.HTTP_201_CREATED)
def issue_api_key(request: KeyIssueRequest, response: Response, http_request: Request) -> KeyIssueResponse:
    """Issue a demo partner API key. The key is shown once and stored hashed."""

    _apply_rate(response, http_request, issue_limiter, "issue")
    issued = keystore.issue_key(request.label)
    return KeyIssueResponse(**issued)


@app.get("/how-it-works", include_in_schema=False)
def page_how_it_works() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "how-it-works.html")


@app.get("/for-banks", include_in_schema=False)
def page_for_banks() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "for-banks.html")


@app.get("/privacy", include_in_schema=False)
def page_privacy() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "privacy.html")


@app.get("/faq", include_in_schema=False)
def page_faq() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "faq.html")


@app.get("/contact", include_in_schema=False)
def page_contact() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "contact.html")


app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
