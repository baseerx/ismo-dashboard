"""Jamshoro Shift Report: the control room officers and staff of RCC(S) ISMO
Jamshoro, measured against their monthly Shift Duty Roster instead of office
hours.

The roster (issued monthly by Director (System Operations-RCC(S))) splits the
staff into four shift groups, A, B, C and D. Every date has one group on the
Day shift, one on the Night shift and two at rest:

    Day shift    08:00 to 20:00
    Night shift  20:00 to 08:00 the next morning

Adding a month: copy its two rows (DAY and NIGHT, one letter per date) and its
four groups into ROSTERS below. Each member is keyed by ERP ID, so names and
designations come from the employees table; `role` is the shift role printed
on the roster (Shift Supervisor, Shift Engineer, ...).

How punches are matched to a shift
-----------------------------------
The Jamshoro biometric scheduler labels punches by office-day rules, so the
punch that starts a night shift at 20:00 is often stored as "Checked Out" and
the one that ends it at 08:00 as "Checked In". The status is therefore
ignored: a duty takes
    check-in  = the earliest punch from 2 h before to 6 h after the start,
    check-out = the latest punch from 6 h before to 4 h after the end,
so a night duty on 3 December reads punches from 3 Dec 18:00 to 4 Dec 12:00
(an office-hours check-out at 17:00 is not taken for a night check-in).

    Late In      check-in after start + 30 min (the whole 30th minute is on
                 time, as for the office day, see rules.py)
    Early Out    check-out before the shift end
    No Check-Out checked in, but no punch near the end once the shift is over

A rostered duty with no punch is, in order: on approved leave, on approved
official work, not yet reached (the shift has not started), else Absent.
Public holidays do not excuse a duty: the control room works every day.

Punches that no rostered duty used, and that make a whole shift (a check-in
and a check-out, or a check-in while the shift is still on), are reported as
extra duty, so the
roster's exceptions stay visible: "Extra Duty (Rest Day)" on a rest day (a
reliever or a mutual swap), "Off-Roster Duty" on the other shift of a day the
employee was rostered for (e.g. office hours on a night-duty day).
"""

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from sqlalchemy import bindparam, text

from .leave_cover import PENDING, pending_label

from db import SessionLocal

REPORT_MAX_DAYS = 62

DAY, NIGHT = "Day", "Night"
SHIFT_TIMES = {
    DAY: (time(8, 0), time(20, 0)),     # ends the same date
    NIGHT: (time(20, 0), time(8, 0)),   # ends the next morning
}
LATE_GRACE = timedelta(minutes=30, seconds=59)
IN_BEFORE, IN_AFTER = timedelta(hours=2), timedelta(hours=6)
OUT_BEFORE, OUT_AFTER = timedelta(hours=6), timedelta(hours=4)

GROUPS = ("A", "B", "C", "D")


@dataclass(frozen=True)
class Member:
    erp_id: int
    roster_name: str
    role: str


@dataclass(frozen=True)
class Roster:
    day: str      # one group letter per date of the month
    night: str
    groups: dict  # "A" -> (Member, ...)


# ---------------------------------------------------------------------------
# Rosters, month by month (from the signed Shift Duty Roster PDFs)
# ---------------------------------------------------------------------------

_GROUPS_DEC_2026 = {
    "A": (
        Member(553, "Mr. Waqas Haider", "Shift Supervisor"),
        Member(582, "Mr. Ossama", "Shift Engineer"),
        Member(584, "Mr. Zeeshan Shaikh", "Shift Engineer"),
        Member(699, "Mr. Azhar-ud-Din", "Technical Staff"),
    ),
    "B": (
        Member(564, "Mr. Adeel Zahid", "Shift Supervisor"),
        Member(588, "Mr. Daniyal Ali Shah", "Shift Engineer"),
        Member(613, "Mr. Zubair Khan", "Junior Executive"),
        Member(528, "Mr. Saddam Hussain", "Senior Technical Staff"),
    ),
    "C": (
        Member(542, "Mr. Maaz-ur-Rehman", "Shift Supervisor"),
        Member(585, "Mr. Huzaifa Hassan", "Shift Engineer"),
        Member(614, "Mr. Imran Saleh", "Junior Executive"),
        Member(762, "Mr. Ishtiaq", "Technical Staff"),
    ),
    "D": (
        Member(549, "Mr. Shahzad Memon", "Shift Supervisor"),
        Member(586, "Mr. Haseeb Khalil", "Shift Engineer"),
        Member(583, "Mr. Taha Suleman", "Shift Engineer"),
        Member(631, "Mr. Zohaib Ali", "Senior Technical Staff"),
    ),
}

ROSTERS = {
    #                 dates 1........10........20........30.
    (2026, 12): Roster(day="BBDDDDCCCCAAAABBBBDDDDCCCCAAAAB",
                       night="AAABBBBDDDDCCCCAAAABBBBDDDDCCCC",
                       groups=_GROUPS_DEC_2026),
}


def duties_on(day):
    """{"A": "Day" | "Night" | None, ...} for a date, or None when no roster
    covers its month."""
    roster = ROSTERS.get((day.year, day.month))
    if roster is None:
        return None
    on_day, on_night = roster.day[day.day - 1], roster.night[day.day - 1]
    return {g: DAY if g == on_day else NIGHT if g == on_night else None for g in GROUPS}


def shift_bounds(day, kind):
    """(start, end) datetimes of a duty that starts on `day`."""
    start_t, end_t = SHIFT_TIMES[kind]
    start = datetime.combine(day, start_t)
    end = datetime.combine(day + timedelta(days=1) if end_t <= start_t else day, end_t)
    return start, end


def match_punches(punches, start, end, used=()):
    """(check_in, check_out) for a shift from a sorted list of datetimes,
    skipping punches in `used`. A punch is never both."""
    free = [p for p in punches if p not in used]
    ins = [p for p in free if start - IN_BEFORE <= p < start + IN_AFTER]
    outs = [p for p in free if end - OUT_BEFORE <= p < end + OUT_AFTER]
    check_in = ins[0] if ins else None
    check_out = outs[-1] if outs else None
    if check_in is not None and check_out == check_in:
        check_out = None
    return check_in, check_out


def assess(check_in, check_out, start, end, now):
    """(late_in, early_out, missing_out) for a matched duty."""
    late = check_in is not None and check_in > start + LATE_GRACE
    early = check_out is not None and check_out < end
    missing = check_in is not None and check_out is None and now >= end + OUT_AFTER
    return late, early, missing


def _fmt(moment):
    return moment.strftime("%Y-%m-%d %H:%M:%S") if moment else None


def _hours(check_in, check_out):
    if check_in is None or check_out is None:
        return None
    return round((check_out - check_in).total_seconds() / 3600, 2)


def build_report(fromdate, todate, employees, punches, leaves, official, now):
    """The report rows and per-employee summary.

    employees: {erp_id: {"name", "designation", "section"}} from the employees table
    punches:   {erp_id: sorted [datetime, ...]}
    leaves / official: {erp_id: [(start_date, end_date, leave_type), ...]} (approved)
    """
    rows, unrostered = [], []
    used = {}  # erp_id -> set of punches already matched to a duty

    def covering(entries, erp_id, day):
        for start_d, end_d, label in entries.get(erp_id, ()):
            if start_d <= day <= end_d:
                return label or "Leave"
        return None

    def row_for(group, member, day, kind, rostered):
        info = employees.get(member.erp_id, {})
        start, end = shift_bounds(day, kind)
        mine = punches.get(member.erp_id, [])
        taken = used.setdefault(member.erp_id, set())
        check_in, check_out = match_punches(mine, start, end, taken)
        taken.update(p for p in (check_in, check_out) if p)
        late, early, missing = assess(check_in, check_out, start, end, now)

        if check_in or check_out:
            if rostered:
                status, status_type = "Present", "present"
            elif duties_on(day).get(group) is None:
                status, status_type = "Extra Duty (Rest Day)", "extra"
            else:
                status, status_type = "Off-Roster Duty", "extra"
        elif covering(leaves, member.erp_id, day):
            status = covering(leaves, member.erp_id, day)
            status_type = "pending" if status.startswith(PENDING) else "leave"
        elif covering(official, member.erp_id, day):
            status = covering(official, member.erp_id, day)
            status_type = "pending" if status.startswith(PENDING) else "official"
        elif now < start + LATE_GRACE:
            status, status_type = "Not yet reached", "future"
        else:
            status, status_type = "Absent", "absent"

        remarks = [label for flag, label in ((late, "Late In"), (early, "Early Out"),
                                             (missing, "No Check-Out")) if flag]
        if status_type in ("present", "extra") and check_in is None:
            remarks.append("No Check-In")
        return {
            "date": day.isoformat(),
            "weekday": day.strftime("%a"),
            "group": group,
            "duty": kind,
            "shift_start": _fmt(start),
            "shift_end": _fmt(end),
            "erp_id": member.erp_id,
            "name": info.get("name") or member.roster_name,
            "roster_name": member.roster_name,
            "role": member.role,
            "designation": info.get("designation") or "-",
            "checkin_time": _fmt(check_in),
            "checkout_time": _fmt(check_out),
            "worked_hours": _hours(check_in, check_out),
            "status": status,
            "status_type": status_type,
            "late_in": late,
            "early_out": early,
            "missing_checkout": missing,
            "remarks": ", ".join(remarks) if remarks else ("On Time" if check_in else "-"),
            "rostered": rostered,
        }

    days = [fromdate + timedelta(days=i) for i in range((todate - fromdate).days + 1)]
    # Rostered duties first, so their punches are claimed before rest-day
    # punches are looked at. Night duties of the day before the range are
    # matched too, so the 08:00 punch that ends one is not read as extra duty.
    look_back = fromdate - timedelta(days=1)
    for day in [look_back] + days:
        duties = duties_on(day)
        if duties is None:
            if day != look_back:
                unrostered.append(day.isoformat())
            continue
        roster = ROSTERS[(day.year, day.month)]
        for group in GROUPS:
            kind = duties[group]
            if kind is None or (day == look_back and kind != NIGHT):
                continue
            for member in roster.groups[group]:
                row = row_for(group, member, day, kind, True)
                if day != look_back:
                    rows.append(row)

    # Any punch left over is extra duty, on whichever shift it fits: either
    # shift on a rest day, the other shift on a duty day.
    for day in days:
        duties = duties_on(day)
        if duties is None:
            continue
        roster = ROSTERS[(day.year, day.month)]
        for group in GROUPS:
            kinds = [k for k in (DAY, NIGHT) if k != duties[group]]
            for member in roster.groups[group]:
                taken = used.get(member.erp_id, set())
                for kind in kinds:
                    start, end = shift_bounds(day, kind)
                    check_in, check_out = match_punches(punches.get(member.erp_id, []), start, end, taken)
                    # Count it only as a whole shift (in and out, or in while
                    # the shift is still on), so a lone 08:00 punch - the end
                    # of a night duty, e.g. one from a month with no roster
                    # entered - is not read as a day duty.
                    if check_in is not None and (check_out is not None or now < end + OUT_AFTER):
                        rows.append(row_for(group, member, day, kind, False))
                        break

    rows.sort(key=lambda r: (r["date"], r["duty"] != DAY, r["group"], not r["rostered"]))
    return rows, summarise(rows), unrostered


def summarise(rows):
    """One line per employee over the range."""
    people = {}
    for row in rows:
        entry = people.setdefault(row["erp_id"], {
            "erp_id": row["erp_id"], "name": row["name"], "group": row["group"],
            "role": row["role"], "designation": row["designation"],
            "rostered_duties": 0, "day_duties": 0, "night_duties": 0,
            "present": 0, "absent": 0, "leave": 0, "pending": 0, "official": 0, "future": 0,
            "late_in": 0, "early_out": 0, "missing_checkout": 0,
            "extra_duties": 0, "worked_hours": 0.0, "attendance_percentage": None,
        })
        if row["rostered"]:
            entry["rostered_duties"] += 1
            entry["day_duties" if row["duty"] == DAY else "night_duties"] += 1
            entry[row["status_type"]] += 1
        else:
            entry["extra_duties"] += 1
        entry["late_in"] += row["late_in"]
        entry["early_out"] += row["early_out"]
        entry["missing_checkout"] += row["missing_checkout"]
        entry["worked_hours"] += row["worked_hours"] or 0
    for entry in people.values():
        entry["worked_hours"] = round(entry["worked_hours"], 2)
        # Of the duties already due, less those on approved leave.
        expected = entry["present"] + entry["official"] + entry["absent"]
        if expected:
            entry["attendance_percentage"] = round(
                (entry["present"] + entry["official"]) * 100.0 / expected, 1)
    return sorted(people.values(), key=lambda e: (e["group"], e["name"]))


# ---------------------------------------------------------------------------
# Database and endpoint
# ---------------------------------------------------------------------------

def _members_in(fromdate, todate):
    """{erp_id: Member} for every roster that touches the range."""
    members = {}
    month = date(fromdate.year, fromdate.month, 1) - timedelta(days=1)  # the day before, too
    while month <= todate:
        roster = ROSTERS.get((month.year, month.month))
        if roster:
            for group in roster.groups.values():
                for member in group:
                    members[member.erp_id] = member
        month = (month.replace(day=1) + timedelta(days=32)).replace(day=1)
    return members


def _date(value):
    return value.date() if isinstance(value, datetime) else value


def _load(session, erp_ids, fromdate, todate):
    erp_ids = sorted(erp_ids)
    employees, punches = {}, {}
    if not erp_ids:
        return employees, punches, {}, {}

    for row in session.execute(text("""
        SELECT e.erp_id, MAX(e.name) AS name, MAX(d.title) AS designation, MAX(s.name) AS section
        FROM employees e
        LEFT JOIN designations d ON d.id = e.designation_id
        LEFT JOIN sections s ON s.id = e.section_id
        WHERE e.flag = 1 AND e.erp_id IN :ids
        GROUP BY e.erp_id
    """).bindparams(bindparam("ids", expanding=True)), {"ids": erp_ids}):
        employees[row.erp_id] = {"name": (row.name or "").strip(), "designation": row.designation,
                                 "section": row.section}

    # Every active device id of the employee; from the night before the range
    # to the morning after it.
    for row in session.execute(text("""
        SELECT e.erp_id, a.timestamp
        FROM employees e
        JOIN attendance a ON a.user_id = e.hris_id
        WHERE e.flag = 1 AND e.erp_id IN :ids
          AND a.timestamp >= :start AND a.timestamp < :end
        ORDER BY a.timestamp
    """).bindparams(bindparam("ids", expanding=True)), {
        "ids": erp_ids,
        "start": datetime.combine(fromdate - timedelta(days=1), time(12, 0)),
        "end": datetime.combine(todate + timedelta(days=2), time(0, 0)),
    }):
        stamps = punches.setdefault(row.erp_id, [])
        if not stamps or stamps[-1] != row.timestamp:
            stamps.append(row.timestamp)

    def approved(table):
        """Approved applications, then still-pending ones (not short leave)
        labelled "Leave Pending (<type>)"; rejected / cancelled are ignored."""
        found = {}
        for row in session.execute(text(f"""
            SELECT erp_id, leave_type, start_date, end_date, LOWER(status) AS status FROM {table}
            WHERE (LOWER(status) = 'approved'
                   OR (LOWER(status) = 'pending'
                       AND LOWER(LTRIM(RTRIM(ISNULL(leave_type, '')))) <> 'short leave'))
              AND erp_id IN :ids
              AND CAST(start_date AS DATE) <= :t AND CAST(end_date AS DATE) >= :f
            ORDER BY CASE WHEN LOWER(status) = 'approved' THEN 0 ELSE 1 END
        """).bindparams(bindparam("ids", expanding=True)), {
            "ids": erp_ids, "f": fromdate - timedelta(days=1), "t": todate,
        }):
            label = pending_label(row.leave_type) if row.status == "pending" else row.leave_type
            found.setdefault(row.erp_id, []).append(
                (_date(row.start_date), _date(row.end_date), label))
        return found

    return employees, punches, approved("leaves"), approved("official_work_leaves")


def _parse(value):
    try:
        return date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


@csrf_exempt
@require_POST
def jamshoro_shift_report(request):
    """Rostered duties of RCC(S) Jamshoro control room staff with their
    check-in / check-out against their shift times, and a per-employee summary."""
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)

    fromdate, todate = _parse(data.get("fromdate")), _parse(data.get("todate"))
    if not fromdate or not todate:
        return JsonResponse({"error": "Choose both a From and a To date."}, status=400)
    if fromdate > todate:
        return JsonResponse({"error": "The From date is after the To date."}, status=400)
    if (todate - fromdate).days + 1 > REPORT_MAX_DAYS:
        return JsonResponse({"error": f"Choose a range of at most {REPORT_MAX_DAYS} days."}, status=400)

    members = _members_in(fromdate, todate)
    if not members:
        return JsonResponse({"error": "No shift roster has been entered for these dates."}, status=404)

    session = SessionLocal()
    try:
        employees, punches, leaves, official = _load(session, members, fromdate, todate)
    finally:
        session.close()

    rows, summary, unrostered = build_report(
        fromdate, todate, employees, punches, leaves, official, datetime.now())
    return JsonResponse({
        "rows": rows,
        "summary": summary,
        "unrostered_dates": unrostered,
        "shift_times": {kind: {"start": s.strftime("%H:%M"), "end": e.strftime("%H:%M")}
                        for kind, (s, e) in SHIFT_TIMES.items()},
        "late_grace_minutes": 30,
    })
