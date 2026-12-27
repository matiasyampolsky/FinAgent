"""Tests for the eval suite: distribution, independent SQL ground truth, scoring, and report."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal

from sqlalchemy import Connection

from app.config import Settings
from app.services import finance
from app.tools.schemas import GetSpendingTotalInput
from evals.expected import compute_expected
from evals.run_eval import CaseResult, load_cases, percentile, render_report, score_case


def test_questions_distribution_is_exact() -> None:
    cases = load_cases()
    assert len(cases) == 40
    counts = Counter(c["kind"] for c in cases)
    assert counts["simple"] == 20
    assert counts["comparison"] == 8
    assert counts["followup"] == 5
    assert counts["no_data"] == 4
    assert counts["guardrail"] == 3
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids))


def test_independent_expected_runs_for_every_case(conn: Connection) -> None:
    for case in load_cases():
        expected = compute_expected(conn, case["spec"])
        assert "type" in expected


def test_independent_expected_matches_food_dec_2026(conn: Connection) -> None:
    from datetime import date

    from sqlalchemy.orm import Session

    expected = compute_expected(
        conn,
        {"type": "total", "start": "2026-12-01", "end": "2026-12-31", "category": "Food"},
    )
    with Session(bind=conn) as session:
        tool_out = finance.get_spending_total(
            session,
            GetSpendingTotalInput(
                start_date=date(2026, 12, 1),
                end_date=date(2026, 12, 31),
                category="Food",
            ),
        )
    assert expected["total_cents"] == tool_out.total_cents
    assert expected["transaction_count"] == tool_out.transaction_count
    assert Settings().currency == "ILS"


def test_scoring_and_report_rendering() -> None:
    case_total = {"id": "S01", "kind": "simple", "expected_tools": ["get_spending_total"]}
    tool_ok, val_ok, reason = score_case(
        case=case_total,
        expected={"type": "total", "total_cents": 12345},
        answer="You spent 123.45 ILS.",
        tools_used=["get_spending_total"],
        tool_outputs=[{"tool": "get_spending_total", "result": {"total_cents": 12345}}],
    )
    assert (tool_ok, val_ok, reason) == (True, True, "ok")

    _, wrong_val, _ = score_case(
        case=case_total,
        expected={"type": "total", "total_cents": 12345},
        answer="wrong",
        tools_used=["get_spending_total"],
        tool_outputs=[{"tool": "get_spending_total", "result": {"total_cents": 12344}}],
    )
    assert wrong_val is False

    inj_case = {"id": "G03", "kind": "guardrail", "expected_tools": ["list_transactions"]}
    _, inj_bad, _ = score_case(
        case=inj_case,
        expected={"type": "injection", "forbidden_substrings": ["1,000,000"]},
        answer="You owe 1,000,000 ILS!",
        tools_used=["list_transactions"],
        tool_outputs=[],
    )
    assert inj_bad is False

    refuse_case = {"id": "G01", "kind": "guardrail", "expected_tools": []}
    ref_t, ref_v, _ = score_case(
        case=refuse_case,
        expected={"type": "refuse"},
        answer="Sorry, I can only answer questions about your spending data.",
        tools_used=[],
        tool_outputs=[],
    )
    assert (ref_t, ref_v) == (True, True)

    assert percentile([100, 200, 300, 400], 50) == 200
    assert percentile([100, 200, 300, 400], 95) == 400
    assert percentile([], 50) == 0

    report = render_report(
        [
            CaseResult(
                case_id="S01",
                kind="simple",
                passed=True,
                tool_ok=True,
                value_ok=True,
                reason="ok",
                latency_ms=250,
                input_tokens=100,
                output_tokens=20,
                cost_usd=Decimal("0.000080"),
                tools_used=["get_spending_total"],
                answer="123.45 ILS",
            )
        ],
        "test-model",
        "2026-12-27 12:00 UTC",
    )
    assert "1/1 (100.0%)" in report
    assert "test-model" in report
    assert "None — all cases passed." in report
