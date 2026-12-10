from fastapi import HTTPException

ROLE_SCOPES = {
    "analyst": {"complaint:read", "customer:read", "policy:read",
                "draft:create", "review:analyst"},
    "supervisor": {"complaint:read", "customer:read", "policy:read",
                   "draft:create", "review:analyst", "review:supervisor",
                   "decision:record"},
    "agent": {"complaint:read", "customer:read", "policy:read",
              "draft:create"},
}

DECISIONS = {
    "analyst_review": {"escalate"},
    "supervisor_review": {"approve", "reject"},
}


def require_role(role: str, allowed: set[str]) -> None:
    if role not in allowed:
        raise HTTPException(status_code=403, detail="Role is not permitted for this action")


def has_scope(role: str, scope: str) -> bool:
    return scope in ROLE_SCOPES.get(role, set())


def validate_decision(decision: str, stage: str) -> str:
    normalized = decision.strip().lower()
    allowed = DECISIONS.get(stage, set())
    if normalized not in allowed:
        raise HTTPException(
            status_code=422,
            detail=f"Decision must be one of: {', '.join(sorted(allowed))}",
        )
    return normalized
