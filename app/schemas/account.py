"""Typed request and response contracts for accounts, admin and contact."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

PlanCode = Literal["demo", "starter", "growth"]


class SignupRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    company_name: str = Field(min_length=1, max_length=120)

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1] or " " in cleaned:
            raise ValueError("Enter a valid email address.")
        return cleaned

    @field_validator("company_name")
    @classmethod
    def check_company(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Enter a company or team name.")
        return cleaned


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class AccountResponse(BaseModel):
    id: int
    email: str
    company_name: str
    plan: PlanCode
    plan_label: str
    daily_limit: int
    created_at: str


class PlanUpdateRequest(BaseModel):
    plan: PlanCode


class AccountKeyCreateRequest(BaseModel):
    label: str = Field(default="default", max_length=60)


class AccountKeyItem(BaseModel):
    id: int
    key_prefix: str
    label: str
    plan: str
    plan_label: str
    created_at: str
    last_used_at: str | None = None
    request_count: int = 0
    today_checks: int = 0
    daily_limit: int = 100
    revoked_at: str | None = None


class AccountKeyListResponse(BaseModel):
    keys: list[AccountKeyItem]
    usage_today: int
    daily_limit: int
    active_keys: int


class IssuedAccountKeyResponse(BaseModel):
    api_key: str
    key: AccountKeyItem
    rotated_from: int | None = None
    note: str


class FeedbackRequest(BaseModel):
    helpful: bool
    level: str = Field(default="", max_length=32)
    mode: str = Field(default="", max_length=16)


class ContactRequest(BaseModel):
    name: str = Field(default="", max_length=100)
    email: str = Field(min_length=5, max_length=254)
    message: str = Field(min_length=5, max_length=5000)

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1] or " " in cleaned:
            raise ValueError("Enter a valid email address.")
        return cleaned


class AdminTokenRequest(BaseModel):
    token: str = Field(min_length=1, max_length=500)
