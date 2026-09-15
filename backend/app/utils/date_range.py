from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from zoneinfo import ZoneInfo

from app.core.exceptions import StockWiseError


class DatePreset(StrEnum):
    TODAY = "today"
    YESTERDAY = "yesterday"
    LAST_7_DAYS = "last_7_days"
    LAST_30_DAYS = "last_30_days"
    THIS_MONTH = "this_month"
    PREVIOUS_MONTH = "previous_month"
    THIS_YEAR = "this_year"
    CUSTOM = "custom"


@dataclass(frozen=True)
class ResolvedDateRange:
    preset: DatePreset
    start_date: date
    end_date: date
    start_utc: datetime
    end_utc: datetime
    prev_start_date: date
    prev_end_date: date
    prev_start_utc: datetime
    prev_end_utc: datetime


def resolve_date_range(
    *,
    preset: DatePreset = DatePreset.LAST_30_DAYS,
    start_date: date | None = None,
    end_date: date | None = None,
    timezone_name: str = "Asia/Kathmandu",
    max_days: int = 366,
) -> ResolvedDateRange:
    """Resolve user-facing date filters into inclusive UTC boundaries in the business timezone."""
    tz = ZoneInfo(timezone_name)
    today = datetime.now(UTC).astimezone(tz).date()

    if preset == DatePreset.TODAY:
        s_date, e_date = today, today
    elif preset == DatePreset.YESTERDAY:
        yesterday = today - timedelta(days=1)
        s_date, e_date = yesterday, yesterday
    elif preset == DatePreset.LAST_7_DAYS:
        s_date, e_date = today - timedelta(days=6), today
    elif preset == DatePreset.LAST_30_DAYS:
        s_date, e_date = today - timedelta(days=29), today
    elif preset == DatePreset.THIS_MONTH:
        s_date, e_date = today.replace(day=1), today
    elif preset == DatePreset.PREVIOUS_MONTH:
        first_this = today.replace(day=1)
        last_prev = first_this - timedelta(days=1)
        s_date, e_date = last_prev.replace(day=1), last_prev
    elif preset == DatePreset.THIS_YEAR:
        s_date, e_date = today.replace(month=1, day=1), today
    else:  # DatePreset.CUSTOM
        if start_date is None or end_date is None:
            raise StockWiseError(
                message="Both start_date and end_date are required for custom date range.",
                code="INVALID_DATE_RANGE",
                status_code=400,
            )
        s_date, e_date = start_date, end_date

    if s_date > e_date:
        raise StockWiseError(
            message="start_date cannot be after end_date.",
            code="INVALID_DATE_RANGE",
            status_code=400,
        )

    span_days = (e_date - s_date).days + 1
    if span_days > max_days:
        raise StockWiseError(
            message=f"Date range cannot exceed {max_days} days.",
            code="DATE_RANGE_TOO_LARGE",
            status_code=400,
        )

    prev_e_date = s_date - timedelta(days=1)
    prev_s_date = prev_e_date - timedelta(days=span_days - 1)

    return ResolvedDateRange(
        preset=preset,
        start_date=s_date,
        end_date=e_date,
        start_utc=datetime.combine(s_date, time.min, tzinfo=tz).astimezone(UTC),
        end_utc=datetime.combine(e_date, time.max, tzinfo=tz).astimezone(UTC),
        prev_start_date=prev_s_date,
        prev_end_date=prev_e_date,
        prev_start_utc=datetime.combine(prev_s_date, time.min, tzinfo=tz).astimezone(UTC),
        prev_end_utc=datetime.combine(prev_e_date, time.max, tzinfo=tz).astimezone(UTC),
    )


def pct_change(current: Decimal, previous: Decimal) -> Decimal | None:
    """Compute percentage change, returning None when previous period baseline is zero."""
    if previous == Decimal("0.00"):
        return None
    change = ((current - previous) / previous) * Decimal("100")
    return change.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
