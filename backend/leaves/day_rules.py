"""Which days a leave or official-work application may cover.

Shared by the Apply Leave and Official Work endpoints so the two cannot drift:

- Weekends and public holidays may be *sandwiched* inside an application (e.g.
  official work 7 Dec - 15 Jan across 25 Dec), as long as it also covers at
  least one working day.
- An application made up only of weekend / public holiday day(s) is refused
  for office staff: they were not due at work on those days.
- Shift employees work weekends and holidays on their roster, so they may
  apply for any day, weekend- or holiday-only included. A shift employee is
  anyone on the NCC / RCC(N) / Jamshoro duty rosters
  (attendance.team_shifts.shift_staff) or in the shift_user_map table.
"""
from datetime import timedelta

from sqlalchemy import text

from db import SessionLocal


def shift_employee_ids():
    """ERP IDs of every shift employee (see module docstring)."""
    # Imported here: the attendance app imports leaves.views at load time.
    from attendance.team_shifts import shift_staff

    ids = set(shift_staff())
    session = None
    try:
        session = SessionLocal()
        ids |= {int(row[0]) for row in session.execute(
            text("SELECT DISTINCT ErpID FROM shift_user_map WHERE ErpID IS NOT NULL")
        ).fetchall()}
    except Exception:
        pass  # the roster lists above still apply
    finally:
        if session is not None:
            session.close()
    return ids


def is_shift_employee(erp_id):
    try:
        return int(erp_id or 0) in shift_employee_ids()
    except (TypeError, ValueError):
        return False


def has_working_day(start, end, holiday_dates):
    day = start
    while day <= end:
        if day.weekday() not in (5, 6) and day not in holiday_dates:
            return True
        day += timedelta(days=1)
    return False


def off_day_refusal(erp_id, start, end, holiday_dates, what="Leave"):
    """Why these dates may not be applied for, or None.

    `holiday_dates`: the public holidays between start and end (a set of dates).
    """
    if has_working_day(start, end, holiday_dates):
        return None  # weekends / holidays inside the range are sandwiched: fine
    if is_shift_employee(erp_id):
        return None  # shift staff work weekends and holidays
    return (f"{what} cannot be applied only for weekend or public holiday day(s). "
            "Weekends and holidays inside a longer period are fine.")
