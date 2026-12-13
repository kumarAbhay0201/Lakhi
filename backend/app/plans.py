"""Plan entitlements. Quotas live here (not in the database) until billing exists."""

from dataclasses import dataclass

AUTO_CAPTION = "auto_caption"

# Feature codes a job may be created for. v2 "engaging content" is not available yet.
AVAILABLE_FEATURES = frozenset({AUTO_CAPTION})

# Caption languages supported by the pricing page.
LANGUAGES = frozenset({"en", "de", "fr", "es", "it", "nl"})


@dataclass(frozen=True)
class PlanLimits:
    monthly_quota: dict[str, int]


_PRO = PlanLimits({AUTO_CAPTION: 45})

PLANS: dict[str, PlanLimits] = {
    "free": PlanLimits({AUTO_CAPTION: 5}),
    "pro": _PRO,
    # Editors Pro has no published quota yet and cannot be purchased; mirror Pro.
    "editors_pro": _PRO,
}


def monthly_quota(plan_code: str, feature_code: str) -> int:
    """Successful jobs allowed per UTC calendar month; 0 for unknown plan or feature."""
    plan = PLANS.get(plan_code)
    return plan.monthly_quota.get(feature_code, 0) if plan else 0
