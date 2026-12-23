"""Team Level Attendance Report: a section head's view of their own team.

Who sees whom
-------------
The team is worked out from the sign-in token, never from the request body,
so nobody can read another section by sending a different ERP ID:

  - the viewer must have been granted /attendance/team-level in Assign Rights
    (administrators always may);
  - the team is the viewer's own section: every active employee in it whose
    grade is the viewer's or below, plus the section's internees (unless the
    viewer is an internee);
  - an administrator may pick any section, and then sees all of it.

What it shows
-------------
For the date range, built on section_day_records (the same day rules as the
Section and Monthly reports: present > leave > official work > holiday >
weekend > not yet reached > absent):

  team       headline figures: size, today's status counts, the team's
             attendance %, average check-in / check-out and hours worked;
  employees  one row each: main details (designation, grade, sub-section,
             location, position), days present / absent / on leave / on
             official work, late ins and early outs, number of check-ins and
             check-outs, average check-in and check-out time, total hours
             worked and average hours a day, attendance %, and today's status;
  days       every employee-day, for the drill-down.

Leave pending: a day that would be Absent but falls inside a leave or
official-work application that is still pending (applied, not yet approved
or rejected) is shown as "Leave Pending" instead, with the applied type. It
is not counted as absent and, like leave, is left out of the attendance %.
A pending short leave covers only some hours, so it does not count.

System Operation only: shift employees (NCC and RCC(S) Jamshoro) are read
against their shift roster instead of office hours (team_shifts.py): duties
count as present / absent, rest days are left out of the attendance %, and
they are left out of the team's average check-in / check-out / hours.

Hours worked on a day = last check-out - first check-in, counted on days with
both punches at least a minute apart and no full day of approved leave (the
same days the average check-in / check-out are taken over).
Attendance % = (present + official work) / (present + official work + absent):
days on leave, weekends, holidays and days not yet reached are left out.
"""

import json
from collections import Counter
from datetime import date, datetime, timedelta

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from sqlalchemy import text

from db import SessionLocal
from jobs.permissions import _has_menu_right, identity_from_request

from .absence import _one_per_employee_day
from .team_shifts import SYSTEM_OPERATION, apply_shift_roster
from .views import (
    SECTION_REPORT_MAX_DAYS,
    _average_seconds,
    _clock,
    _counts_for_average,
    _grade_rank,
    exempt_short_leave,
    section_day_records,
)

TEAM_LEVEL_URI = "/attendance/team-level"
INTERNEE = "Internee"
FMT = "%Y-%m-%d %H:%M:%S"
PENDING = "Leave Pending"


def _parse(value):
    try:
        return date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


def _hours(seconds):
    """Seconds as "H:MM" (hours may pass 24), or "-" for None."""
    if seconds is None:
        return "-"
    minutes = int(round(seconds / 60))
    return f"{minutes // 60}:{minutes % 60:02d}"


def _percent(part, whole):
    return round(part * 100.0 / whole, 1) if whole else None


def _worked_seconds(record):
    """Seconds between the day's first check-in and last check-out, on a day
    that counts towards the averages; None otherwise."""
    if record.get("on_leave") or not _counts_for_average(record["checkin_time"], record["checkout_time"]):
        return None
    start = datetime.strptime(record["checkin_time"], FMT)
    finish = datetime.strptime(record["checkout_time"], FMT)
    return (finish - start).total_seconds()


def pending_applications(session, section_id, fromdate, todate):
    """{(erp_id, "YYYY-MM-DD"): applied type} for every day of the range
    covered by a still-pending leave (not a short leave) or official-work
    application of an active employee in the section."""
    rows = session.execute(text("""
        SELECT erp_id, leave_type, CAST(start_date AS DATE) AS start_date,
               CAST(end_date AS DATE) AS end_date
        FROM leaves
        WHERE status = 'pending'
            AND LOWER(LTRIM(RTRIM(ISNULL(leave_type, '')))) <> 'short leave'
            AND end_date >= :fromdate AND start_date <= :todate
            AND erp_id IN (SELECT erp_id FROM employees WHERE flag = 1 AND section_id = :section_id)
        UNION ALL
        SELECT erp_id, leave_type, CAST(start_date AS DATE), CAST(end_date AS DATE)
        FROM official_work_leaves
        WHERE status = 'pending'
            AND end_date >= :fromdate AND start_date <= :todate
            AND erp_id IN (SELECT erp_id FROM employees WHERE flag = 1 AND section_id = :section_id)
    """), {"section_id": section_id, "fromdate": fromdate, "todate": todate}).fetchall()

    pending = {}
    for row in rows:
        start, end = max(row.start_date, fromdate), min(row.end_date, todate)
        label = (row.leave_type or "").strip() or "Leave"
        while start <= end:
            pending.setdefault((row.erp_id, start.isoformat()), label)
            start += timedelta(days=1)
    return pending


def mark_pending(records, pending):
    """Turn each Absent day covered by a pending application into Leave
    Pending (in place); every other day is left as it is."""
    for record in records:
        applied = pending.get((record["erp_id"], record["date"]))
        if record["flag_type"] == "absent" and applied:
            record["flag"] = f"{PENDING} ({applied})"
            record["flag_type"] = "pending"
            record["pending_leave"] = applied
    return records


def summarise_employee(days):
    """The figures for one employee from their day records (in date order)."""
    kinds = Counter(day["flag_type"] for day in days)
    leave_types = Counter(day["flag"] for day in days if day["flag_type"] == "leave")
    checkins = [d for d in days if d["checkin_time"] != "-"]
    checkouts = [d for d in days if d["checkout_time"] != "-"]

    avg_in, avg_out, worked = [], [], []
    for day in days:
        seconds = _worked_seconds(day)
        if seconds is None:
            continue
        worked.append(seconds)
        if day.get("shift_day"):
            # Shift times are not office hours: hours count, the averages don't.
            continue
        # An approved short leave counts only its own hours as exempt.
        checkin, checkout = exempt_short_leave(
            day["checkin_time"], day["checkout_time"],
            day.get("short_leave_start"), day.get("short_leave_end"),
        )
        avg_in.append(checkin)
        avg_out.append(checkout)

    total = sum(worked) if worked else None
    mean_in, mean_out = _average_seconds(avg_in), _average_seconds(avg_out)
    attended = kinds["present"] + kinds["official"]
    present_days = [d for d in days if d["flag_type"] == "present"]
    return {
        "present": kinds["present"],
        "absent": kinds["absent"],
        "leave": kinds["leave"],
        "pending": kinds["pending"],
        "official": kinds["official"],
        "holiday": kinds["holiday"],
        "weekend": kinds["weekend"],
        "rest": kinds["rest"],
        "leave_breakdown": dict(leave_types),
        "pending_breakdown": dict(Counter(d["pending_leave"] for d in days if d["flag_type"] == "pending")),
        "short_leaves": sum(1 for d in days if d.get("short_leave")),
        "late_in": sum(1 for d in days if d["late_status"] == "Late"),
        "early_out": sum(1 for d in days if d["early_status"] == "Early"),
        "missing_checkout": sum(1 for d in present_days if d["checkout_time"] == "-"),
        "checkin_count": len(checkins),
        "checkout_count": len(checkouts),
        "first_checkin": min((d["checkin_time"][11:] for d in checkins), default="-"),
        "last_checkout": max((d["checkout_time"][11:] for d in checkouts), default="-"),
        "hours_days": len(worked),
        "avg_checkin": _clock(mean_in),
        "avg_checkout": _clock(mean_out),
        "total_hours": _hours(total),
        "total_hours_value": round(total / 3600, 2) if total is not None else 0,
        "avg_hours": _hours(total / len(worked)) if worked else "-",
        "avg_hours_value": round(total / len(worked) / 3600, 2) if worked else None,
        "attendance_percentage": _percent(attended, attended + kinds["absent"]),
    }


def _team_figures(employees, today_status):
    """Headline numbers for the whole team."""
    all_in, all_out, worked_total, worked_days = [], [], 0.0, 0
    present = absent = official = pending = 0
    for employee in employees:
        for day in employee["days"]:
            # Shift employees are left out of the office-hours averages.
            seconds = None if day.get("shift_day") else _worked_seconds(day)
            if seconds is None:
                continue
            worked_total += seconds
            worked_days += 1
            checkin, checkout = exempt_short_leave(
                day["checkin_time"], day["checkout_time"],
                day.get("short_leave_start"), day.get("short_leave_end"),
            )
            all_in.append(checkin)
            all_out.append(checkout)
        present += employee["present"]
        absent += employee["absent"]
        official += employee["official"]
        pending += employee["pending"]

    today = Counter(today_status.values())
    return {
        "members": len(employees),
        "shift_members": sum(1 for e in employees if e.get("shift")),
        "today": {
            "present": today["present"],
            "absent": today["absent"],
            "leave": today["leave"],
            "pending": today["pending"],
            "official": today["official"],
            "off": today["holiday"] + today["weekend"] + today["rest"],
            "late": sum(1 for e in employees if e["today"] and e["today"]["late_status"] == "Late"),
        },
        "present_days": present,
        "absent_days": absent,
        "official_days": official,
        "pending_days": pending,
        "late_in": sum(e["late_in"] for e in employees),
        "early_out": sum(e["early_out"] for e in employees),
        "avg_checkin": _clock(_average_seconds(all_in)),
        "avg_checkout": _clock(_average_seconds(all_out)),
        "total_hours": _hours(worked_total if worked_days else None),
        "avg_hours": _hours(worked_total / worked_days) if worked_days else "-",
        "attendance_percentage": _percent(present + official, present + official + absent),
    }


def _viewer(session, erp_id):
    return session.execute(text("""
        SELECT TOP 1 e.erp_id, e.name, e.section_id, e.grade_id, s.name AS section, g.name AS grade
        FROM employees e
        LEFT JOIN sections s ON s.id = e.section_id
        LEFT JOIN grades g ON g.id = e.grade_id
        WHERE e.erp_id = :erp_id AND e.flag = 1
    """), {"erp_id": erp_id}).first()


def _profiles(session, section_id):
    """Main details of every active employee in the section, by ERP ID."""
    return {
        row.erp_id: {
            "sub_section": row.sub_section or "-",
            "location": row.location or "-",
            "position": (row.position or "").strip() or "-",
            "gender": (row.gender or "").strip() or "-",
        }
        for row in session.execute(text("""
            SELECT e.erp_id, MAX(ss.sub_section_name) AS sub_section, MAX(l.name) AS location,
                   MAX(e.position) AS position, MAX(e.gender) AS gender
            FROM employees e
            LEFT JOIN sub_sections ss ON ss.id = e.sub_section_id
            LEFT JOIN locations l ON l.id = e.location_id
            WHERE e.flag = 1 AND e.section_id = :section_id
            GROUP BY e.erp_id
        """), {"section_id": section_id})
    }


def build_team(day_records, today_records, profiles):
    """Employees (most senior first) with their figures, days and today's status."""
    by_employee = {}
    for record in _one_per_employee_day(day_records):
        by_employee.setdefault(record["erp_id"], []).append(record)
    today = {r["erp_id"]: r for r in _one_per_employee_day(today_records)}

    employees = []
    for erp_id, days in by_employee.items():
        days.sort(key=lambda d: d["date"])
        first = days[0]
        now = today.get(erp_id)
        employees.append({
            "erp_id": erp_id,
            "name": (first["name"] or "").strip(),
            "designation": first["designation"] or "-",
            "grade": first["grade"] or "-",
            "section": first["section"] or "-",
            "shift": first.get("shift"),
            **profiles.get(erp_id, {"sub_section": "-", "location": "-", "position": "-", "gender": "-"}),
            **summarise_employee(days),
            "today": None if now is None else {
                "flag": now["flag"],
                "flag_type": now["flag_type"],
                "checkin_time": now["checkin_time"],
                "checkout_time": now["checkout_time"],
                "late_status": now["late_status"],
            },
            "days": [{
                "date": d["date"],
                "checkin_time": d["checkin_time"],
                "checkout_time": d["checkout_time"],
                "worked_hours": d["worked_hours"],
                "late_status": d["late_status"],
                "early_status": d["early_status"],
                "flag": d["flag"],
                "flag_type": d["flag_type"],
                "short_leave": d.get("short_leave"),
                "pending_leave": d.get("pending_leave"),
                "shift_day": bool(d.get("shift_day")),
                "on_leave": d.get("on_leave"),
                "short_leave_start": d.get("short_leave_start"),
                "short_leave_end": d.get("short_leave_end"),
            } for d in days],
        })
    # Most senior first, G-11 down to G-01, internees last; then by name.
    employees.sort(key=lambda e: (-_grade_rank(e["grade"]), e["name"]))
    today_status = {e["erp_id"]: e["today"]["flag_type"] for e in employees if e["today"]}
    return employees, _team_figures(employees, today_status)


@csrf_exempt
@require_POST
def team_level_report(request):
    identity, refusal = identity_from_request(request)
    if refusal:
        return JsonResponse({"error": refusal}, status=401)
    is_admin = bool(identity.get("is_superuser"))
    if not is_admin and not _has_menu_right(identity.get("user_id"), TEAM_LEVEL_URI):
        return JsonResponse({"error": "The Team Level report has not been assigned to you."}, status=403)

    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)
    fromdate, todate = _parse(data.get("fromdate")), _parse(data.get("todate"))
    if not fromdate or not todate:
        return JsonResponse({"error": "Choose both a From and a To date."}, status=400)
    if fromdate > todate:
        return JsonResponse({"error": "The From date is after the To date."}, status=400)
    if (todate - fromdate).days + 1 > SECTION_REPORT_MAX_DAYS:
        return JsonResponse({"error": f"Choose a range of at most {SECTION_REPORT_MAX_DAYS} days."}, status=400)

    session = SessionLocal()
    try:
        viewer = _viewer(session, identity.get("erpid"))
        requested = data.get("section_id")
        if is_admin and requested not in (None, ""):
            try:
                section_id = int(requested)
            except (TypeError, ValueError):
                return JsonResponse({"error": "Unknown section."}, status=400)
            section_filter = "AND e.section_id = :section_id"
            params = {"section_id": section_id}
            section_name = session.execute(
                text("SELECT name FROM sections WHERE id = :id"), {"id": section_id}).scalar()
            scope = "whole section"
        elif viewer is None or viewer.section_id is None:
            return JsonResponse(
                {"error": "Your account is not linked to an active employee in a section."}, status=404)
        else:
            section_id = viewer.section_id
            section_name = viewer.section
            params = {"section_id": section_id, "grade_id": viewer.grade_id, "internee": INTERNEE}
            if viewer.grade == INTERNEE:
                section_filter = "AND e.section_id = :section_id AND e.grade_id <= :grade_id"
            else:
                section_filter = """AND e.section_id = :section_id
                    AND (e.grade_id <= :grade_id
                         OR e.grade_id IN (SELECT id FROM grades WHERE name = :internee))"""
            scope = f"{viewer.grade} and below"

        days = section_day_records(session, {**params, "fromdate": fromdate, "todate": todate}, section_filter)
        today = date.today()
        today_days = section_day_records(session, {**params, "fromdate": today, "todate": today}, section_filter)
        if (section_name or "").strip() == SYSTEM_OPERATION:
            now = datetime.now()
            apply_shift_roster(session, days, fromdate, todate, now)
            apply_shift_roster(session, today_days, today, today, now)
        pending = pending_applications(session, section_id, min(fromdate, today), max(todate, today))
        mark_pending(days, pending)
        mark_pending(today_days, pending)
        profiles = _profiles(session, section_id)
    finally:
        session.close()

    employees, team = build_team(days, today_days, profiles)
    return JsonResponse({
        "section": section_name or "-",
        "scope": scope,
        "viewer": viewer.name.strip() if viewer is not None and viewer.name else None,
        "is_admin": is_admin,
        "fromdate": fromdate.isoformat(),
        "todate": todate.isoformat(),
        "today": today.isoformat(),
        "team": team,
        "employees": employees,
    })
