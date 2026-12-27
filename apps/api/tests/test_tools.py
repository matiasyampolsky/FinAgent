"""Unit + integration tests for all 8 finance tools and the shared registry."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.seed import PLANTED_ANOMALIES
from app.services import finance
from app.tools.registry import TOOLS, ToolExecutionError, execute_tool, openai_tool_schemas
from app.tools.schemas import (
    ComparePeriodsInput,
    DetectAnomaliesInput,
    GetSpendingByCategoryInput,
    GetSpendingTotalInput,
    GetTopMerchantsInput,
    ListTransactionsInput,
)

SETTINGS = Settings(reference_date=date(2026, 12, 31), currency="ILS")


def test_list_categories(session: Session) -> None:
    res = finance.list_categories(session)
    assert len(res.categories) == 11
    assert "Food" in res.categories
    assert "Subscriptions" in res.categories
    assert "Income" in res.categories
    assert res.categories == sorted(res.categories)


def test_spending_total_matches_raw_sql(session: Session) -> None:
    res = finance.get_spending_total(
        session,
        GetSpendingTotalInput(
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            category="food",
        ),
    )
    sql_total, sql_count = session.execute(
        text(
            "SELECT COALESCE(SUM(t.amount_cents), 0), COUNT(*) "
            "FROM transactions t JOIN categories c ON c.id = t.category_id "
            "WHERE t.type = 'expense' AND c.name = 'Food' "
            "AND t.date BETWEEN '2026-12-01' AND '2026-12-31'"
        )
    ).one()
    assert res.category == "Food"
    assert res.total_cents == int(sql_total)
    assert res.transaction_count == int(sql_count)
    assert res.total_cents > 0


def test_spending_total_merchant_exact_and_substring_and_missing(session: Session) -> None:
    exact = finance.get_spending_total(
        session,
        GetSpendingTotalInput(
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            merchant="cafe lila",
        ),
    )
    partial = finance.get_spending_total(
        session,
        GetSpendingTotalInput(
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            merchant="Lila",
        ),
    )
    missing = finance.get_spending_total(
        session,
        GetSpendingTotalInput(
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            merchant="Nonexistent Shop 999",
        ),
    )
    assert exact.total_cents == partial.total_cents > 0
    assert missing.total_cents == 0
    assert missing.transaction_count == 0


def test_spending_total_empty_range_and_leap_year(session: Session) -> None:
    empty = finance.get_spending_total(
        session,
        GetSpendingTotalInput(start_date=date(2020, 1, 1), end_date=date(2020, 1, 31)),
    )
    assert empty.total_cents == 0
    assert empty.transaction_count == 0

    leap_empty = finance.get_spending_total(
        session,
        GetSpendingTotalInput(start_date=date(2024, 2, 29), end_date=date(2024, 2, 29)),
    )
    assert leap_empty.total_cents == 0

    # Insert a leap-day transaction inside the rolled-back session transaction.
    session.execute(
        text(
            "INSERT INTO transactions "
            "(date, amount_cents, currency, merchant_id, category_id, type, description) "
            "SELECT '2024-02-29', 12345, 'ILS', m.id, m.category_id, 'expense', 'Leap day coffee' "
            "FROM merchants m WHERE m.name = 'Cafe Lila'"
        )
    )
    leap_hit = finance.get_spending_total(
        session,
        GetSpendingTotalInput(start_date=date(2024, 2, 29), end_date=date(2024, 2, 29)),
    )
    assert leap_hit.total_cents == 12345
    assert leap_hit.transaction_count == 1


def test_invalid_category_raises_clear_error(session: Session) -> None:
    with pytest.raises(finance.ToolInputError, match="Unknown category 'Crypto'"):
        finance.get_spending_total(
            session,
            GetSpendingTotalInput(
                start_date=date(2026, 12, 1),
                end_date=date(2026, 12, 31),
                category="Crypto",
            ),
        )


def test_spending_by_category_and_empty(session: Session) -> None:
    res = finance.get_spending_by_category(
        session,
        GetSpendingByCategoryInput(start_date=date(2026, 12, 1), end_date=date(2026, 12, 31)),
    )
    assert res.total_cents == sum(c.total_cents for c in res.categories)
    assert all(c.category != "Income" for c in res.categories)
    totals = [c.total_cents for c in res.categories]
    assert totals == sorted(totals, reverse=True)
    assert 99.9 <= sum(c.share_pct for c in res.categories) <= 100.1

    empty = finance.get_spending_by_category(
        session,
        GetSpendingByCategoryInput(start_date=date(2020, 1, 1), end_date=date(2020, 1, 31)),
    )
    assert empty.total_cents == 0
    assert empty.categories == []


def test_compare_periods_and_zero_baseline(session: Session) -> None:
    res = finance.compare_periods(
        session,
        ComparePeriodsInput(
            a_start=date(2026, 11, 1),
            a_end=date(2026, 11, 30),
            b_start=date(2026, 12, 1),
            b_end=date(2026, 12, 31),
        ),
    )
    assert res.diff_cents == res.period_b.total_cents - res.period_a.total_cents
    expected_pct = round(res.diff_cents / res.period_a.total_cents * 100, 2)
    assert res.diff_pct == expected_pct

    zero_a = finance.compare_periods(
        session,
        ComparePeriodsInput(
            a_start=date(2020, 1, 1),
            a_end=date(2020, 1, 31),
            b_start=date(2026, 12, 1),
            b_end=date(2026, 12, 31),
        ),
    )
    assert zero_a.period_a.total_cents == 0
    assert zero_a.diff_pct is None


def test_top_merchants(session: Session) -> None:
    res = finance.get_top_merchants(
        session,
        GetTopMerchantsInput(start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), limit=5),
    )
    assert len(res.merchants) == 5
    totals = [m.total_cents for m in res.merchants]
    assert totals == sorted(totals, reverse=True)
    # Rent is the largest single merchant expense in 2026.
    assert res.merchants[0].merchant == "Oren Properties"


def test_list_transactions_filters_and_truncation(session: Session) -> None:
    res = finance.list_transactions(
        session,
        ListTransactionsInput(
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            limit=5,
        ),
    )
    assert len(res.transactions) == 5
    assert res.truncated is True
    assert res.total_matching > 5
    dates = [t.date for t in res.transactions]
    assert dates == sorted(dates, reverse=True)

    high = finance.list_transactions(
        session,
        ListTransactionsInput(
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            min_amount_cents=500_000,
            limit=50,
        ),
    )
    assert all(t.amount_cents >= 500_000 for t in high.transactions)
    assert high.truncated is False
    # Includes salary (income) when no category filter is set.
    assert any(t.type == "income" for t in high.transactions)

    none_match = finance.list_transactions(
        session,
        ListTransactionsInput(
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            merchant="NoSuchMerchant",
        ),
    )
    assert none_match.total_matching == 0
    assert none_match.truncated is False
    assert none_match.transactions == []


def test_recurring_charges_seed_and_boundaries(session: Session) -> None:
    res = finance.get_recurring_charges(session, reference_date=date(2026, 12, 31))
    by_name = {s.merchant: s for s in res.subscriptions}
    assert len(by_name) == 6
    active = [s for s in res.subscriptions if s.is_active]
    ended = [s for s in res.subscriptions if not s.is_active]
    assert len(active) == 5
    assert [s.merchant for s in ended] == ["NewsDaily Plus"]
    assert res.active_monthly_total_cents == 19_900 + 4_990 + 2_190 + 3_990 + 990
    assert by_name["FitZone Gym"].consecutive_months == 24
    assert by_name["GameHub Pass"].consecutive_months == 7
    assert by_name["NewsDaily Plus"].consecutive_months == 9

    # Verify +/-5% tolerance and consecutive-month gap handling inside rolled-back tx.
    cat_id = int(
        session.execute(text("SELECT id FROM categories WHERE name = 'Subscriptions'")).scalar_one()
    )
    session.execute(
        text("INSERT INTO merchants (name, category_id) VALUES ('EdgeSub', :c), ('GapSub', :c)"),
        {"c": cat_id},
    )
    edge_id = int(
        session.execute(text("SELECT id FROM merchants WHERE name = 'EdgeSub'")).scalar_one()
    )
    gap_id = int(
        session.execute(text("SELECT id FROM merchants WHERE name = 'GapSub'")).scalar_one()
    )
    # EdgeSub: 10000, 10500 (+5.0% exact OK), 9500 (-5.0% exact OK) across year rollover.
    session.execute(
        text(
            "INSERT INTO transactions "
            "(date, amount_cents, currency, merchant_id, category_id, type, description) "
            "VALUES ('2026-10-05', 10000, 'ILS', :e, :c, 'expense', 'sub'), "
            "('2026-11-05', 10500, 'ILS', :e, :c, 'expense', 'sub'), "
            "('2026-12-05', 9500, 'ILS', :e, :c, 'expense', 'sub'), "
            "('2026-09-05', 10000, 'ILS', :g, :c, 'expense', 'sub'), "
            "('2026-10-05', 10000, 'ILS', :g, :c, 'expense', 'sub'), "
            "('2026-12-05', 10000, 'ILS', :g, :c, 'expense', 'sub')"
        ),
        {"e": edge_id, "g": gap_id, "c": cat_id},
    )
    res2 = finance.get_recurring_charges(session, reference_date=date(2026, 12, 31))
    names = {s.merchant for s in res2.subscriptions}
    assert "EdgeSub" in names
    assert "GapSub" not in names


def test_detect_anomalies_returns_exact_six(session: Session) -> None:
    all_res = finance.detect_anomalies(
        session,
        DetectAnomaliesInput(start_date=date(2025, 1, 1), end_date=date(2026, 12, 31)),
    )
    expected = sorted((d, m, a) for d, m, _, a, _ in PLANTED_ANOMALIES)
    actual = sorted((a.date, a.merchant, a.amount_cents) for a in all_res.anomalies)
    assert actual == expected
    assert all(a.ratio > 3.0 for a in all_res.anomalies)

    dec_res = finance.detect_anomalies(
        session,
        DetectAnomaliesInput(start_date=date(2026, 12, 1), end_date=date(2026, 12, 31)),
    )
    assert len(dec_res.anomalies) == 1
    assert dec_res.anomalies[0].merchant == "RideNow Taxi"
    assert dec_res.anomalies[0].amount_cents == 98_000


def test_schema_validation_bounds() -> None:
    with pytest.raises(ValidationError, match="start_date"):
        GetSpendingTotalInput(start_date=date(2026, 12, 31), end_date=date(2026, 12, 1))
    with pytest.raises(ValidationError, match="a_start"):
        ComparePeriodsInput(
            a_start=date(2026, 12, 10),
            a_end=date(2026, 12, 1),
            b_start=date(2026, 12, 1),
            b_end=date(2026, 12, 31),
        )
    with pytest.raises(ValidationError, match="b_start"):
        ComparePeriodsInput(
            a_start=date(2026, 11, 1),
            a_end=date(2026, 11, 30),
            b_start=date(2026, 12, 10),
            b_end=date(2026, 12, 1),
        )
    with pytest.raises(ValidationError):
        GetTopMerchantsInput(start_date=date(2026, 1, 1), end_date=date(2026, 1, 31), limit=21)
    with pytest.raises(ValidationError):
        GetTopMerchantsInput(start_date=date(2026, 1, 1), end_date=date(2026, 1, 31), limit=0)
    with pytest.raises(ValidationError):
        ListTransactionsInput(start_date=date(2026, 1, 1), end_date=date(2026, 1, 31), limit=51)


def test_registry_execute_and_schemas(session: Session) -> None:
    assert len(TOOLS) == 8
    schemas = openai_tool_schemas()
    assert len(schemas) == 8
    assert {s["function"]["name"] for s in schemas} == {t.name for t in TOOLS}

    out, duration_ms = execute_tool(
        session,
        "get_spending_total",
        {"start_date": "2026-12-01", "end_date": "2026-12-31", "category": "Food"},
        SETTINGS,
    )
    assert out["currency"] == "ILS"
    assert out["total_cents"] > 0
    assert duration_ms >= 0

    for name, args in [
        ("get_spending_by_category", {"start_date": "2026-12-01", "end_date": "2026-12-31"}),
        (
            "compare_periods",
            {
                "a_start": "2026-11-01",
                "a_end": "2026-11-30",
                "b_start": "2026-12-01",
                "b_end": "2026-12-31",
            },
        ),
        ("get_top_merchants", {"start_date": "2026-01-01", "end_date": "2026-12-31", "limit": 3}),
        ("list_transactions", {"start_date": "2026-12-01", "end_date": "2026-12-31", "limit": 2}),
        ("get_recurring_charges", {}),
        ("detect_anomalies", {"start_date": "2026-12-01", "end_date": "2026-12-31"}),
        ("list_categories", {}),
    ]:
        res, _ = execute_tool(session, name, args, SETTINGS)
        assert isinstance(res, dict)

    with pytest.raises(ToolExecutionError, match="Unknown tool"):
        execute_tool(session, "drop_tables", {}, SETTINGS)

    with pytest.raises(ToolExecutionError, match="Invalid arguments"):
        execute_tool(
            session,
            "get_top_merchants",
            {"start_date": "2026-01-01", "end_date": "2026-01-31", "limit": 99},
            SETTINGS,
        )

    with pytest.raises(ToolExecutionError, match="Unknown category"):
        execute_tool(
            session,
            "get_spending_total",
            {"start_date": "2026-01-01", "end_date": "2026-01-31", "category": "Space"},
            SETTINGS,
        )


def test_monthly_summary(session: Session) -> None:
    summary = finance.get_monthly_summary(session, 2026, 12)
    assert summary["month"] == "2026-12"
    assert summary["start_date"] == "2026-12-01"
    assert summary["end_date"] == "2026-12-31"
    assert summary["total_income_cents"] == 1_960_000
    assert isinstance(summary["total_spending_cents"], int)
    assert summary["total_spending_cents"] > 0
