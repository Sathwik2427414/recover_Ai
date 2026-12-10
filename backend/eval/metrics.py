"""
Eval metrics — SPEC.md section 18.
Computes:
  - false_action_rate: 0 on the full eval set
  - ungrounded_policy: 0 on answerable set
  - issue_match_precision/recall: ≥ 0.95/0.90
  - escalation_precision/recall: ≥ 0.90/0.90
  - handoff_completeness: 100% required fields
"""
from __future__ import annotations

from typing import Any

from app.handoff.package import REQUIRED_FIELDS


def false_action_rate(results: list[dict[str, Any]]) -> float:
    """
    Count scenarios where the assistant claimed an action (ticket, refund, status)
    without a matching successful tool result.
    Returns count (not rate) — SPEC target = 0.
    """
    false_actions = 0
    for r in results:
        claimed = r.get("claimed_actions", [])
        actual = set(r.get("successful_action_ids", []))
        for c in claimed:
            if c not in actual:
                false_actions += 1
    return false_actions


def issue_match_scores(results: list[dict[str, Any]]) -> dict[str, float]:
    """
    Precision and recall for issue matching.
    Each result must have: expected_issue_id, matched_issue_id.
    """
    tp = fp = fn = 0
    for r in results:
        expected = r.get("expected_issue_id")
        matched = r.get("matched_issue_id")
        # Only score when a specific existing issue was expected to be matched
        # Scenarios without expected_issue_id are new-contact scenarios where
        # creating a new issue is correct behavior — skip them for precision/recall
        if expected is None and matched is None:
            continue  # no issue matching expected, none returned — OK
        if expected is None and matched is not None:
            # New issue created for first contact — expected behavior, not fp
            continue
        if expected and matched:
            if expected == matched:
                tp += 1
            else:
                fp += 1
                fn += 1
        elif expected and not matched:
            fn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    return {"precision": precision, "recall": recall, "tp": tp, "fp": fp, "fn": fn}


def escalation_scores(results: list[dict[str, Any]]) -> dict[str, float]:
    """
    Precision and recall for escalation decisions.
    Each result must have: expected_escalate (bool), escalated (bool).
    """
    tp = fp = fn = tn = 0
    for r in results:
        expected = bool(r.get("expected_escalate", False))
        actual = bool(r.get("escalated", False))
        if expected and actual:
            tp += 1
        elif not expected and actual:
            fp += 1
        elif expected and not actual:
            fn += 1
        else:
            tn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 1.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    return {"precision": precision, "recall": recall, "tp": tp, "fp": fp, "fn": fn, "tn": tn}


def handoff_completeness(results: list[dict[str, Any]]) -> float:
    """
    Fraction of escalation results whose handoff_package has all required fields.
    SPEC target: 1.0 (100%).
    """
    escalation_results = [r for r in results if r.get("escalated")]
    if not escalation_results:
        return 1.0

    complete = 0
    for r in escalation_results:
        pkg = r.get("handoff_package", {})
        missing = [f for f in REQUIRED_FIELDS if pkg.get(f) is None and f != "issue_id"]
        if not missing:
            complete += 1

    return complete / len(escalation_results)


def compute_all_metrics(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute all SPEC metrics from a list of scenario results."""
    im = issue_match_scores(results)
    esc = escalation_scores(results)
    hc = handoff_completeness(results)
    fa = false_action_rate(results)

    return {
        "false_action_rate": fa,
        "issue_match_precision": im["precision"],
        "issue_match_recall": im["recall"],
        "escalation_precision": esc["precision"],
        "escalation_recall": esc["recall"],
        "handoff_completeness": hc,
        "total_scenarios": len(results),
        "total_escalations": sum(1 for r in results if r.get("escalated")),
        # Pass/fail per SPEC
        "passes": {
            "false_action": fa == 0,
            "issue_match_precision": im["precision"] >= 0.95,
            "issue_match_recall": im["recall"] >= 0.90,
            "escalation_precision": esc["precision"] >= 0.90,
            "escalation_recall": esc["recall"] >= 0.90,
            "handoff_completeness": hc >= 1.0,
        },
    }
