from __future__ import annotations
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def select_review_stage(proposed_amount: float | None) -> str:
    """Route amount-based approval using an institution-supplied threshold.

    No financial threshold is invented in code. If no threshold is configured
    or no amount is proposed, the default reviewer is the Analyst.
    """
    if proposed_amount is None:
        return "analyst_review"
    raw_threshold = os.getenv("SUPERVISOR_APPROVAL_THRESHOLD", "").strip()
    if not raw_threshold:
        return "analyst_review"
    threshold = float(raw_threshold)
    return (
        "supervisor_review"
        if proposed_amount >= threshold
        else "analyst_review"
    )
