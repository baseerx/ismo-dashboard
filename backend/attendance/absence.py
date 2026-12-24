"""Absence reports: the Detailed Absent Report (one row per section per day)
and the Frequent Absentees report (one row per employee over a date range).

Both are built on section_day_records (views.py), the same day rules as the
Section and Section Monthly reports, so every employee-day lands in exactly one
category, in this order of precedence:

    present > approved leave > approved official work > leave pending
    > public holiday > weekend > not yet reached > absent

"Leave Pending" is a day with no punch covered by a leave or official-work
application not yet approved (leave_cover.py). "Absent" therefore means a
working day with no punch and no approved or pending application: an
unexplained absence.

Attendance % = (present + official work) / (employees - on leave - leave
pending), over
working days only. People on approved leave were not expected in, and official
work is work. Weekends and public holidays have no percentage.
"""

import json
from datetime import date, datetime, timedelta

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from sqlalchemy import text

from db import SessionLocal
from jobs.permissions import _has_menu_right, identity_from_request

from .views import SECTION_REPORT_MAX_DAYS, section_day_records

FREQUENT_ABSENTEES_URI = "/attendance/frequent-absentees"


def _parse(value):
    try:
        return date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


def _range(data):
    """(fromdate, todate, None) or (None, None, JsonResponse) for a bad range."""
    fromdate, todate = _parse(data.get("fromdate")), _parse(data.get("todate"))
    if not fromdate or not todate:
        return None, None, JsonResponse({"error": "Choose both a From and a To date."}, status=400)
    if fromdate > todate:
        return None, None, JsonResponse({"error": "The From date is after the To date."}, status=400)
    if (todate - fromdate).days + 1 > SECTION_REPORT_MAX_DAYS:
        return None, None, JsonResponse(
            {"error": f"Choose a range of at most {SECTION_REPORT_MAX_DAYS} days."}, status=400
        )
    return fromdate, todate, None


def _calendar(session, fromdate, todate):
    """{"YYYY-MM-DD": ("weekend" | "holiday" | "future", label)} for every day
    of the range that is not an ordinary working day. Taken from the calendar,
    not from the punches, so a weekend somebody worked is still a weekend."""
    holidays = {
        row.holiday_date.isoformat() if hasattr(row.holiday_date, "isoformat") else str(row.holiday_date)[:10]: row.name
        for row in session.execute(
            text("""SELECT CAST(date AS DATE) AS holiday_date, MAX(name) AS name
                    FROM public_holidays WHERE date >= :f AND date <= :t
                    GROUP BY CAST(date AS DATE)"""),
            {"f": fromdate.isoformat(), "t": todate.isoformat()},
        )
    }
    today = date.today()
    days = {}
    current = fromdate
    while current <= todate:
        key = current.isoformat()
        if key in holidays:
            days[key] = ("holiday", holidays[key])
        elif current.weekday() in (5, 6):
            days[key] = ("weekend", "Weekend")
        elif current > today:
            days[key] = ("future", "Not yet reached")
        current += timedelta(days=1)
    return days


# "pending": no punch, but a leave / official-work application awaits approval.
_PRECEDENCE = {"present": 0, "leave": 1, "official": 2, "pending": 3, "holiday": 4, "weekend": 5,
               "future": 6, "absent": 7}


def _one_per_employee_day(days):
    """section_day_records gives one row per employee *record* per day, and a
    few employees have two active records (one per attendance-device id). Merge
    them so each employee counts once a day: the day takes the strongest
    status across the records, and a punch on either record counts."""
    merged = {}
    for day in days:
        key = (day["erp_id"], day["date"])
        kept = merged.get(key)
        if kept is None:
            merged[key] = dict(day)
            continue
        if _PRECEDENCE.get(day["flag_type"], 9) < _PRECEDENCE.get(kept["flag_type"], 9):
            for field in ("flag", "flag_type", "late_status", "section", "name",
                          "designation", "grade"):
                kept[field] = day[field]
        for field in ("checkin_time", "checkout_time"):
            if kept[field] == "-" and day[field] != "-":
                kept[field] = day[field]
    return list(merged.values())


def _percent(attended, expected):
    return round(attended * 100.0 / expected, 1) if expected > 0 else None


def _body(request):
    try:
        return json.loads(request.body or b"{}"), None
    except ValueError:
        return None, JsonResponse({"error": "Invalid JSON body"}, status=400)


@csrf_exempt
@require_POST
def detailed_absent_report(request):
    """One row per section per day: how many employees were present, on leave,
    on official work and absent, and the section's attendance %."""
    data, problem = _body(request)
    if problem:
        return problem
    fromdate, todate, problem = _range(data)
    if problem:
        return problem

    session = SessionLocal()
    try:
        days = _one_per_employee_day(section_day_records(
            session, {"fromdate": fromdate.isoformat(), "todate": todate.isoformat()}, ""
        ))
        calendar = _calendar(session, fromdate, todate)
    finally:
        session.close()

    groups = {}
    for day in days:
        key = (day["date"], day["section"] or "-")
        day_type, label = calendar.get(day["date"], ("working", None))
        row = groups.setdefault(key, {
            "date": day["date"],
            "section": day["section"] or "-",
            "day_type": day_type,
            "holiday_name": label if day_type == "holiday" else None,
            "total_employees": 0,
            "total_present": 0,
            "total_leave": 0,
            "total_official_work": 0,
            "total_pending": 0,
            "total_absent": 0,
        })
        row["total_employees"] += 1
        kind = day["flag_type"]
        if kind == "present":
            row["total_present"] += 1
        elif kind == "leave":
            row["total_leave"] += 1
        elif kind == "official":
            row["total_official_work"] += 1
        elif kind == "pending":
            row["total_pending"] += 1
        elif kind == "absent":
            row["total_absent"] += 1

    records = []
    for row in groups.values():
        working = row["day_type"] == "working"
        # Leave Pending is not absent; like leave it is left out of the base.
        expected = row["total_employees"] - row["total_leave"] - row["total_pending"]
        attended = row["total_present"] + row["total_official_work"]
        row["expected"] = expected if working else None
        row["attendance_percentage"] = _percent(attended, expected) if working else None
        row["status"] = (
            f"Present: {row['total_present']}, Leave: {row['total_leave']}, "
            f"Official Work: {row['total_official_work']}, Leave Pending: {row['total_pending']}, "
            f"Absent: {row['total_absent']}"
        )
        records.append(row)
    records.sort(key=lambda r: (r["date"], r["section"]))
    return JsonResponse(records, safe=False)


def _longest_streak(day_kinds):
    """Longest run of absences in a row, counting working days only: weekends,
    holidays and approved leave between two absences do not break the run, a
    day present or on official work does."""
    best = run = 0
    for kind in day_kinds:
        if kind == "absent":
            run += 1
            best = max(best, run)
        elif kind in ("present", "official"):
            run = 0
    return best


def _biometric_registered(session):
    """ERP IDs of active employees registered on a biometric device.

    There is no list of device enrolments, so registration is read from the
    punch log: an employee counts as registered once any device has recorded
    a punch (at any time) against one of their biometric IDs (hris_id).
    Someone added in HRIS but never enrolled on a device has no punch at all."""
    return {
        row.erp_id
        for row in session.execute(text("""
            SELECT DISTINCT e.erp_id
            FROM employees e
            WHERE e.flag = 1
                AND EXISTS (SELECT 1 FROM attendance a WHERE a.user_id = e.hris_id)
        """))
    }


@csrf_exempt
@require_POST
def frequent_absentees(request):
    """One row per employee with unexplained absences in the range, most absent
    first, for HR to see who is not marking attendance."""
    identity, refusal = identity_from_request(request)
    if refusal:
        return JsonResponse({"error": refusal}, status=401)
    if not (identity.get("is_superuser")
            or _has_menu_right(identity.get("user_id"), FREQUENT_ABSENTEES_URI)):
        return JsonResponse({"error": "You do not have access to this report."}, status=403)

    data, problem = _body(request)
    if problem:
        return problem
    fromdate, todate, problem = _range(data)
    if problem:
        return problem

    # Today is still under way: someone who has not punched yet is not absent,
    # and a check-in without its check-out is normal until the evening.
    yesterday = date.today() - timedelta(days=1)
    counted_to = min(todate, yesterday)
    if counted_to < fromdate:
        return JsonResponse(
            {"error": "Choose a range that ends before today; today is not counted until it is over."},
            status=400,
        )

    try:
        min_absent = max(0, int(data.get("min_absent", 1)))
    except (TypeError, ValueError):
        min_absent = 1
    section = str(data.get("section") or "").strip()
    params = {"fromdate": fromdate.isoformat(), "todate": counted_to.isoformat()}
    section_filter = ""
    if section and section.lower() != "all":
        try:
            params["section_id"] = int(section)
        except ValueError:
            return JsonResponse({"error": "Unknown section."}, status=400)
        section_filter = "AND e.section_id = :section_id"
    biometric = str(data.get("biometric") or "all").strip().lower()
    if biometric not in ("all", "registered", "unregistered"):
        return JsonResponse({"error": "Unknown biometric registration filter."}, status=400)

    session = SessionLocal()
    try:
        days = _one_per_employee_day(section_day_records(session, params, section_filter))
        calendar = _calendar(session, fromdate, counted_to)
        registered = _biometric_registered(session)
    finally:
        session.close()
    days.sort(key=lambda d: (d["erp_id"], d["date"]))
    working_days = (counted_to - fromdate).days + 1 - len(calendar)

    people = {}
    for day in days:
        person = people.setdefault(day["erp_id"], {
            "erp_id": day["erp_id"],
            "name": day["name"],
            "designation": day["designation"] or "-",
            "grade": day["grade"] or "-",
            "section": day["section"] or "-",
            "kinds": [],
            "working_days": 0,
            "present_days": 0,
            "leave_days": 0,
            "official_days": 0,
            "pending_days": 0,
            "absent_days": 0,
            "missing_checkin": 0,
            "missing_checkout": 0,
            "late_days": 0,
            "off_days_worked": 0,
            "absent_around_weekend": 0,
            "absent_dates": [],
            "last_attendance": None,
        })
        kind = day["flag_type"]
        person["kinds"].append(kind)
        punched_in = day["checkin_time"] != "-"
        punched_out = day["checkout_time"] != "-"
        if punched_in or punched_out:
            person["last_attendance"] = day["date"]
        if day["date"] in calendar:
            # A weekend or public holiday: not a working day, whatever was punched.
            if punched_in or punched_out:
                person["off_days_worked"] += 1
            continue
        person["working_days"] += 1
        if kind == "present":
            person["present_days"] += 1
            if not punched_in:
                person["missing_checkin"] += 1
            if not punched_out:
                person["missing_checkout"] += 1
            if day["late_status"] == "Late":
                person["late_days"] += 1
        elif kind == "leave":
            person["leave_days"] += 1
        elif kind == "official":
            person["official_days"] += 1
        elif kind == "pending":
            person["pending_days"] += 1
        elif kind == "absent":
            person["absent_days"] += 1
            person["absent_dates"].append(day["date"])
            # Monday or Friday: an absence that stretches the weekend.
            if datetime.strptime(day["date"], "%Y-%m-%d").weekday() in (0, 4):
                person["absent_around_weekend"] += 1

    rows = []
    biometric_counts = {"registered": 0, "unregistered": 0}
    for person in people.values():
        person["biometric_registered"] = person["erp_id"] in registered
        biometric_counts["registered" if person["biometric_registered"] else "unregistered"] += 1
        if person["absent_days"] < max(min_absent, 1):
            continue
        if biometric != "all" and person["biometric_registered"] != (biometric == "registered"):
            continue
        kinds = person.pop("kinds")
        expected = person["working_days"] - person["leave_days"] - person["pending_days"]
        attended = person["present_days"] + person["official_days"]
        person["longest_absent_streak"] = _longest_streak(kinds)
        person["absence_percentage"] = _percent(person["absent_days"], expected) or 0.0
        person["attendance_percentage"] = _percent(attended, expected)
        rows.append(person)
    rows.sort(key=lambda r: (-r["absent_days"], -r["longest_absent_streak"], r["section"], r["name"]))

    return JsonResponse({
        "fromdate": fromdate.isoformat(),
        "counted_to": counted_to.isoformat(),
        "working_days": working_days,
        "employees_checked": len(people),
        "biometric_counts": biometric_counts,
        "rows": rows,
    })
