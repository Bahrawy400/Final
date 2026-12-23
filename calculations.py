"""Pure date allocation helpers used by the leave-balance service."""
from datetime import date, timedelta
from decimal import Decimal
import calendar


def _allocate(parts, total):
    total = Decimal(str(total))
    full = sum(parts.values(), Decimal('0'))
    if not parts:
        return {}
    if not full:
        raise ValueError('Cannot allocate leave days across a period with no working days.')
    result = {}
    remaining = total
    keys = list(parts)
    for key in keys[:-1]:
        value = (total * parts[key] / full * 2).quantize(Decimal('1')) / 2
        result[key] = value
        remaining -= value
    result[keys[-1]] = remaining
    return result


def allocate_by_year(start, end, total, working_days):
    parts = {}
    cursor = start
    while cursor <= end:
        year_end = min(end, date(cursor.year, 12, 31))
        parts[cursor.year] = Decimal(str(working_days(cursor, year_end)))
        cursor = year_end + timedelta(days=1)
    return _allocate(parts, total)


def allocate_by_month(start, end, total, working_days):
    parts = {}
    cursor = start
    while cursor <= end:
        key = (cursor.year, cursor.month)
        month_end = date(cursor.year, cursor.month, calendar.monthrange(cursor.year, cursor.month)[1])
        stop = min(end, month_end)
        parts[key] = Decimal(str(working_days(cursor, stop)))
        cursor = stop + timedelta(days=1)
    return _allocate(parts, total)


def mission_working_days(start, end):
    """Count mission days inclusively, excluding Friday and Saturday only.

    This rule is intentionally separate from leave working-day settings.
    """
    if end < start:
        raise ValueError('Mission end date must not precede start date.')
    count = 0
    cursor = start
    while cursor <= end:
        if cursor.weekday() not in (4, 5):  # Friday=4, Saturday=5
            count += 1
        cursor += timedelta(days=1)
    return Decimal(count)
