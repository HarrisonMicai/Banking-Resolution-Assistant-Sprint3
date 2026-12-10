from app.security.approval_routing import select_review_stage


def test_defaults_to_analyst_without_amount_or_threshold(monkeypatch):
    monkeypatch.delenv("SUPERVISOR_APPROVAL_THRESHOLD", raising=False)
    assert select_review_stage(None) == "analyst_review"
    assert select_review_stage(5000) == "analyst_review"


def test_routes_amount_at_threshold_to_supervisor(monkeypatch):
    monkeypatch.setenv("SUPERVISOR_APPROVAL_THRESHOLD", "1000")
    assert select_review_stage(999.99) == "analyst_review"
    assert select_review_stage(1000) == "supervisor_review"
    assert select_review_stage(1500) == "supervisor_review"
