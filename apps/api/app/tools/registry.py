"""Single tool registry shared by the API agent loop and the MCP stdio server."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from mcp import types as mcp_types
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.config import Settings
from app.services import finance
from app.services.finance import ToolInputError
from app.tools.schemas import (
    ComparePeriodsInput,
    ComparePeriodsOutput,
    DetectAnomaliesInput,
    DetectAnomaliesOutput,
    EmptyInput,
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
)

ToolHandler = Callable[[Session, BaseModel, Settings], BaseModel]


class ToolExecutionError(Exception):
    """Raised when a tool name is unknown, arguments fail validation, or input is invalid."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    handler: ToolHandler


def _handle_spending_total(session: Session, raw: BaseModel, settings: Settings) -> BaseModel:
    assert isinstance(raw, GetSpendingTotalInput)
    return finance.get_spending_total(session, raw, currency=settings.currency)


def _handle_spending_by_category(session: Session, raw: BaseModel, settings: Settings) -> BaseModel:
    assert isinstance(raw, GetSpendingByCategoryInput)
    return finance.get_spending_by_category(session, raw, currency=settings.currency)


def _handle_compare_periods(session: Session, raw: BaseModel, settings: Settings) -> BaseModel:
    assert isinstance(raw, ComparePeriodsInput)
    return finance.compare_periods(session, raw, currency=settings.currency)


def _handle_top_merchants(session: Session, raw: BaseModel, settings: Settings) -> BaseModel:
    assert isinstance(raw, GetTopMerchantsInput)
    return finance.get_top_merchants(session, raw, currency=settings.currency)


def _handle_list_transactions(session: Session, raw: BaseModel, settings: Settings) -> BaseModel:
    assert isinstance(raw, ListTransactionsInput)
    return finance.list_transactions(session, raw, currency=settings.currency)


def _handle_recurring_charges(session: Session, raw: BaseModel, settings: Settings) -> BaseModel:
    assert isinstance(raw, EmptyInput)
    return finance.get_recurring_charges(
        session,
        reference_date=settings.reference_date,
        currency=settings.currency,
    )


def _handle_detect_anomalies(session: Session, raw: BaseModel, settings: Settings) -> BaseModel:
    assert isinstance(raw, DetectAnomaliesInput)
    return finance.detect_anomalies(session, raw, currency=settings.currency)


def _handle_list_categories(session: Session, raw: BaseModel, settings: Settings) -> BaseModel:
    assert isinstance(raw, EmptyInput)
    del settings
    return finance.list_categories(session)


TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="get_spending_total",
        description=(
            "Return total expense spending and transaction count for an inclusive date range "
            "(YYYY-MM-DD), optionally filtered by category and/or merchant. "
            "Amounts are integer agorot (100 agorot = 1 ILS)."
        ),
        input_model=GetSpendingTotalInput,
        output_model=GetSpendingTotalOutput,
        handler=_handle_spending_total,
    ),
    ToolSpec(
        name="get_spending_by_category",
        description=(
            "Return expense spending grouped by category for an inclusive date range "
            "(YYYY-MM-DD), sorted from highest to lowest total_cents, with percentage shares. "
            "Amounts are integer agorot (100 agorot = 1 ILS)."
        ),
        input_model=GetSpendingByCategoryInput,
        output_model=GetSpendingByCategoryOutput,
        handler=_handle_spending_by_category,
    ),
    ToolSpec(
        name="compare_periods",
        description=(
            "Compare total expense spending between period A (a_start..a_end) and period B "
            "(b_start..b_end), both inclusive, optionally filtered by category. "
            "diff_cents = period_b - period_a (integer agorot). "
            "diff_pct is null when period_a total is 0."
        ),
        input_model=ComparePeriodsInput,
        output_model=ComparePeriodsOutput,
        handler=_handle_compare_periods,
    ),
    ToolSpec(
        name="get_top_merchants",
        description=(
            "Return top merchants ranked by total expense spending in an inclusive date range "
            "(YYYY-MM-DD). limit must be between 1 and 20 (default 5). "
            "Amounts are integer agorot (100 agorot = 1 ILS)."
        ),
        input_model=GetTopMerchantsInput,
        output_model=GetTopMerchantsOutput,
        handler=_handle_top_merchants,
    ),
    ToolSpec(
        name="list_transactions",
        description=(
            "List individual transactions (expenses and income) in an inclusive date range "
            "(YYYY-MM-DD), optionally filtered by category, merchant, and min_amount_cents "
            "(integer agorot). limit must be between 1 and 50 (default 20). Ordered newest first."
        ),
        input_model=ListTransactionsInput,
        output_model=ListTransactionsOutput,
        handler=_handle_list_transactions,
    ),
    ToolSpec(
        name="get_recurring_charges",
        description=(
            "Detect recurring subscription charges (category Subscriptions, same merchant, "
            "amounts within +/-5%, at least 3 consecutive months). Returns active and ended "
            "subscriptions with is_active relative to reference_date and "
            "active_monthly_total_cents."
        ),
        input_model=EmptyInput,
        output_model=GetRecurringChargesOutput,
        handler=_handle_recurring_charges,
    ),
    ToolSpec(
        name="detect_anomalies",
        description=(
            "Detect unusually large expense transactions within an inclusive date range "
            "(YYYY-MM-DD). Flags transactions where amount_cents > 3x the lower median of "
            "all historical expenses for the merchant (>= 3 expenses) or the category otherwise."
        ),
        input_model=DetectAnomaliesInput,
        output_model=DetectAnomaliesOutput,
        handler=_handle_detect_anomalies,
    ),
    ToolSpec(
        name="list_categories",
        description="List all valid transaction category names.",
        input_model=EmptyInput,
        output_model=ListCategoriesOutput,
        handler=_handle_list_categories,
    ),
)

_BY_NAME: dict[str, ToolSpec] = {spec.name: spec for spec in TOOLS}


def get_tool(name: str) -> ToolSpec:
    spec = _BY_NAME.get(name)
    if spec is None:
        raise ToolExecutionError(f"Unknown tool '{name}'.")
    return spec


def openai_tool_schemas() -> list[dict[str, Any]]:
    """OpenAI Chat Completions tool definitions derived from the registry."""
    return [
        {
            "type": "function",
            "function": {
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.input_model.model_json_schema(),
            },
        }
        for spec in TOOLS
    ]


def mcp_tools() -> list[mcp_types.Tool]:
    """MCP Tool definitions derived from the registry (zero duplication)."""
    return [
        mcp_types.Tool(
            name=spec.name,
            description=spec.description,
            input_schema=spec.input_model.model_json_schema(),
        )
        for spec in TOOLS
    ]


def execute_tool(
    session: Session,
    name: str,
    raw_args: Mapping[str, Any] | None,
    settings: Settings,
) -> tuple[dict[str, Any], int]:
    """Validate inputs, execute a registered tool, and return `(json_dict, duration_ms)`."""
    spec = get_tool(name)
    started = time.perf_counter()
    try:
        parsed = spec.input_model.model_validate(dict(raw_args) if raw_args is not None else {})
    except ValidationError as exc:
        messages = [
            f"{'.'.join(str(p) for p in e.get('loc', ()))}: {e.get('msg')}"
            if e.get("loc")
            else str(e.get("msg"))
            for e in exc.errors()[:5]
        ]
        raise ToolExecutionError(f"Invalid arguments for '{name}': {'; '.join(messages)}") from exc
    try:
        output = spec.handler(session, parsed, settings)
    except ToolInputError as exc:
        raise ToolExecutionError(str(exc)) from exc
    duration_ms = int((time.perf_counter() - started) * 1000)
    return output.model_dump(mode="json"), duration_ms
