"""The office day's check-in rule, kept in one place for every report.

A check-in is Late when its time is later than the deadline:

- Up to 1 December 2026 the deadline was 08:30:00, so 08:30:01 was late.
- From 2 December 2026 it is 08:30:59, so the whole 08:30 minute is on time
  and 08:31:00 is the first late check-in.

The date matters so that reports over older days keep the marks that were
recorded at the time. The biometric schedulers (BiometricAttendence and
Attendance_Jamshoro_Schedular) store the same rule with each punch, so keep
them in step with this file.

Only the check-in is affected; the 16:00 check-out deadline is unchanged.
"""
from datetime import date, datetime, time

LATE_RULE_FROM = date(2026, 12, 2)
CHECK_IN_DEADLINE = time(8, 30, 59)
CHECK_IN_DEADLINE_BEFORE = time(8, 30, 0)
CHECK_OUT_DEADLINE = time(16, 0)


def check_in_deadline(day=None):
    """The latest on-time check-in for `day` (a date or datetime; today if None)."""
    if day is None:
        day = date.today()
    if isinstance(day, datetime):
        day = day.date()
    return CHECK_IN_DEADLINE if day >= LATE_RULE_FROM else CHECK_IN_DEADLINE_BEFORE


def is_late(checkin):
    """True when a check-in datetime is past its day's deadline."""
    return checkin.time() > check_in_deadline(checkin)
