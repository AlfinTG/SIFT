"""SIFT web service: public checks, partner API, accounts, admin and static pages."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.schemas.account import (
    AccountKeyCreateRequest,
    AccountKeyItem,
    AccountKeyListResponse,
    AccountResponse,
    AdminTokenRequest,
    ContactRequest,
    FeedbackRequest,
    IssuedAccountKeyResponse,
    LoginRequest,
    PlanUpdateRequest,
    SignupRequest,
)
from app.schemas.analysis import (
    AnalyzeRequest,
    AnalyzeResponse,
    BatchRequest,
    BatchResponse,
    BatchResult,
    KeyIssueRequest,
    KeyIssueResponse,
    MAX_BATCH_ITEMS,
    MAX_MESSAGE_LENGTH,
    MAX_URL_LENGTH,
)
from app.services import accounts, keystore
from app.services import sift_db as db
from app.services.analyzer import analyze
from app.services.classifier import MODEL_ARTIFACT_PATH
from app.services.plans import PLANS
from app.services.ratelimit import RateLimiter
from app.services.rules import RULE_ENGINE_VERSION, RULE_IDS


PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
EVALUATION_JSON_PATH = PROJECT_ROOT / "docs" / "model_evaluation.json"
PRODUCT_VERSION = "1.0.0"
API_VERSION = "v1"
TEAM_EMAIL = "alfintomgeorge10747@gmail.com"
MAX_ACTIVE_KEYS = 10
SESSION_COOKIE = "sift_session"
ADMIN_COOKIE = "sift_admin"


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, str(default))))
    except ValueError:
        return default


PUBLIC_RATE_LIMIT = _env_int("SIFT_PUBLIC_RATE_LIMIT", 120)
KEY_RATE_LIMIT = _env_int("SIFT_KEY_RATE_LIMIT", 60)
KEY_ISSUE_RATE_LIMIT = _env_int("SIFT_KEY_ISSUE_RATE_LIMIT", 10)
AUTH_RATE_LIMIT = _env_int("SIFT_AUTH_RATE_LIMIT", 40)
CONTACT_RATE_LIMIT = _env_int("SIFT_CONTACT_RATE_LIMIT", 20)
ADMIN_RATE_LIMIT = _env_int("SIFT_ADMIN_RATE_LIMIT", 20)

public_limiter = RateLimiter(PUBLIC_RATE_LIMIT, 60)
key_limiter = RateLimiter(KEY_RATE_LIMIT, 60)
issue_limiter = RateLimiter(KEY_ISSUE_RATE_LIMIT, 3600)
auth_limiter = RateLimiter(AUTH_RATE_LIMIT, 60)
contact_limiter = RateLimiter(CONTACT_RATE_LIMIT, 3600)
feedback_limiter = RateLimiter(60, 60)
admin_limiter = RateLimiter(ADMIN_RATE_LIMIT, 60)

logger = logging.getLogger("sift")


def _configure_logging() -> None:
    level_name = os.environ.get("SIFT_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    if not logging.getLogger().handlers:
        logging.basicConfig(level=level, format="%(message)s")
    logger.setLevel(level)


@asynccontextmanager
async def lifespan(_: FastAPI):
    _configure_logging()
    db.init_db()
    logger.info(
        json.dumps(
            {
                "event": "startup",
                "service": "sift",
                "product_version": PRODUCT_VERSION,
                "api_version": API_VERSION,
                "database": db.backend_name(),
                "model_available": MODEL_ARTIFACT_PATH.is_file(),
                "admin_configured": bool(_admin_token()),
                "cookie_secure_mode": os.environ.get("SIFT_COOKIE_SECURE", "auto"),
            }
        )
    )
    try:
        yield
    finally:
        logger.info(json.dumps({"event": "shutdown", "service": "sift"}))


app = FastAPI(
    title="SIFT API",
    description="Evidence-first scam message and link checks for India. Model scores are supporting evidence only.",
    version=PRODUCT_VERSION,
    lifespan=lifespan,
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


def _check_ip_rate(request: Request, limiter: RateLimiter, bucket: str, message: str) -> None:
    decision = limiter.check(f"{bucket}:{_client_ip(request)}")
    if not decision.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=message,
            headers={"Retry-After": str(decision.reset_seconds)},
        )


def _extract_api_key(x_api_key: str | None, authorization: str | None) -> str:
    if x_api_key and x_api_key.strip():
        return x_api_key.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return ""


def _set_daily_headers(response: Response, reserve: dict[str, Any]) -> None:
    response.headers["X-SIFT-Plan"] = str(reserve.get("plan", "demo"))
    response.headers["X-SIFT-Daily-Limit"] = str(reserve.get("limit", 0))
    response.headers["X-SIFT-Daily-Used"] = str(reserve.get("used", 0))
    response.headers["X-SIFT-Daily-Remaining"] = str(reserve.get("remaining", 0))


def _daily_limit_error(reserve: dict[str, Any], batch_count: int = 0) -> HTTPException:
    label = reserve["plan_label"]
    limit = reserve["limit"]
    remaining = reserve["remaining"]
    if batch_count > 1:
        detail = (
            f"This batch needs {batch_count} checks, but only {remaining} remain today on the {label} plan "
            f"({limit} checks per day). The limit resets at midnight UTC."
        )
    else:
        detail = (
            f"Daily limit reached for the {label} plan ({limit} checks per day). "
            "The limit resets at midnight UTC. You can change plans on your account page."
        )
    headers = {
        "Retry-After": str(reserve["reset_seconds"]),
        "X-SIFT-Plan": str(reserve.get("plan", "demo")),
        "X-SIFT-Daily-Limit": str(reserve.get("limit", 0)),
        "X-SIFT-Daily-Used": str(reserve.get("used", 0)),
        "X-SIFT-Daily-Remaining": str(reserve.get("remaining", 0)),
        "X-SIFT-API-Version": API_VERSION,
    }
    return HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=detail, headers=headers)


def require_api_key(
    request: Request,
    response: Response,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    candidate = _extract_api_key(x_api_key, authorization)
    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key required. Send it in the X-API-Key header. Request a demo key at POST /api/v1/keys.",
        )
    key_info = keystore.verify_key(candidate)
    if key_info is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key.")
    if key_info.get("revoked"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This API key has been revoked. Create or rotate a key from your account page.",
        )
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
    return key_info


# ---- Cookies, sessions, same-origin and admin auth ----


def _request_is_https(request: Request) -> bool:
    setting = os.environ.get("SIFT_COOKIE_SECURE", "auto").strip().lower()
    if setting in {"1", "true", "yes", "on"}:
        return True
    if setting in {"0", "false", "no", "off"}:
        return False
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return proto == "https" or request.url.scheme == "https"


def _set_session_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=accounts.SESSION_DAYS * 24 * 60 * 60,
        httponly=True,
        samesite="lax",
        secure=_request_is_https(request),
        path="/",
    )


def _clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE,
        path="/",
        httponly=True,
        samesite="lax",
        secure=_request_is_https(request),
    )


def _ensure_same_origin(request: Request) -> None:
    # A custom header needs a CORS preflight from other origins, and this app has no
    # CORS middleware. SameSite=Lax cookies plus this header stop cross-site form posts.
    if request.headers.get("x-sift-request") == "web":
        return
    origin = request.headers.get("origin") or request.headers.get("referer")
    if not origin:
        return
    parsed = urlparse(origin)
    forwarded_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
    host = forwarded_host or request.headers.get("host") or request.url.netloc
    if parsed.netloc.lower() != host.lower():
        raise HTTPException(status_code=403, detail="This request came from another site, so SIFT blocked it.")


def current_account(request: Request) -> dict[str, Any]:
    token = request.cookies.get(SESSION_COOKIE) or ""
    account = accounts.get_session_account(token)
    if account is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in to continue.")
    return account


def _admin_token() -> str:
    return os.environ.get("ADMIN_TOKEN", "").strip()


def _admin_path() -> str:
    raw = os.environ.get("SIFT_ADMIN_PATH", "/sift-ops-console").strip() or "/sift-ops-console"
    if not raw.startswith("/"):
        raw = "/" + raw
    return raw.rstrip("/") or "/sift-ops-console"


def _admin_cookie_value() -> str:
    token = _admin_token()
    if not token:
        return ""
    return hashlib.sha256(("sift-admin:" + token).encode("utf-8")).hexdigest()


def _admin_authorized(request: Request) -> bool:
    token = _admin_token()
    if not token:
        return False
    supplied = request.headers.get("x-admin-token") or ""
    authorization = request.headers.get("authorization") or ""
    if not supplied and authorization.lower().startswith("bearer "):
        supplied = authorization[7:].strip()
    if supplied and hmac.compare_digest(supplied, token):
        return True
    cookie = request.cookies.get(ADMIN_COOKIE) or ""
    return bool(cookie) and hmac.compare_digest(cookie, _admin_cookie_value())


def _require_admin(request: Request) -> None:
    if not _admin_token():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    if not _admin_authorized(request):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Admin sign-in required.")


def _set_admin_cookie(response: Response, request: Request) -> None:
    response.set_cookie(
        key=ADMIN_COOKIE,
        value=_admin_cookie_value(),
        max_age=12 * 60 * 60,
        httponly=True,
        samesite="lax",
        secure=_request_is_https(request),
        path="/",
    )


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


# ---- Health and meta ----


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "sift"}


@app.get("/healthz")
def healthz() -> JSONResponse:
    ok = db.ping()
    return JSONResponse(
        {"status": "ok" if ok else "degraded", "service": "sift", "database": "ok" if ok else "unavailable"},
        status_code=200 if ok else 503,
    )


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
            "daily_checks_by_plan": {code: int(plan["daily_limit"]) for code, plan in PLANS.items()},
            "active_keys_per_account": MAX_ACTIVE_KEYS,
        },
        "plans": {
            code: {
                "label": plan["label"],
                "daily_limit": plan["daily_limit"],
                "per_minute": plan["per_minute"],
            }
            for code, plan in PLANS.items()
        },
        "rates": {
            "public_per_minute": PUBLIC_RATE_LIMIT,
            "api_key_per_minute": KEY_RATE_LIMIT,
            "key_issue_per_hour": KEY_ISSUE_RATE_LIMIT,
        },
        "privacy": "SIFT does not store submitted messages or links. Local browser history stays on the user's device.",
    }


# ---- Public and partner analysis ----


@app.post("/api/analyze", response_model=AnalyzeResponse)
def analyze_content(request: AnalyzeRequest, response: Response, http_request: Request) -> AnalyzeResponse:
    """Public, rate-limited single check. Nothing is stored."""

    _apply_rate(response, http_request, public_limiter, "public")
    return analyze(request)


@app.post("/api/v1/analyze", response_model=AnalyzeResponse)
def analyze_v1(
    request: AnalyzeRequest,
    response: Response,
    key_info: Annotated[dict[str, Any], Depends(require_api_key)],
) -> AnalyzeResponse:
    """Partner single check. Requires an API key and counts against the daily plan limit."""

    reserve = keystore.reserve_daily_checks(key_info, 1)
    _set_daily_headers(response, reserve)
    if not reserve["allowed"]:
        raise _daily_limit_error(reserve)
    return analyze(request)


@app.post("/api/v1/batch", response_model=BatchResponse)
def analyze_batch(
    request: BatchRequest,
    response: Response,
    key_info: Annotated[dict[str, Any], Depends(require_api_key)],
) -> BatchResponse:
    """Partner batch check for support desks. Requires an API key and counts each item."""

    reserve = keystore.reserve_daily_checks(key_info, len(request.items))
    _set_daily_headers(response, reserve)
    if not reserve["allowed"]:
        raise _daily_limit_error(reserve, batch_count=len(request.items))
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
    """Issue a standalone demo partner API key. The key is shown once and stored hashed."""

    _apply_rate(response, http_request, issue_limiter, "issue")
    issued = keystore.issue_key(request.label)
    return KeyIssueResponse(**issued)


# ---- Accounts and sessions ----


@app.post("/api/auth/signup", response_model=AccountResponse, status_code=status.HTTP_201_CREATED)
def auth_signup(request: SignupRequest, response: Response, http_request: Request) -> AccountResponse:
    _ensure_same_origin(http_request)
    _check_ip_rate(http_request, auth_limiter, "signup", "Too many sign-up attempts. Wait a minute and try again.")
    try:
        account = accounts.create_account(request.email, request.password, request.company_name)
    except accounts.AccountExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    token = accounts.create_session(account["id"])
    _set_session_cookie(response, http_request, token)
    return AccountResponse(**account)


@app.post("/api/auth/login", response_model=AccountResponse)
def auth_login(request: LoginRequest, response: Response, http_request: Request) -> AccountResponse:
    _ensure_same_origin(http_request)
    _check_ip_rate(http_request, auth_limiter, "login", "Too many sign-in attempts. Wait a minute and try again.")
    account = accounts.authenticate(request.email, request.password)
    if account is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Email or password is incorrect.")
    token = accounts.create_session(account["id"])
    _set_session_cookie(response, http_request, token)
    return AccountResponse(**account)


@app.post("/api/auth/logout")
def auth_logout(response: Response, http_request: Request) -> dict[str, object]:
    _ensure_same_origin(http_request)
    token = http_request.cookies.get(SESSION_COOKIE) or ""
    if token:
        accounts.delete_session(token)
    _clear_session_cookie(response, http_request)
    return {"ok": True}


@app.get("/api/auth/me", response_model=AccountResponse)
def auth_me(account: Annotated[dict[str, Any], Depends(current_account)]) -> AccountResponse:
    return AccountResponse(**account)


def _key_item_from_issued(issued: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": issued["id"],
        "key_prefix": issued["key_prefix"],
        "label": issued["label"],
        "plan": issued["plan"],
        "plan_label": issued["plan_label"],
        "created_at": issued["created_at"],
        "last_used_at": issued.get("last_used_at"),
        "request_count": issued.get("request_count", 0),
        "today_checks": issued.get("today_checks", 0),
        "daily_limit": issued["daily_limit_checks"],
        "revoked_at": issued.get("revoked_at"),
    }


@app.get("/api/account/keys", response_model=AccountKeyListResponse)
def account_list_keys(account: Annotated[dict[str, Any], Depends(current_account)]) -> AccountKeyListResponse:
    keys = keystore.list_keys_for_account(account["id"])
    usage = keystore.account_usage_today(account["id"])
    active = sum(1 for key in keys if not key["revoked_at"])
    return AccountKeyListResponse(keys=keys, usage_today=usage, daily_limit=account["daily_limit"], active_keys=active)


@app.post("/api/account/keys", response_model=IssuedAccountKeyResponse, status_code=status.HTTP_201_CREATED)
def account_create_key(
    request: AccountKeyCreateRequest,
    http_request: Request,
    account: Annotated[dict[str, Any], Depends(current_account)],
) -> IssuedAccountKeyResponse:
    _ensure_same_origin(http_request)
    existing = keystore.list_keys_for_account(account["id"])
    active = sum(1 for key in existing if not key["revoked_at"])
    if active >= MAX_ACTIVE_KEYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"You can keep up to {MAX_ACTIVE_KEYS} active keys. Revoke one before you make another.",
        )
    issued = keystore.issue_key(request.label, account_id=account["id"], plan=account["plan"])
    return IssuedAccountKeyResponse(api_key=issued["api_key"], key=AccountKeyItem(**_key_item_from_issued(issued)), note=issued["note"])


@app.post("/api/account/keys/{key_id}/rotate", response_model=IssuedAccountKeyResponse)
def account_rotate_key(
    key_id: int,
    http_request: Request,
    account: Annotated[dict[str, Any], Depends(current_account)],
) -> IssuedAccountKeyResponse:
    _ensure_same_origin(http_request)
    try:
        issued = keystore.rotate_key_for_account(account["id"], key_id)
    except keystore.KeyErrorForAccount as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return IssuedAccountKeyResponse(
        api_key=issued["api_key"],
        key=AccountKeyItem(**_key_item_from_issued(issued)),
        rotated_from=key_id,
        note=issued["note"],
    )


@app.post("/api/account/keys/{key_id}/revoke")
def account_revoke_key(
    key_id: int,
    http_request: Request,
    account: Annotated[dict[str, Any], Depends(current_account)],
) -> dict[str, Any]:
    _ensure_same_origin(http_request)
    try:
        return keystore.revoke_key_for_account(account["id"], key_id)
    except keystore.KeyErrorForAccount as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.patch("/api/account/plan", response_model=AccountResponse)
def account_update_plan(
    request: PlanUpdateRequest,
    http_request: Request,
    account: Annotated[dict[str, Any], Depends(current_account)],
) -> AccountResponse:
    _ensure_same_origin(http_request)
    updated = accounts.update_plan(account["id"], request.plan)
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found.")
    return AccountResponse(**updated)


# ---- Feedback and contact ----


@app.post("/api/feedback")
def submit_feedback(request: FeedbackRequest, http_request: Request) -> dict[str, object]:
    _check_ip_rate(http_request, feedback_limiter, "feedback", "Too many feedback taps. Wait a minute and try again.")
    accounts.save_feedback(request.helpful, request.level, request.mode)
    return {"ok": True, "note": "Feedback saved without your message text."}


@app.post("/api/contact")
def submit_contact(request: ContactRequest, http_request: Request) -> dict[str, object]:
    _ensure_same_origin(http_request)
    _check_ip_rate(http_request, contact_limiter, "contact", "Too many contact messages. Wait a bit and try again.")
    accounts.save_contact_message(request.name, request.email, request.message)
    return {
        "ok": True,
        "message": "Thanks. Your message is saved. We will reply by email.",
        "team_email": TEAM_EMAIL,
    }


# ---- Admin ----


@app.post("/api/admin/login")
def admin_login(request: AdminTokenRequest, response: Response, http_request: Request) -> dict[str, object]:
    _check_ip_rate(http_request, admin_limiter, "admin-login", "Too many admin sign-in attempts. Wait a minute and try again.")
    token = _admin_token()
    if not token:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    if not hmac.compare_digest(request.token.strip(), token):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="That admin token is not right.")
    _set_admin_cookie(response, http_request)
    return {"ok": True}


@app.post("/api/admin/logout")
def admin_logout(response: Response, http_request: Request) -> dict[str, object]:
    response.delete_cookie(key=ADMIN_COOKIE, path="/", httponly=True, samesite="lax", secure=_request_is_https(http_request))
    return {"ok": True}


@app.get("/api/admin/overview")
def admin_overview(request: Request) -> dict[str, Any]:
    _require_admin(request)
    return accounts.admin_overview()


# ---- Pages and static files ----


@app.get("/how-it-works", include_in_schema=False)
def page_how_it_works() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "how-it-works.html")


@app.get("/for-banks", include_in_schema=False)
def page_for_banks() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "for-banks.html")


@app.get("/pricing", include_in_schema=False)
def page_pricing() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "pricing.html")


@app.get("/privacy", include_in_schema=False)
def page_privacy() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "privacy.html")


@app.get("/terms", include_in_schema=False)
def page_terms() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "terms.html")


@app.get("/security", include_in_schema=False)
def page_security() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "security.html")


@app.get("/faq", include_in_schema=False)
def page_faq() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "faq.html")


@app.get("/contact", include_in_schema=False)
def page_contact() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "contact.html")


@app.get("/account", include_in_schema=False)
def page_account() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "account.html")


def _admin_page() -> FileResponse:
    if not _admin_token():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    return FileResponse(PROJECT_ROOT / "admin_ui" / "admin.html")


app.add_api_route(_admin_path(), _admin_page, methods=["GET"], include_in_schema=False)

app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
