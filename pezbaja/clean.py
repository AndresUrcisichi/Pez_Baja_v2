"""Cleaning helpers: dates, amounts, periods. Robust to dirty cells."""
from __future__ import annotations
import datetime as _dt
import re
import math

_NUM_RE = re.compile(r"[^0-9,.\-]")


def parse_amount(val):
    """Parse money cell -> float or None. Handles text, $, commas, parens-neg, NaN."""
    if val is None:
        return None
    if isinstance(val, (int, float)):
        if isinstance(val, float) and math.isnan(val):
            return None
        return float(val)
    s = str(val).strip()
    if not s or s.lower() in {"nan", "-", "na", "n/a", "#ref!", "#value!"}:
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = _NUM_RE.sub("", s)
    if not s or s in {"-", ".", ","}:
        return None
    # 1,234.56 -> drop thousands commas; if comma is decimal (no dot) keep last as dot
    if "," in s and "." in s:
        s = s.replace(",", "")
    elif "," in s:
        # treat comma as decimal only if it looks like one (<=2 digits after)
        parts = s.split(",")
        if len(parts[-1]) <= 2 and len(parts) == 2:
            s = parts[0] + "." + parts[1]
        else:
            s = s.replace(",", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


_MONTHS = {
    "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
    "jul": 7, "ago": 8, "sep": 9, "oct": 10, "nov": 11, "dic": 12,
}


def parse_date(val):
    """Parse a date cell -> datetime.date or None."""
    if val is None:
        return None
    if isinstance(val, _dt.datetime):
        return val.date()
    if isinstance(val, _dt.date):
        return val
    s = str(val).strip()
    if not s or s.lower() == "nan":
        return None
    # ISO-ish
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%d/%m/%y"):
        try:
            return _dt.datetime.strptime(s[:10], fmt).date()
        except ValueError:
            pass
    return None


def period_of(d):
    """date -> 'YYYY-MM' or None."""
    if d is None:
        return None
    return f"{d.year:04d}-{d.month:02d}"
