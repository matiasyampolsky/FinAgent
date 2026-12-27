"""Strict Pydantic v2 input/output schemas for all 8 finance tools.

All monetary values are integer agorot (`*_cents`, `int`). Percentages and ratios may be floats.
All date ranges are inclusive (`start_date <= date <= end_date`).
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class EmptyInput(_ToolInput):
    pass


class DateRangeInput(_ToolInput):
    start_date: date = Field(description="Inclusive start date (YYYY-MM-DD).")
    end_date: date = Field(description="Inclusive end date (YYYY-MM-DD).")

    @model_validator(mode="after")
    def _validate_range(self) -> DateRangeInput:
        if self.start_date > self.end_date:
            raise ValueError("start_date must be on or before end_date")
        return self


# --- 1. get_spending_total ----------------------------------------------------


class GetSpendingTotalInput(DateRangeInput):
    category: str | None = Field(
        default=None,
        min_length=1,
        max_length=50,
        description="Optional category name (case-insensitive exact match).",
    )
    merchant: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Optional merchant name (case-insensitive exact, or substring fallback).",
    )


class GetSpendingTotalOutput(BaseModel):
    start_date: date
    end_date: date
    category: str | None
    merchant: str | None
    currency: str
    total_cents: int
    transaction_count: int


# --- 2. get_spending_by_category ----------------------------------------------


class GetSpendingByCategoryInput(DateRangeInput):
    pass


class CategorySpend(BaseModel):
    category: str
    total_cents: int
    transaction_count: int
    share_pct: float


class GetSpendingByCategoryOutput(BaseModel):
    start_date: date
    end_date: date
    currency: str
    total_cents: int
    categories: list[CategorySpend]


# --- 3. compare_periods -------------------------------------------------------


class ComparePeriodsInput(_ToolInput):
    a_start: date = Field(description="Period A inclusive start date (YYYY-MM-DD).")
    a_end: date = Field(description="Period A inclusive end date (YYYY-MM-DD).")
    b_start: date = Field(description="Period B inclusive start date (YYYY-MM-DD).")
    b_end: date = Field(description="Period B inclusive end date (YYYY-MM-DD).")
    category: str | None = Field(
        default=None,
        min_length=1,
        max_length=50,
        description="Optional category filter (case-insensitive exact match).",
    )

    @model_validator(mode="after")
    def _validate_ranges(self) -> ComparePeriodsInput:
        if self.a_start > self.a_end:
            raise ValueError("a_start must be on or before a_end")
        if self.b_start > self.b_end:
            raise ValueError("b_start must be on or before b_end")
        return self


class PeriodTotal(BaseModel):
    start_date: date
    end_date: date
    total_cents: int
    transaction_count: int


class ComparePeriodsOutput(BaseModel):
    period_a: PeriodTotal
    period_b: PeriodTotal
    category: str | None
    currency: str
    diff_cents: int
    diff_pct: float | None


# --- 4. get_top_merchants -----------------------------------------------------


class GetTopMerchantsInput(DateRangeInput):
    limit: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Maximum number of merchants to return (1..20).",
    )


class MerchantSpend(BaseModel):
    merchant: str
    category: str
    total_cents: int
    transaction_count: int


class GetTopMerchantsOutput(BaseModel):
    start_date: date
    end_date: date
    currency: str
    merchants: list[MerchantSpend]


# --- 5. list_transactions -----------------------------------------------------


class ListTransactionsInput(DateRangeInput):
    category: str | None = Field(
        default=None,
        min_length=1,
        max_length=50,
        description="Optional category filter (case-insensitive exact match).",
    )
    merchant: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Optional merchant filter (case-insensitive exact, or substring fallback).",
    )
    min_amount_cents: int | None = Field(
        default=None,
        ge=1,
        description="Optional minimum transaction amount in integer agorot (100 = 1 ILS).",
    )
    limit: int = Field(
        default=20,
        ge=1,
        le=50,
        description="Maximum number of rows to return (1..50).",
    )


class TransactionItem(BaseModel):
    id: int
    date: date
    amount_cents: int
    type: Literal["expense", "income"]
    merchant: str
    category: str
    description: str


class ListTransactionsOutput(BaseModel):
    start_date: date
    end_date: date
    currency: str
    total_matching: int
    truncated: bool
    transactions: list[TransactionItem]


# --- 6. get_recurring_charges -------------------------------------------------


class RecurringCharge(BaseModel):
    merchant: str
    category: str
    typical_amount_cents: int
    consecutive_months: int
    first_charged: date
    last_charged: date
    is_active: bool


class GetRecurringChargesOutput(BaseModel):
    reference_date: date
    currency: str
    active_monthly_total_cents: int
    subscriptions: list[RecurringCharge]


# --- 7. detect_anomalies ------------------------------------------------------


class DetectAnomaliesInput(DateRangeInput):
    pass


class AnomalyItem(BaseModel):
    transaction_id: int
    date: date
    merchant: str
    category: str
    amount_cents: int
    baseline_cents: int
    baseline_source: Literal["merchant", "category"]
    ratio: float
    description: str


class DetectAnomaliesOutput(BaseModel):
    start_date: date
    end_date: date
    currency: str
    rule: str
    anomalies: list[AnomalyItem]


# --- 8. list_categories -------------------------------------------------------


class ListCategoriesOutput(BaseModel):
    categories: list[str]
