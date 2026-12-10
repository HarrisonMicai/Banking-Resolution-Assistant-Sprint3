import pytest
from fastapi import HTTPException

from app.security.permissions import require_role, validate_decision, has_scope


def test_analyst_cannot_act_as_supervisor():
    with pytest.raises(HTTPException) as exc:
        require_role("analyst", {"supervisor"})
    assert exc.value.status_code == 403


def test_supervisor_can_access_supervisor_review():
    require_role("supervisor", {"supervisor"})


def test_analyst_decision_set():
    assert validate_decision("escalate", "analyst_review") == "escalate"
    for decision in ("approve", "reject"):
        with pytest.raises(HTTPException):
            validate_decision(decision, "analyst_review")


def test_decision_tool_rejects_analyst():
    from app.mcp_servers.resolution_server import record_human_decision

    with pytest.raises(ValueError, match="only a supervisor"):
        record_human_decision(1, "draft", "approve", "", "analyst-1", "analyst")


def test_analyst_cannot_submit_supervisor_decision():
    with pytest.raises(HTTPException):
        validate_decision("escalate", "supervisor_review")


def test_agent_scopes_are_read_only_except_draft():
    assert has_scope("agent", "complaint:read")
    assert has_scope("agent", "draft:create")
    assert not has_scope("agent", "decision:record")
