"""Shared formatting, date range and currency helpers."""
from __future__ import annotations

import datetime as dt

TODAY = dt.date(2026, 12, 11)
ANCHOR = "2026-12"
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"]
SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep",
                "Oct", "Nov", "Dec"]

CURRENCIES = {
    "USD": {"symbol": "$", "label": "US dollar", "rate": 1.0, "code": "USD"},
    "GBP": {"symbol": "£", "label": "Pound sterling", "rate": 0.79, "code": "GBP"},
    "EUR": {"symbol": "€", "label": "Euro", "rate": 0.92, "code": "EUR"},
}

PRESETS = {
    "this_month": {"label": "This month", "months": 1},
    "last_3_months": {"label": "Last 3 months", "months": 3},
    "last_6_months": {"label": "Last 6 months", "months": 6},
    "ytd": {"label": "Year to date", "months": 12},
    "last_12_months": {"label": "Last 12 months", "months": 12},
}
DEFAULT_RANGE = "this_month"


def month_index(period: str) -> int:
    year, month = period.split("-")
    return int(year) * 12 + int(month) - 1


def period_from_index(index: int) -> str:
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def shift_month(period: str, delta: int) -> str:
    return period_from_index(month_index(period) + delta)


def month_label(period: str, short: bool = True) -> str:
    year, month = (int(x) for x in period.split("-"))
    name = SHORT_MONTHS[month - 1] if short else MONTH_NAMES[month - 1]
    return f"{name} {year}" if short else f"{name} {year}"


def resolve_range(preset: str) -> dict:
    """Turn a named preset into a start month, end month and display label."""
    preset = preset if preset in PRESETS else DEFAULT_RANGE
    months = PRESETS[preset]["months"]
    if preset == "ytd":
        start = "2026-01"
    else:
        start = shift_month(ANCHOR, -(months - 1))
    end = ANCHOR
    periods = [period_from_index(i) for i in range(month_index(start), month_index(end) + 1)]
    if start == end:
        label = f"{MONTH_NAMES[int(end[5:]) - 1]} {end[:4]}"
        short_label = f"{SHORT_MONTHS[int(end[5:]) - 1]} {end[:4]}"
    elif start[:4] == end[:4]:
        label = f"{MONTH_NAMES[int(start[5:]) - 1]} to {MONTH_NAMES[int(end[5:]) - 1]} {end[:4]}"
        short_label = f"{SHORT_MONTHS[int(start[5:]) - 1]}–{SHORT_MONTHS[int(end[5:]) - 1]} {end[:4]}"
    else:
        label = f"{month_label(start, False)} to {month_label(end, False)}"
        short_label = f"{month_label(start)} to {month_label(end)}"
    return {
        "key": preset,
        "start": start,
        "end": end,
        "periods": periods,
        "label": label,
        "short_label": short_label,
        "months": len(periods),
        "prev_start": shift_month(start, -len(periods)),
        "prev_end": shift_month(start, -1),
    }


def resolve_currency(code: str | None) -> dict:
    code = (code or "USD").upper()
    if code not in CURRENCIES:
        code = "USD"
    info = dict(CURRENCIES[code])
    info["code"] = code
    return info


def convert(amount_base: float, currency: dict) -> float:
    return (amount_base or 0.0) * currency["rate"]


def money(amount: float, currency: dict, decimals: int = 0, sign: bool = False) -> str:
    """Format a base-USD amount in the chosen currency."""
    value = convert(amount_base=amount, currency=currency)
    prefix = "+" if sign and value > 0 else ""
    if decimals == 0:
        return f"{prefix}{currency['symbol']}{abs(value):,.0f}" if value < 0 else f"{prefix}{currency['symbol']}{value:,.0f}"
    text = f"{prefix}{currency['symbol']}{abs(value):,.{decimals}f}"
    return f"-{text}" if value < 0 else text


def num(value: float | int | None, decimals: int = 0) -> str:
    if value is None:
        return "—"
    return f"{value:,.{decimals}f}"


def pct(value: float | None, decimals: int = 1, sign: bool = False) -> str:
    if value is None:
        return "—"
    prefix = "+" if sign and value > 0 else ""
    return f"{prefix}{value:.{decimals}f}%"


def short_num(value: float | int | None) -> str:
    if value is None:
        return "—"
    value = float(value)
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    if abs(value) >= 10_000:
        return f"{value / 1_000:.0f}k"
    if abs(value) >= 1_000:
        return f"{value / 1_000:.1f}k"
    return f"{value:,.0f}"


def day_label(value: str) -> str:
    parsed = dt.date.fromisoformat(value)
    return f"{parsed.day} {SHORT_MONTHS[parsed.month - 1]} {parsed.year}"


def day_month(value: str) -> str:
    parsed = dt.date.fromisoformat(value)
    return f"{parsed.day} {SHORT_MONTHS[parsed.month - 1]}"


def iso_week_start(value: dt.date) -> dt.date:
    return value - dt.timedelta(days=value.weekday())


def human_delta(amount_base: float, currency: dict) -> str:
    """Neutral magnitude, no arrows: 'up $412' or 'down $120'."""
    value = convert(amount_base, currency)
    direction = "up" if value >= 0 else "down"
    return f"{direction} {currency['symbol']}{abs(value):,.0f}"
