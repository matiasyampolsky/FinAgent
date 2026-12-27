"""Pure SQLAlchemy Core query services backing the 8 agent/MCP tools and `/api/summary`.

All queries use bound parameters exclusively. No string-interpolated SQL.
All monetary values are integer agorot (`int`).
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date
from typing import Literal, cast

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.db.models import Category, Merchant, Transaction
from app.tools.schemas import (
    AnomalyItem,
    CategorySpend,
    ComparePeriodsInput,
    ComparePeriodsOutput,
    DetectAnomaliesInput,
    DetectAnomaliesOutput,
    GetRecurringChargesOutput,
    GetSpendingByCategoryInput,
    GetSpendingByCategoryOutput,
    GetSpendingTotalInput,
    GetSpendingTotalOutput,
    GetTopMerchantsInput,
    GetTopMerchantsOutput,
    ListCategoriesOutput,
    ListTransactionsInput,
    ListTransactionsOutput,
    MerchantSpend,
    PeriodTotal,
    RecurringCharge,
    TransactionItem,
)

ANOMALY_RULE = (
    "amount_cents > 3 * baseline_cents, where baseline_cents is the lower median "
    "(percentile_disc(0.5)) of all historical expenses for the merchant (>= 3 expenses) "
    "or else the category"
)


class ToolInputError(ValueError):
    """Raised when a tool argument references an invalid domain value (e.g. unknown category)."""


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _resolve_category(session: Session, name: str) -> tuple[int, str]:
    row = session.execute(
        select(Category.id, Category.name).where(func.lower(Category.name) == name.lower())
    ).one_or_none()
    if row is None:
        valid = list(session.execute(select(Category.name).order_by(Category.name)).scalars().all())
        raise ToolInputError(f"Unknown category '{name}'. Valid categories: {', '.join(valid)}.")
    return int(row[0]), str(row[1])


def _resolve_merchant_ids(session: Session, query: str) -> list[int]:
    exact = list(
        session.execute(
            select(Merchant.id).where(func.lower(Merchant.name) == query.lower())
        ).scalars()
    )
    if exact:
        return [int(mid) for mid in exact]
    pattern = f"%{_escape_like(query)}%"
    partial = session.execute(
        select(Merchant.id).where(Merchant.name.ilike(pattern, escape="\\"))
    ).scalars()
    return [int(mid) for mid in partial]


def _next_month_key(ym: tuple[int, int]) -> tuple[int, int]:
    year, month = ym
    return (year + 1, 1) if month == 12 else (year, month + 1)


def _within_five_percent(amount_cents: int, anchor_cents: int) -> bool:
    """Exact integer check for |amount - anchor| <= 5% of anchor."""
    return abs(amount_cents - anchor_cents) * 20 <= anchor_cents


def get_spending_total(
    session: Session, inp: GetSpendingTotalInput, *, currency: str = "ILS"
) -> GetSpendingTotalOutput:
    stmt = select(
        func.coalesce(func.sum(Transaction.amount_cents), 0),
        func.count(Transaction.id),
    ).where(
        Transaction.type == "expense",
        Transaction.date >= inp.start_date,
        Transaction.date <= inp.end_date,
    )
    resolved_category: str | None = None
    if inp.category is not None:
        cat_id, resolved_category = _resolve_category(session, inp.category)
        stmt = stmt.where(Transaction.category_id == cat_id)

    if inp.merchant is not None:
        merchant_ids = _resolve_merchant_ids(session, inp.merchant)
        if not merchant_ids:
            return GetSpendingTotalOutput(
                start_date=inp.start_date,
                end_date=inp.end_date,
                category=resolved_category,
                merchant=inp.merchant,
                currency=currency,
                total_cents=0,
                transaction_count=0,
            )
        stmt = stmt.where(Transaction.merchant_id.in_(merchant_ids))

    total, count = session.execute(stmt).one()
    return GetSpendingTotalOutput(
        start_date=inp.start_date,
        end_date=inp.end_date,
        category=resolved_category,
        merchant=inp.merchant,
        currency=currency,
        total_cents=int(total),
        transaction_count=int(count),
    )


def get_spending_by_category(
    session: Session, inp: GetSpendingByCategoryInput, *, currency: str = "ILS"
) -> GetSpendingByCategoryOutput:
    total_expr = func.sum(Transaction.amount_cents).label("total_cents")
    count_expr = func.count(Transaction.id).label("tx_count")
    stmt = (
        select(Category.name, total_expr, count_expr)
        .join(Category, Category.id == Transaction.category_id)
        .where(
            Transaction.type == "expense",
            Transaction.date >= inp.start_date,
            Transaction.date <= inp.end_date,
        )
        .group_by(Category.name)
        .order_by(total_expr.desc(), Category.name.asc())
    )
    rows = session.execute(stmt).all()
    grand_total = sum(int(r[1]) for r in rows)
    categories = [
        CategorySpend(
            category=str(r[0]),
            total_cents=int(r[1]),
            transaction_count=int(r[2]),
            share_pct=round(int(r[1]) / grand_total * 100, 2) if grand_total > 0 else 0.0,
        )
        for r in rows
    ]
    return GetSpendingByCategoryOutput(
        start_date=inp.start_date,
        end_date=inp.end_date,
        currency=currency,
        total_cents=grand_total,
        categories=categories,
    )


def compare_periods(
    session: Session, inp: ComparePeriodsInput, *, currency: str = "ILS"
) -> ComparePeriodsOutput:
    res_a = get_spending_total(
        session,
        GetSpendingTotalInput(
            start_date=inp.a_start,
            end_date=inp.a_end,
            category=inp.category,
        ),
        currency=currency,
    )
    res_b = get_spending_total(
        session,
        GetSpendingTotalInput(
            start_date=inp.b_start,
            end_date=inp.b_end,
            category=inp.category,
        ),
        currency=currency,
    )
    diff_cents = res_b.total_cents - res_a.total_cents
    diff_pct = round(diff_cents / res_a.total_cents * 100, 2) if res_a.total_cents > 0 else None
    return ComparePeriodsOutput(
        period_a=PeriodTotal(
            start_date=inp.a_start,
            end_date=inp.a_end,
            total_cents=res_a.total_cents,
            transaction_count=res_a.transaction_count,
        ),
        period_b=PeriodTotal(
            start_date=inp.b_start,
            end_date=inp.b_end,
            total_cents=res_b.total_cents,
            transaction_count=res_b.transaction_count,
        ),
        category=res_a.category,
        currency=currency,
        diff_cents=diff_cents,
        diff_pct=diff_pct,
    )


def get_top_merchants(
    session: Session, inp: GetTopMerchantsInput, *, currency: str = "ILS"
) -> GetTopMerchantsOutput:
    total_expr = func.sum(Transaction.amount_cents).label("total_cents")
    count_expr = func.count(Transaction.id).label("tx_count")
    stmt = (
        select(Merchant.name, Category.name, total_expr, count_expr)
        .join(Merchant, Merchant.id == Transaction.merchant_id)
        .join(Category, Category.id == Transaction.category_id)
        .where(
            Transaction.type == "expense",
            Transaction.date >= inp.start_date,
            Transaction.date <= inp.end_date,
        )
        .group_by(Merchant.name, Category.name)
        .order_by(total_expr.desc(), Merchant.name.asc())
        .limit(inp.limit)
    )
    rows = session.execute(stmt).all()
    return GetTopMerchantsOutput(
        start_date=inp.start_date,
        end_date=inp.end_date,
        currency=currency,
        merchants=[
            MerchantSpend(
                merchant=str(r[0]),
                category=str(r[1]),
                total_cents=int(r[2]),
                transaction_count=int(r[3]),
            )
            for r in rows
        ],
    )


def list_transactions(
    session: Session, inp: ListTransactionsInput, *, currency: str = "ILS"
) -> ListTransactionsOutput:
    filters = [
        Transaction.date >= inp.start_date,
        Transaction.date <= inp.end_date,
    ]
    if inp.category is not None:
        cat_id, _ = _resolve_category(session, inp.category)
        filters.append(Transaction.category_id == cat_id)
    if inp.merchant is not None:
        merchant_ids = _resolve_merchant_ids(session, inp.merchant)
        if not merchant_ids:
            return ListTransactionsOutput(
                start_date=inp.start_date,
                end_date=inp.end_date,
                currency=currency,
                total_matching=0,
                truncated=False,
                transactions=[],
            )
        filters.append(Transaction.merchant_id.in_(merchant_ids))
    if inp.min_amount_cents is not None:
        filters.append(Transaction.amount_cents >= inp.min_amount_cents)

    total_matching = int(
        session.execute(select(func.count(Transaction.id)).where(*filters)).scalar_one()
    )
    stmt = (
        select(
            Transaction.id,
            Transaction.date,
            Transaction.amount_cents,
            Transaction.type,
            Merchant.name,
            Category.name,
            Transaction.description,
        )
        .join(Merchant, Merchant.id == Transaction.merchant_id)
        .join(Category, Category.id == Transaction.category_id)
        .where(*filters)
        .order_by(Transaction.date.desc(), Transaction.id.desc())
        .limit(inp.limit)
    )
    rows = session.execute(stmt).all()
    items = [
        TransactionItem(
            id=int(r[0]),
            date=r[1],
            amount_cents=int(r[2]),
            type=cast(Literal["expense", "income"], r[3]),
            merchant=str(r[4]),
            category=str(r[5]),
            description=str(r[6]),
        )
        for r in rows
    ]
    return ListTransactionsOutput(
        start_date=inp.start_date,
        end_date=inp.end_date,
        currency=currency,
        total_matching=total_matching,
        truncated=total_matching > len(items),
        transactions=items,
    )


def get_recurring_charges(
    session: Session, *, reference_date: date, currency: str = "ILS"
) -> GetRecurringChargesOutput:
    stmt = (
        select(Merchant.name, Transaction.date, Transaction.amount_cents)
        .join(Merchant, Merchant.id == Transaction.merchant_id)
        .join(Category, Category.id == Transaction.category_id)
        .where(
            Transaction.type == "expense",
            Category.name == "Subscriptions",
            Transaction.date <= reference_date,
        )
        .order_by(Merchant.name.asc(), Transaction.date.asc(), Transaction.id.asc())
    )
    by_merchant: dict[str, dict[tuple[int, int], tuple[date, int]]] = defaultdict(dict)
    for merchant_name, tx_date, amount_cents in session.execute(stmt).all():
        ym = (tx_date.year, tx_date.month)
        # Keep the latest charge for a merchant within the same calendar month if duplicated.
        by_merchant[str(merchant_name)][ym] = (tx_date, int(amount_cents))

    ref_ym = (reference_date.year, reference_date.month)
    subscriptions: list[RecurringCharge] = []

    for merchant_name, months_map in by_merchant.items():
        ordered = sorted(months_map.items())
        best_run: list[tuple[tuple[int, int], date, int]] | None = None
        current_run: list[tuple[tuple[int, int], date, int]] = []

        for ym, (tx_date, amount_cents) in ordered:
            if (
                current_run
                and _next_month_key(current_run[-1][0]) == ym
                and _within_five_percent(amount_cents, current_run[0][2])
            ):
                current_run.append((ym, tx_date, amount_cents))
            else:
                if len(current_run) >= 3:
                    # Prefer the most recent qualifying run (iterating chronologically).
                    best_run = current_run
                current_run = [(ym, tx_date, amount_cents)]

        if len(current_run) >= 3:
            best_run = current_run

        if best_run is None:
            continue

        sorted_amounts = sorted(amt for _, _, amt in best_run)
        typical_amount = sorted_amounts[(len(sorted_amounts) - 1) // 2]
        last_ym, last_date, _ = best_run[-1]
        subscriptions.append(
            RecurringCharge(
                merchant=merchant_name,
                category="Subscriptions",
                typical_amount_cents=typical_amount,
                consecutive_months=len(best_run),
                first_charged=best_run[0][1],
                last_charged=last_date,
                is_active=(last_ym == ref_ym),
            )
        )

    subscriptions.sort(key=lambda s: (not s.is_active, -s.typical_amount_cents, s.merchant))
    active_total = sum(s.typical_amount_cents for s in subscriptions if s.is_active)
    return GetRecurringChargesOutput(
        reference_date=reference_date,
        currency=currency,
        active_monthly_total_cents=active_total,
        subscriptions=subscriptions,
    )


def detect_anomalies(
    session: Session, inp: DetectAnomaliesInput, *, currency: str = "ILS"
) -> DetectAnomaliesOutput:
    merchant_stats = (
        select(
            Transaction.merchant_id.label("merchant_id"),
            func.count(Transaction.id).label("tx_count"),
            func.percentile_disc(0.5).within_group(Transaction.amount_cents).label("med"),
        )
        .where(Transaction.type == "expense")
        .group_by(Transaction.merchant_id)
        .cte("merchant_stats")
    )
    category_stats = (
        select(
            Transaction.category_id.label("category_id"),
            func.percentile_disc(0.5).within_group(Transaction.amount_cents).label("med"),
        )
        .where(Transaction.type == "expense")
        .group_by(Transaction.category_id)
        .cte("category_stats")
    )
    baseline_expr = case(
        (merchant_stats.c.tx_count >= 3, merchant_stats.c.med),
        else_=category_stats.c.med,
    )
    source_expr = case(
        (merchant_stats.c.tx_count >= 3, "merchant"),
        else_="category",
    )
    stmt = (
        select(
            Transaction.id,
            Transaction.date,
            Merchant.name,
            Category.name,
            Transaction.amount_cents,
            baseline_expr.label("baseline_cents"),
            source_expr.label("baseline_source"),
            Transaction.description,
        )
        .join(Merchant, Merchant.id == Transaction.merchant_id)
        .join(Category, Category.id == Transaction.category_id)
        .join(merchant_stats, merchant_stats.c.merchant_id == Transaction.merchant_id)
        .join(category_stats, category_stats.c.category_id == Transaction.category_id)
        .where(
            Transaction.type == "expense",
            Transaction.date >= inp.start_date,
            Transaction.date <= inp.end_date,
            Transaction.amount_cents > 3 * baseline_expr,
        )
        .order_by(Transaction.date.desc(), Transaction.amount_cents.desc())
    )
    rows = session.execute(stmt).all()
    anomalies = [
        AnomalyItem(
            transaction_id=int(r[0]),
            date=r[1],
            merchant=str(r[2]),
            category=str(r[3]),
            amount_cents=int(r[4]),
            baseline_cents=int(r[5]),
            baseline_source=cast(Literal["merchant", "category"], r[6]),
            ratio=round(int(r[4]) / int(r[5]), 2),
            description=str(r[7]),
        )
        for r in rows
    ]
    return DetectAnomaliesOutput(
        start_date=inp.start_date,
        end_date=inp.end_date,
        currency=currency,
        rule=ANOMALY_RULE,
        anomalies=anomalies,
    )


def list_categories(session: Session) -> ListCategoriesOutput:
    categories = list(
        session.execute(select(Category.name).order_by(Category.name.asc())).scalars().all()
    )
    return ListCategoriesOutput(categories=[str(c) for c in categories])


def get_monthly_summary(
    session: Session, year: int, month: int, *, currency: str = "ILS"
) -> dict[str, object]:
    """Return spending breakdown, total income, and tx count for a calendar month."""
    last_day = calendar.monthrange(year, month)[1]
    start = date(year, month, 1)
    end = date(year, month, last_day)
    breakdown = get_spending_by_category(
        session,
        GetSpendingByCategoryInput(start_date=start, end_date=end),
        currency=currency,
    )
    income_total = int(
        session.execute(
            select(func.coalesce(func.sum(Transaction.amount_cents), 0)).where(
                Transaction.type == "income",
                Transaction.date >= start,
                Transaction.date <= end,
            )
        ).scalar_one()
    )
    tx_count = sum(c.transaction_count for c in breakdown.categories)
    return {
        "month": f"{year:04d}-{month:02d}",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "currency": currency,
        "total_spending_cents": breakdown.total_cents,
        "total_income_cents": income_total,
        "transaction_count": tx_count,
        "categories": [c.model_dump(mode="json") for c in breakdown.categories],
    }
