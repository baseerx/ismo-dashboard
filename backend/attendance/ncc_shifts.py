"""NCC Attendance: the shift staff of NCC (System Operation, ISMO Islamabad)
measured against the Revised Shift Schedule of NCC instead of office hours.

Source: Office Order /DPC dated 29-06-2026 (System Operation), "Shift Schedule
for attendance record". It splits the staff into four shifts, A, B, C and D.
Every date has one shift on Morning, one on Evening, one on Night and one at
Rest, in blocks of four days:

    Morning  07:00 to 14:00
    Evening  14:00 to 21:00
    Night    21:00 the evening before to 07:00 on the date

(The order gives no times; these are the times the NCC staff punch at.) A
Night on the schedule is dated by the morning it ends: the shift rostered for
Nights on 5-8 December comes in at 21:00 on 4, 5, 6 and 7 December, which is
what the December punches show for every shift.

Adding dates: copy each shift's letters (M, E, N or R, one per date) from the
schedule into ROSTERS below. Each member is keyed by ERP ID, so names and
designations come from the employees table; `role` is the designation printed
on the order (Supervisory Shift Engineer, Shift Engineer, ...).

How punches are matched to a duty
---------------------------------
As in the Jamshoro report, the punch status is ignored and punches are paired
by time around the shift:
    check-in  = the earliest punch from 2 h before to 4 h after the start,
    check-out = the latest punch from 4 h before to 3 h after the end,
so a Night duty on 3 December reads punches from 2 Dec 19:00 to 3 Dec 10:00.

    Late In      check-in after start + 30 min
    Early Out    check-out before the shift end
    No Check-Out checked in, but no punch near the end once the shift is over

A rostered duty with no punch is, in order: on approved leave, on approved
official work, not yet reached, else Absent. Public holidays do not excuse a
duty: NCC works every day.

Punches no rostered duty used, that make a whole shift, are reported as extra
duty: "Extra Duty (Rest Day)" on a rest day, "Off-Roster Duty" on another
shift of a day the employee was rostered for (e.g. a double shift).
"""

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from sqlalchemy import bindparam, text

from db import SessionLocal
from jobs.permissions import _has_menu_right, identity_from_request

from .jamshoro_shifts import _date, _fmt, _hours, _parse

PAGE_URI = "/attendance/ncc-attendance"
REPORT_MAX_DAYS = 62

MORNING, EVENING, NIGHT = "Morning", "Evening", "Night"
CODES = {"M": MORNING, "E": EVENING, "N": NIGHT, "R": None}
SHIFT_TIMES = {
    MORNING: (time(7, 0), time(14, 0)),
    EVENING: (time(14, 0), time(21, 0)),
    NIGHT: (time(21, 0), time(7, 0)),   # from the evening before, to the date's morning
}
KINDS = (MORNING, EVENING, NIGHT)
LATE_GRACE = timedelta(minutes=30, seconds=59)
IN_BEFORE, IN_AFTER = timedelta(hours=2), timedelta(hours=4)
OUT_BEFORE, OUT_AFTER = timedelta(hours=4), timedelta(hours=3)

GROUPS = ("A", "B", "C", "D")

SSE = "Supervisory Shift Engineer"
SE = "Shift Engineer"
JE = "Junior Executive"
DEO = "Data Entry Operator"


@dataclass(frozen=True)
class Member:
    erp_id: int
    roster_name: str
    role: str


# ---------------------------------------------------------------------------
# Shift members, route and driver (Office Order /DPC dated 29-06-2026)
# ---------------------------------------------------------------------------

MEMBERS = {
    "A": (
        Member(481, "Mr. Irfanullah", SSE),
        Member(522, "Mr. Asad Khokhar", SSE),
        Member(550, "Mr. Awais", SE),
        Member(552, "Mr. Farhan Sadiq", SE),
        Member(547, "Mr. Muhammad Shahid", SE),
        Member(578, "Mr. Mustafa Mobeen", SE),
        Member(1013, "Mr. Muhammad Ali", JE),
        Member(643, "Mr. Raees Shehzad", f"{DEO} (SSO-I)"),
        Member(632, "Mr. Nasir Mehmood", f"{DEO} (SSO-II)"),
    ),
    "B": (
        Member(483, "Mr. Junaid Ahmad", SSE),
        Member(590, "Hassan Ayaaz", SE),
        Member(574, "Mr. Ehtesham", SE),
        Member(551, "Mr. Farhan Mubarak", SE),
        Member(566, "Mr. M. Faizan Qureshi", SE),
        Member(987, "Mr. Muhammad Usman", JE),
        Member(1000, "Mr. Aneel Kumar", JE),
        Member(646, "Mr. Sadaqat", f"{DEO} (SSO-I)"),
        Member(675, "Mr. Qasim Shahzad", f"{DEO} (SSA)"),
    ),
    "C": (
        Member(501, "Mr. Syed Mustafa Shah", SSE),
        Member(502, "Mr. Zain-ul Abideen", SSE),
        Member(592, "Mr. Fazl Ullah", SE),
        Member(572, "Mr. Zakria Ramzan", SE),
        Member(573, "Mr. Laeeque", SE),
        Member(563, "Mr. Muhammad Saqib", SE),
        Member(1027, "Mr. Manoo Thakur", JE),
        Member(1009, "Mr. Husnain", JE),
        Member(610, "Mr. Safdar Shah", f"{DEO} (SSO-II)"),
        Member(648, "Mr. Ghulam Mustafa", f"{DEO} (SSO-II)"),
    ),
    "D": (
        Member(499, "Mr. Muhammad Farooq", SSE),
        Member(506, "Mr. Hanif Jan", SSE),
        Member(575, "Mr. Muhammad Adil", SE),
        Member(580, "Mr. Mirza Shoaib", SE),
        Member(595, "Mr. Muhammad Ishfaq", SE),
        Member(1005, "Mr. Nouman", JE),
        Member(996, "Mr. Abdul Haseeb", JE),
        Member(640, "Mr. Musadiq", f"{DEO} (SSO-II)"),
        Member(647, "Mr. Feroz Shah", f"{DEO} (SSO-II)"),
    ),
}

TRANSPORT = {
    "A": {"route": "DHA-Chowk, Gulzar-e-Quaid, Ghori Town, Gulberg Green, Sohan Garden, "
                   "NPCC Colony & Back Office", "driver": "Hamid (0333-9544032)"},
    "B": {"route": "Bakramandi, Fouji Tower, Gulzar-e-Quaid, Koral, NPCC Colony & Back Office",
          "driver": "Sajjad (0300-5649115)"},
    "C": {"route": "Pirwadhai, Golra, G-13, NPCC Colony & Back Office",
          "driver": "Mudasir (0336-9059270)"},
    "D": {"route": "G-14, G-11, NPCC Colony & Back Office", "driver": "Farooq (0346-5775519)"},
}

# One letter per date from the 1st: M(orning), E(vening), N(ight), R(est).
# A month may stop early: dates past its strings have no roster yet.
ROSTERS = {
    #           dates 1........10........20........30.
    (2026, 12): {"A": "RRRREEEEMMMMNNNNRRRREEEEMMMMNNN",
                 "B": "EEEEMMMMNNNNRRRREEEEMMMMNNNNRRR",
                 "C": "MMMMNNNNRRRREEEEMMMMNNNNRRRREEE",
                 "D": "NNNNRRRREEEEMMMMNNNNRRRREEEEMMM"},
    (2027, 1): {"A": "NRRRREEEEMMMMNNNNR",
                "B": "REEEEMMMMNNNNRRRRE",
                "C": "EMMMMNNNNRRRREEEEM",
                "D": "MNNNNRRRREEEEMMMMN"},
}


def duties_on(day):
    """{"A": "Morning" | "Evening" | "Night" | None, ...} for a date, or None
    when no roster covers it."""
    month = ROSTERS.get((day.year, day.month))
    if month is None or day.day > len(month["A"]):
        return None
    return {g: CODES[month[g][day.day - 1]] for g in GROUPS}


def shift_bounds(day, kind):
    """(start, end) datetimes of a duty dated `day`. A Night runs from 21:00
    the evening before to 07:00 on `day`."""
    start_t, end_t = SHIFT_TIMES[kind]
    end = datetime.combine(day, end_t)
    start = datetime.combine(day - timedelta(days=1) if end_t <= start_t else day, start_t)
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


def build_report(fromdate, todate, employees, punches, leaves, official, now):
    """The duty rows, per-employee summary and dates without a roster.

    employees: {erp_id: {"name", "designation"}} from the employees table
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
        taken = used.setdefault(member.erp_id, set())
        check_in, check_out = match_punches(punches.get(member.erp_id, []), start, end, taken)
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
            status, status_type = covering(leaves, member.erp_id, day), "leave"
        elif covering(official, member.erp_id, day):
            status, status_type = covering(official, member.erp_id, day), "official"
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
    # Rostered duties first, so their punches are claimed before extra duty is
    # looked for. The Night dated the day after the range is matched too, so
    # the 21:00 punch that starts it on the last day is not read as extra duty.
    look_ahead = todate + timedelta(days=1)
    for day in days + [look_ahead]:
        duties = duties_on(day)
        if duties is None:
            if day != look_ahead:
                unrostered.append(day.isoformat())
            continue
        for group in GROUPS:
            kind = duties[group]
            if kind is None or (day == look_ahead and kind != NIGHT):
                continue
            for member in MEMBERS[group]:
                row = row_for(group, member, day, kind, True)
                if day != look_ahead:
                    rows.append(row)

    # Any punch left over that makes a whole shift is extra duty.
    for day in days:
        duties = duties_on(day)
        if duties is None:
            continue
        for group in GROUPS:
            kinds = [k for k in KINDS if k != duties[group]]
            for member in MEMBERS[group]:
                taken = used.get(member.erp_id, set())
                for kind in kinds:
                    start, end = shift_bounds(day, kind)
                    check_in, check_out = match_punches(punches.get(member.erp_id, []), start, end, taken)
                    if check_in is not None and (check_out is not None or now < end + OUT_AFTER):
                        rows.append(row_for(group, member, day, kind, False))

    order = {k: i for i, k in enumerate(KINDS)}
    rows.sort(key=lambda r: (r["date"], order[r["duty"]], r["group"], not r["rostered"]))
    return rows, summarise(rows), unrostered


def summarise(rows):
    """One line per employee over the range."""
    people = {}
    for row in rows:
        entry = people.setdefault(row["erp_id"], {
            "erp_id": row["erp_id"], "name": row["name"], "group": row["group"],
            "role": row["role"], "designation": row["designation"],
            "rostered_duties": 0, "morning_duties": 0, "evening_duties": 0, "night_duties": 0,
            "present": 0, "absent": 0, "leave": 0, "official": 0, "future": 0,
            "late_in": 0, "early_out": 0, "missing_checkout": 0,
            "extra_duties": 0, "worked_hours": 0.0, "attendance_percentage": None,
        })
        if row["rostered"]:
            entry["rostered_duties"] += 1
            entry[f"{row['duty'].lower()}_duties"] += 1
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
    rank = {m.erp_id: i for g in GROUPS for i, m in enumerate(MEMBERS[g])}
    return sorted(people.values(), key=lambda e: (e["group"], rank.get(e["erp_id"], 99)))


def shift_overview(rows):
    """Per shift A-D: its members, route, driver and duty counts over the range."""
    overview = []
    for group in GROUPS:
        mine = [r for r in rows if r["group"] == group and r["rostered"]]
        due = [r for r in mine if r["status_type"] in ("present", "official", "absent")]
        attended = sum(1 for r in due if r["status_type"] in ("present", "official"))
        overview.append({
            "group": group,
            "members": len(MEMBERS[group]),
            **TRANSPORT[group],
            "duties": len(mine),
            "present": sum(1 for r in mine if r["status_type"] == "present"),
            "absent": sum(1 for r in mine if r["status_type"] == "absent"),
            "leave": sum(1 for r in mine if r["status_type"] == "leave"),
            "late_in": sum(1 for r in mine if r["late_in"]),
            "attendance_percentage": round(attended * 100.0 / len(due), 1) if due else None,
        })
    return overview


# ---------------------------------------------------------------------------
# Database and endpoint
# ---------------------------------------------------------------------------

def _load(session, erp_ids, fromdate, todate):
    erp_ids = sorted(erp_ids)
    employees, punches = {}, {}

    for row in session.execute(text("""
        SELECT e.erp_id, MAX(e.name) AS name, MAX(d.title) AS designation
        FROM employees e
        LEFT JOIN designations d ON d.id = e.designation_id
        WHERE e.flag = 1 AND e.erp_id IN :ids
        GROUP BY e.erp_id
    """).bindparams(bindparam("ids", expanding=True)), {"ids": erp_ids}):
        employees[row.erp_id] = {"name": (row.name or "").strip(), "designation": row.designation}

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
        found = {}
        for row in session.execute(text(f"""
            SELECT erp_id, leave_type, start_date, end_date FROM {table}
            WHERE status = 'approved' AND erp_id IN :ids
              AND CAST(start_date AS DATE) <= :t AND CAST(end_date AS DATE) >= :f
        """).bindparams(bindparam("ids", expanding=True)), {
            "ids": erp_ids, "f": fromdate - timedelta(days=1), "t": todate,
        }):
            found.setdefault(row.erp_id, []).append(
                (_date(row.start_date), _date(row.end_date), row.leave_type))
        return found

    return employees, punches, approved("leaves"), approved("official_work_leaves")


@csrf_exempt
@require_POST
def ncc_attendance_report(request):
    """Rostered NCC shift duties with check-in / check-out against the shift
    times, a per-employee summary and a per-shift overview."""
    identity, refusal = identity_from_request(request)
    if refusal:
        return JsonResponse({"error": refusal}, status=401)
    # Only users granted the page in Assign Rights; no superuser bypass.
    if not _has_menu_right(identity.get("user_id"), PAGE_URI):
        return JsonResponse({"error": "The NCC Attendance report has not been assigned to you."}, status=403)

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
    days = [fromdate + timedelta(days=i) for i in range((todate - fromdate).days + 1)]
    if all(duties_on(d) is None for d in days):
        return JsonResponse({"error": "No NCC shift schedule has been entered for these dates."}, status=404)

    erp_ids = {m.erp_id for group in MEMBERS.values() for m in group}
    session = SessionLocal()
    try:
        employees, punches, leaves, official = _load(session, erp_ids, fromdate, todate)
    finally:
        session.close()

    rows, summary, unrostered = build_report(
        fromdate, todate, employees, punches, leaves, official, datetime.now())
    return JsonResponse({
        "rows": rows,
        "summary": summary,
        "shifts": shift_overview(rows),
        "unrostered_dates": unrostered,
        "shift_times": {kind: {"start": s.strftime("%H:%M"), "end": e.strftime("%H:%M")}
                        for kind, (s, e) in SHIFT_TIMES.items()},
        "late_grace_minutes": 30,
        "office_order": "Office Order /DPC dated 29-06-2026 (System Operation)",
    })
