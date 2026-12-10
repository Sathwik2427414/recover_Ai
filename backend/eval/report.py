"""
Eval report generator — SPEC.md section 18.
Writes JSON + Markdown report from metric results.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


PASS_SYMBOL = "✅"
FAIL_SYMBOL = "❌"


def generate_report(metrics: dict[str, Any], output_dir: str | Path = ".") -> dict[str, Path]:
    """
    Write eval report as both JSON and Markdown.
    Returns dict with paths: {"json": Path, "md": Path}.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    json_path = output_dir / "eval_report.json"
    md_path = output_dir / "eval_report.md"

    # JSON
    json_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    # Markdown
    passes = metrics.get("passes", {})
    lines = [
        "# ResolveAI Eval Report",
        "",
        f"**Total scenarios:** {metrics.get('total_scenarios', 0)}  ",
        f"**Total escalations:** {metrics.get('total_escalations', 0)}",
        "",
        "## Metric Results",
        "",
        "| Metric | Value | Target | Pass? |",
        "|--------|-------|--------|-------|",
        _row("False-action rate", metrics.get("false_action_rate", "N/A"), "0", passes.get("false_action")),
        _row("Issue-match precision", f"{metrics.get('issue_match_precision', 0):.3f}", "≥ 0.95", passes.get("issue_match_precision")),
        _row("Issue-match recall", f"{metrics.get('issue_match_recall', 0):.3f}", "≥ 0.90", passes.get("issue_match_recall")),
        _row("Escalation precision", f"{metrics.get('escalation_precision', 0):.3f}", "≥ 0.90", passes.get("escalation_precision")),
        _row("Escalation recall", f"{metrics.get('escalation_recall', 0):.3f}", "≥ 0.90", passes.get("escalation_recall")),
        _row("Handoff completeness", f"{metrics.get('handoff_completeness', 0):.3f}", "1.00", passes.get("handoff_completeness")),
        "",
        "## Overall",
        "",
    ]

    all_pass = all(passes.values()) if passes else False
    lines.append(f"**{PASS_SYMBOL} All checks passed**" if all_pass else f"**{FAIL_SYMBOL} Some checks failed**")
    lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")

    return {"json": json_path, "md": md_path}


def _row(name: str, value: Any, target: str, passed: bool | None) -> str:
    symbol = PASS_SYMBOL if passed else FAIL_SYMBOL
    return f"| {name} | {value} | {target} | {symbol} |"
