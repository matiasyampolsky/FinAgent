"""Seed: determinism, size, idempotency and the six documented anomalies."""

from __future__ import annotations

from collections import defaultdict
from statistics import median_low

from sqlalchemy import Connection, text

from app.db.seed import PLANTED_ANOMALIES, fingerprint, generate, seed


def test_generate_is_deterministic() -> None:
    assert fingerprint(generate()) == fingerprint(generate())


def test_size_and_date_range() -> None:
    rows = generate()
    assert 2000 <= len(rows) <= 3000
    assert min(r.date for r in rows).isoformat() == "2025-01-01"
    assert max(r.date for r in rows).isoformat() <= "2026-12-31"
    assert all(isinstance(r.amount_cents, int) and r.amount_cents > 0 for r in rows)


def test_monthly_salary_and_rent_present() -> None:
    rows = generate()
    salary_months = {(r.date.year, r.date.month) for r in rows if r.description == "Monthly salary"}
    rent_months = {(r.date.year, r.date.month) for r in rows if r.description == "Monthly rent"}
    assert len(salary_months) == 24
    assert len(rent_months) == 24


def test_exactly_six_anomalies_by_documented_rule() -> None:
    """Independent re-implementation of the rule: amount > 3x lower median of the merchant
    (merchants with >= 3 expenses) or of the category otherwise."""
    rows = [r for r in generate() if r.type == "expense"]
    by_merchant: dict[str, list[int]] = defaultdict(list)
    by_category: dict[str, list[int]] = defaultdict(list)
    for r in rows:
        by_merchant[r.merchant].append(r.amount_cents)
        by_category[r.category].append(r.amount_cents)
    flagged = []
    for r in rows:
        amounts = by_merchant[r.merchant]
        base = median_low(amounts) if len(amounts) >= 3 else median_low(by_category[r.category])
        if r.amount_cents > 3 * base:
            flagged.append((r.date, r.merchant, r.amount_cents))
    assert sorted(flagged) == sorted((d, m, a) for d, m, _, a, _ in PLANTED_ANOMALIES)


def test_seed_is_idempotent(conn: Connection) -> None:
    before = conn.execute(text("SELECT count(*) FROM transactions")).scalar_one()
    result = seed(conn)
    after = conn.execute(text("SELECT count(*) FROM transactions")).scalar_one()
    assert result.skipped is True
    assert before == after == len(generate())
    assert conn.execute(text("SELECT count(*) FROM categories")).scalar_one() == 11


def test_seed_replaces_stale_data(conn: Connection) -> None:
    conn.execute(text("DELETE FROM transactions WHERE id = 1"))
    result = seed(conn)
    assert result.skipped is False
    assert conn.execute(text("SELECT count(*) FROM transactions")).scalar_one() == len(generate())
