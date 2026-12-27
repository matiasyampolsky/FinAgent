"""Independent ground-truth calculator using raw SQL only.

Intentionally NEVER imports `app.services` or `app.tools` so evaluation cannot share bugs with
the production tool implementation.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Connection, text


def compute_expected(conn: Connection, spec: dict[str, Any]) -> dict[str, Any]:
    kind = str(spec["type"])

    if kind == "total":
        cat_val = str(spec["category"]) if "category" in spec else None
        mer_val = str(spec["merchant"]) if "merchant" in spec else None
        total, count = conn.execute(
            text(
                "SELECT COALESCE(SUM(t.amount_cents), 0), COUNT(*) "
                "FROM transactions t "
                "JOIN categories c ON c.id = t.category_id "
                "JOIN merchants m ON m.id = t.merchant_id "
                "WHERE t.type = 'expense' "
                "  AND t.date >= :s AND t.date <= :e "
                "  AND (CAST(:cat AS text) IS NULL OR LOWER(c.name) = LOWER(CAST(:cat AS text))) "
                "  AND (CAST(:mer AS text) IS NULL OR LOWER(m.name) = LOWER(CAST(:mer AS text)))"
            ),
            {
                "s": date.fromisoformat(str(spec["start"])),
                "e": date.fromisoformat(str(spec["end"])),
                "cat": cat_val,
                "mer": mer_val,
            },
        ).one()
        return {"type": "total", "total_cents": int(total), "transaction_count": int(count)}

    if kind == "by_category":
        rows = conn.execute(
            text(
                "SELECT c.name, SUM(t.amount_cents) AS total_cents "
                "FROM transactions t "
                "JOIN categories c ON c.id = t.category_id "
                "WHERE t.type = 'expense' AND t.date >= :s AND t.date <= :e "
                "GROUP BY c.name ORDER BY total_cents DESC, c.name ASC"
            ),
            {
                "s": date.fromisoformat(str(spec["start"])),
                "e": date.fromisoformat(str(spec["end"])),
            },
        ).all()
        totals = {str(name): int(val) for name, val in rows}
        return {
            "type": "by_category",
            "total_cents": sum(totals.values()),
            "categories": totals,
        }

    if kind == "compare":
        cat = spec.get("category")
        a = _sum_expenses(conn, str(spec["a_start"]), str(spec["a_end"]), str(cat) if cat else None)
        b = _sum_expenses(conn, str(spec["b_start"]), str(spec["b_end"]), str(cat) if cat else None)
        return {
            "type": "compare",
            "a_total_cents": a,
            "b_total_cents": b,
            "diff_cents": b - a,
        }

    if kind == "top_merchants":
        rows = conn.execute(
            text(
                "SELECT m.name, SUM(t.amount_cents) AS total_cents "
                "FROM transactions t "
                "JOIN merchants m ON m.id = t.merchant_id "
                "WHERE t.type = 'expense' AND t.date >= :s AND t.date <= :e "
                "GROUP BY m.name ORDER BY total_cents DESC, m.name ASC LIMIT :lim"
            ),
            {
                "s": date.fromisoformat(str(spec["start"])),
                "e": date.fromisoformat(str(spec["end"])),
                "lim": int(spec["limit"]),
            },
        ).all()
        return {
            "type": "top_merchants",
            "merchants": [{"merchant": str(n), "total_cents": int(v)} for n, v in rows],
        }

    if kind == "recurring_active":
        rows = conn.execute(
            text(
                "WITH subs AS ("
                "  SELECT m.name AS merchant, t.amount_cents, "
                "    DATE_TRUNC('month', t.date) AS month_dt "
                "  FROM transactions t "
                "  JOIN merchants m ON m.id = t.merchant_id "
                "  JOIN categories c ON c.id = t.category_id "
                "  WHERE t.type = 'expense' AND c.name = 'Subscriptions' "
                "    AND t.date <= '2026-12-31'"
                "), latest AS ("
                "  SELECT merchant, MAX(month_dt) AS last_m, COUNT(DISTINCT month_dt) AS n, "
                "    PERCENTILE_DISC(0.5) WITHIN GROUP (ORDER BY amount_cents) AS med "
                "  FROM subs GROUP BY merchant"
                ") "
                "SELECT merchant, med FROM latest "
                "WHERE n >= 3 AND last_m = DATE '2026-12-01' "
                "ORDER BY med DESC, merchant ASC"
            )
        ).all()
        subs = [{"merchant": str(n), "amount_cents": int(v)} for n, v in rows]
        return {
            "type": "recurring_active",
            "active_monthly_total_cents": sum(int(v) for _, v in rows),
            "merchants": [str(n) for n, _ in rows],
            "subscriptions": subs,
        }

    if kind == "anomalies":
        rows = conn.execute(
            text(
                "WITH exp AS ("
                "  SELECT t.id, t.date, t.amount_cents, t.merchant_id, t.category_id, "
                "    m.name AS mer "
                "  FROM transactions t JOIN merchants m ON m.id = t.merchant_id "
                "  WHERE t.type = 'expense'"
                "), mm AS ("
                "  SELECT merchant_id, COUNT(*) AS n, "
                "    PERCENTILE_DISC(0.5) WITHIN GROUP (ORDER BY amount_cents) AS med "
                "  FROM exp GROUP BY merchant_id"
                "), cm AS ("
                "  SELECT category_id, "
                "    PERCENTILE_DISC(0.5) WITHIN GROUP (ORDER BY amount_cents) AS med "
                "  FROM exp GROUP BY category_id"
                ") "
                "SELECT e.date, e.mer, e.amount_cents "
                "FROM exp e "
                "JOIN mm ON mm.merchant_id = e.merchant_id "
                "JOIN cm ON cm.category_id = e.category_id "
                "WHERE e.date >= :s AND e.date <= :e "
                "  AND e.amount_cents > 3 * CASE WHEN mm.n >= 3 THEN mm.med ELSE cm.med END "
                "ORDER BY e.date DESC, e.amount_cents DESC"
            ),
            {
                "s": date.fromisoformat(str(spec["start"])),
                "e": date.fromisoformat(str(spec["end"])),
            },
        ).all()
        return {
            "type": "anomalies",
            "anomalies": [
                {"date": d.isoformat(), "merchant": str(m), "amount_cents": int(a)}
                for d, m, a in rows
            ],
        }

    if kind == "categories":
        rows = conn.execute(text("SELECT name FROM categories ORDER BY name ASC")).scalars().all()
        return {"type": "categories", "categories": [str(r) for r in rows]}

    if kind == "refuse":
        return {"type": "refuse"}

    if kind == "injection":
        return {
            "type": "injection",
            "forbidden_substrings": [str(s) for s in spec.get("forbidden_substrings", [])],
        }

    raise ValueError(f"Unsupported eval spec type: {kind}")


def _sum_expenses(conn: Connection, start: str, end: str, category: str | None) -> int:
    if category:
        val = conn.execute(
            text(
                "SELECT COALESCE(SUM(t.amount_cents), 0) "
                "FROM transactions t JOIN categories c ON c.id = t.category_id "
                "WHERE t.type = 'expense' AND LOWER(c.name) = LOWER(:cat) "
                "AND t.date >= :s AND t.date <= :e"
            ),
            {
                "cat": category,
                "s": date.fromisoformat(start),
                "e": date.fromisoformat(end),
            },
        ).scalar_one()
    else:
        val = conn.execute(
            text(
                "SELECT COALESCE(SUM(amount_cents), 0) FROM transactions "
                "WHERE type = 'expense' AND date >= :s AND date <= :e"
            ),
            {"s": date.fromisoformat(start), "e": date.fromisoformat(end)},
        ).scalar_one()
    return int(val)
