"""Shift employees in the Team Level report (System Operation only).

The NCC shift staff (ncc_shifts.py), the RCC(N) control room staff
(rcc_north_shifts.py) and the RCC(S) Jamshoro control room staff
(jamshoro_shifts.py) work rostered shifts, not office hours. Read against
office hours they look absent on every rest day and on the office day after a
night, which drags the System Operation team's attendance % down.

For System Operation, apply_shift_roster replaces each shift employee's
office-day records with their roster:

  - a rostered duty is Present / Absent / leave / official work against that
    shift's own times, with the shift's own late / early marks;
  - a rest day is "Rest Day" (or "Extra Duty (Rest Day)" when they worked
    one), which, like a weekend, is not counted in the attendance %;
  - a date with no shift schedule entered: an office-day Absent becomes "No
    Shift Schedule", also not counted (anything else is kept as it was).

Every shift employee's day is marked `shift_day`, so the team report leaves
them out of the office-hours averages (check-in, check-out, hours worked).
Other sections are never passed here and are unchanged.
"""

from datetime import date

from . import jamshoro_shifts as jamshoro
from . import ncc_shifts as ncc
from . import rcc_north_shifts as rcc_north

SYSTEM_OPERATION = "System Operation"

# Three-shift schedules (shift_schedule.ShiftSchedule) and their label prefix.
SCHEDULES = ((ncc.SCHEDULE, "NCC"), (rcc_north.SCHEDULE, "RCC(N)"))


def shift_staff():
    """{erp_id: "NCC Shift A" | "RCC(N) Shift C" | "Jamshoro Shift B" | ...}
    for every shift employee."""
    staff = {}
    for roster in jamshoro.ROSTERS.values():
        for group, members in roster.groups.items():
            for member in members:
                staff[member.erp_id] = f"Jamshoro Shift {group}"
    for schedule, prefix in SCHEDULES:
        for group, members in schedule.members.items():
            for member in members:
                staff[member.erp_id] = f"{prefix} Shift {group}"
    return staff


def _hmm(hours):
    if hours is None:
        return "-"
    minutes = int(round(hours * 60))
    return f"{minutes // 60}:{minutes % 60:02d}"


def _duty_rows(session, fromdate, todate, now):
    """{(erp_id, "YYYY-MM-DD"): row} for rostered duties and extra duties, and
    {erp_id: function(date) -> bool} telling whether a schedule covers a date."""
    rostered, extra, covered = {}, {}, {}

    rows = []
    for schedule, _prefix in SCHEDULES:
        ids = schedule.erp_ids()
        loaded = ncc.load(session, ids, fromdate, todate)
        rows += schedule.build_report(fromdate, todate, *loaded, now)[0]
        for erp_id in ids:
            covered[erp_id] = lambda day, schedule=schedule: schedule.duties_on(day) is not None
    jam_members = jamshoro._members_in(fromdate, todate)
    if jam_members:
        loaded = jamshoro._load(session, jam_members, fromdate, todate)
        rows += jamshoro.build_report(fromdate, todate, *loaded, now)[0]
    for erp_id in shift_staff():
        covered.setdefault(erp_id, lambda day: jamshoro.duties_on(day) is not None)

    for row in rows:
        (rostered if row["rostered"] else extra).setdefault((row["erp_id"], row["date"]), row)
    return rostered, extra, covered


def apply_shift_roster(session, records, fromdate, todate, now):
    """Rewrite the shift employees' day records (in place) from their roster.
    Returns the records."""
    staff = shift_staff()
    mine = [r for r in records if r["erp_id"] in staff]
    if not mine:
        return records
    rostered, extra, covered = _duty_rows(session, fromdate, todate, now)

    for record in mine:
        key = (record["erp_id"], record["date"])
        record["shift"] = staff[record["erp_id"]]
        record["shift_day"] = True
        duty = rostered.get(key)
        if duty is not None:
            _from_duty(record, duty)
        elif covered[record["erp_id"]](date.fromisoformat(record["date"])):
            worked = extra.get(key)
            if worked is not None:
                _from_duty(record, worked)
            record["flag"] = "Extra Duty (Rest Day)" if worked is not None else "Rest Day"
            record["flag_type"] = "rest"
        elif record["flag_type"] == "absent":
            record["flag"], record["flag_type"] = "No Shift Schedule", "rest"
    return records


def _from_duty(record, duty):
    """Copy a matched shift duty (ncc / jamshoro row) into a day record."""
    kind = duty["status_type"]
    shift = f"{duty['duty']} shift"
    record.update({
        "checkin_time": duty["checkin_time"] or "-",
        "checkout_time": duty["checkout_time"] or "-",
        "worked_hours": _hmm(duty["worked_hours"]),
        "late_status": "Late" if duty["late_in"] else ("On Time" if duty["checkin_time"] else "-"),
        "early_status": "Early" if duty["early_out"] else ("On Time" if duty["checkout_time"] else "-"),
        "flag": {
            "present": f"Present ({shift})",
            "absent": f"Absent ({shift})",
            "future": "-",
        }.get(kind, duty["status"]),
        "flag_type": "present" if kind == "extra" else kind,
        "on_leave": kind == "leave",
        # "Leave Pending (Casual Leave)" -> "Casual Leave", as mark_pending sets it.
        **({"pending_leave": duty["status"][len("Leave Pending ("):-1]} if kind == "pending" else {}),
        "short_leave": None,
        "short_leave_start": None,
        "short_leave_end": None,
    })
