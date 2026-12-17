"""Plan tiers and their real limits.

Plan labels are pilot labels only. No payment is charged and no checkout is wired.
Every key for an account shares the account's daily check limit.
"""

from __future__ import annotations

PLANS: dict[str, dict[str, object]] = {
    "demo": {"label": "Free demo", "daily_limit": 100, "per_minute": 60},
    "starter": {"label": "Starter", "daily_limit": 2_000, "per_minute": 60},
    "growth": {"label": "Growth", "daily_limit": 20_000, "per_minute": 60},
}
DEFAULT_PLAN = "demo"
DEFAULT_DAILY_LIMIT = int(PLANS[DEFAULT_PLAN]["daily_limit"])


def plan_label(plan: str) -> str:
    return str(PLANS.get(plan, PLANS[DEFAULT_PLAN])["label"])


def plan_daily_limit(plan: str) -> int:
    return int(PLANS.get(plan, PLANS[DEFAULT_PLAN])["daily_limit"])


def plan_per_minute(plan: str) -> int:
    return int(PLANS.get(plan, PLANS[DEFAULT_PLAN])["per_minute"])
