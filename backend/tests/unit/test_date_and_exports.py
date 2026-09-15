from datetime import date
from decimal import Decimal

import pytest

from app.core.exceptions import StockWiseError
from app.utils.date_range import DatePreset, pct_change, resolve_date_range
from app.utils.exports import sanitize_csv_cell


def test_resolve_date_range_custom_and_previous_period() -> None:
    resolved = resolve_date_range(
        preset=DatePreset.CUSTOM,
        start_date=date(2026, 9, 1),
        end_date=date(2026, 9, 10),
        timezone_name="Asia/Kathmandu",
    )
    assert resolved.start_date == date(2026, 9, 1)
    assert resolved.end_date == date(2026, 9, 10)
    assert resolved.prev_start_date == date(2026, 8, 22)
    assert resolved.prev_end_date == date(2026, 8, 31)
    assert resolved.start_utc < resolved.end_utc


def test_resolve_date_range_validation_errors() -> None:
    with pytest.raises(StockWiseError, match="after end_date"):
        resolve_date_range(
            preset=DatePreset.CUSTOM,
            start_date=date(2026, 9, 10),
            end_date=date(2026, 9, 1),
        )
    with pytest.raises(StockWiseError, match="cannot exceed"):
        resolve_date_range(
            preset=DatePreset.CUSTOM,
            start_date=date(2025, 1, 1),
            end_date=date(2026, 9, 1),
            max_days=366,
        )


def test_pct_change_handles_zero_baseline() -> None:
    assert pct_change(Decimal("100.00"), Decimal("0.00")) is None
    assert pct_change(Decimal("150.00"), Decimal("100.00")) == Decimal("50.00")
    assert pct_change(Decimal("75.00"), Decimal("100.00")) == Decimal("-25.00")


def test_sanitize_csv_cell_prevents_formula_injection() -> None:
    assert sanitize_csv_cell("=SUM(A1:A2)") == "'=SUM(A1:A2)"
    assert sanitize_csv_cell("+cmd|' /C calc'!A0") == "'+cmd|' /C calc'!A0"
    assert sanitize_csv_cell("-10+20") == "'-10+20"
    assert sanitize_csv_cell("@SUM(1,2)") == "'@SUM(1,2)"
    assert sanitize_csv_cell("Normal Product") == "Normal Product"
    assert sanitize_csv_cell(42) == 42
    assert sanitize_csv_cell(Decimal("125.50")) == Decimal("125.50")
