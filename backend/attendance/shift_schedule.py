"""Shared engine for the three-shift attendance reports (NCC Attendance,
RCC (North) Shift Attendance).

Each report is a ShiftSchedule: four shifts A-D rotating through Morning,
Evening, Night and Rest, with its own shift times, members and monthly roster.
The reports' own modules (ncc_shifts.py, rcc_north_shifts.py) hold only that
data and their endpoint.

Dating: a Night on these schedules is dated by the morning it ends. The shift
rostered for Nights on 5-8 December comes in at 21:00 on 4, 5, 6 and 7
December - which is what the December punches of both NCC and RCC(N) show.

How punches are matched to a duty
---------------------------------
As in the Jamshoro report, the punch status is ignored and punches are paired
by time around the shift:
    check-in  = the earliest punch from 2 h before to 4 h after the start,
    check-out = the latest punch from 4 h before to 3 h after the end.

    Late In      check-in after start + 30 min
    Early Out    check-out before the shift end
    No Check-Out checked in, but no punch near the end once the shift is over

A rostered duty with no punch is, in order: on approved leave, on approved
official work, not yet reached, else Absent. Public holidays do not excuse a
duty: the control rooms work every day.

Punches no rostered duty used, that make a whole shift, are reported as extra
duty: "Extra Duty (Rest Day)" on a rest day, "Off-Roster Duty" on another
shift of a day the employee was rostered for (e.g. a double shift).
"""

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.http import JsonResponse
from sqlalchemy import bindparam, text

from .jamshoro_shifts import _date, _fmt, _hours, _parse
from .leave_cover import PENDING, pending_label

REPORT_MAX_DAYS = 62

MORNING, EVENING, NIGHT = "Morning", "Evening", "Night"
KINDS = (MORNING, EVENING, NIGHT)
CODES = {"M": MORNING, "E": EVENING, "N": NIGHT, "R": None}
GROUPS = ("A", "B", "C", "D")

LATE_GRACE = timedelta(minutes=30, seconds=59)
IN_BEFORE, IN_AFTER = timedelta(hours=2), timedelta(hours=4)
OUT_BEFORE, OUT_AFTER = timedelta(hours=4), timedelta(hours=3)


@dataclass(frozen=True)
class Member:
    erp_id: int
    roster_name: str
    role: str
    mobile: str = ""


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


class ShiftSchedule:
    """One control room's shifts, members and roster.

    members:     {"A": (Member, ...), ...}
    rosters:     {(year, month): {"A": "RRRREEEE...", ...}}, one letter per date
                 from the 1st (M, E, N, R); a month may stop early.
    shift_times: {"Morning": (start, end), ...}; a shift whose end is not after
                 its start runs from the evening before the date.
    transport:   optional {"A": {"route": ..., "driver": ...}}
    """

    def __init__(self, label, members, rosters, shift_times, transport=None):
        self.label = label
        self.members = members
        self.rosters = rosters
        self.shift_times = shift_times
        self.transport = transport or {}

    # -- roster ---------------------------------------------------------------

    def erp_ids(self):
        return {m.erp_id for group in self.members.values() for m in group}

    def duties_on(self, day):
        """{"A": "Morning" | "Evening" | "Night" | None, ...} for a date, or
        None when no roster covers it."""
        month = self.rosters.get((day.year, day.month))
        if month is None or day.day > len(month["A"]):
            return None
        return {g: CODES[month[g][day.day - 1]] for g in GROUPS}

    def shift_bounds(self, day, kind):
        """(start, end) datetimes of a duty dated `day`."""
        start_t, end_t = self.shift_times[kind]
        end = datetime.combine(day, end_t)
        start = datetime.combine(day - timedelta(days=1) if end_t <= start_t else day, start_t)
        return start, end

    # -- report -----------------------------------------------------------------

    def build_report(self, fromdate, todate, employees, punches, leaves, official, now):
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
            start, end = self.shift_bounds(day, kind)
            taken = used.setdefault(member.erp_id, set())
            check_in, check_out = match_punches(punches.get(member.erp_id, []), start, end, taken)
            taken.update(p for p in (check_in, check_out) if p)
            late, early, missing = assess(check_in, check_out, start, end, now)

            if check_in or check_out:
                if rostered:
                    status, status_type = "Present", "present"
                elif self.duties_on(day).get(group) is None:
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
                "mobile": member.mobile,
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
        # Rostered duties first, so their punches are claimed before extra duty
        # is looked for. The Night dated the day after the range is matched
        # too, so the 21:00 punch that starts it on the last day is not read
        # as extra duty.
        look_ahead = todate + timedelta(days=1)
        for day in days + [look_ahead]:
            duties = self.duties_on(day)
            if duties is None:
                if day != look_ahead:
                    unrostered.append(day.isoformat())
                continue
            for group in GROUPS:
                kind = duties[group]
                if kind is None or (day == look_ahead and kind != NIGHT):
                    continue
                for member in self.members[group]:
                    row = row_for(group, member, day, kind, True)
                    if day != look_ahead:
                        rows.append(row)

        # Any punch left over that makes a whole shift is extra duty.
        for day in days:
            duties = self.duties_on(day)
            if duties is None:
                continue
            for group in GROUPS:
                kinds = [k for k in KINDS if k != duties[group]]
                for member in self.members[group]:
                    taken = used.get(member.erp_id, set())
                    for kind in kinds:
                        start, end = self.shift_bounds(day, kind)
                        check_in, check_out = match_punches(punches.get(member.erp_id, []), start, end, taken)
                        if check_in is not None and (check_out is not None or now < end + OUT_AFTER):
                            rows.append(row_for(group, member, day, kind, False))

        order = {k: i for i, k in enumerate(KINDS)}
        rows.sort(key=lambda r: (r["date"], order[r["duty"]], r["group"], not r["rostered"]))
        return rows, self.summarise(rows), unrostered

    def summarise(self, rows):
        """One line per employee over the range."""
        people = {}
        for row in rows:
            entry = people.setdefault(row["erp_id"], {
                "erp_id": row["erp_id"], "name": row["name"], "group": row["group"],
                "role": row["role"], "mobile": row.get("mobile", ""), "designation": row["designation"],
                "rostered_duties": 0, "morning_duties": 0, "evening_duties": 0, "night_duties": 0,
                "present": 0, "absent": 0, "leave": 0, "pending": 0, "official": 0, "future": 0,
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
        rank = {m.erp_id: i for g in GROUPS for i, m in enumerate(self.members[g])}
        return sorted(people.values(), key=lambda e: (e["group"], rank.get(e["erp_id"], 99)))

    def shift_overview(self, rows):
        """Per shift A-D: its members, route / driver (if any) and duty counts."""
        overview = []
        for group in GROUPS:
            mine = [r for r in rows if r["group"] == group and r["rostered"]]
            due = [r for r in mine if r["status_type"] in ("present", "official", "absent")]
            attended = sum(1 for r in due if r["status_type"] in ("present", "official"))
            overview.append({
                "group": group,
                "members": len(self.members[group]),
                "route": self.transport.get(group, {}).get("route"),
                "driver": self.transport.get(group, {}).get("driver"),
                "duties": len(mine),
                "present": sum(1 for r in mine if r["status_type"] == "present"),
                "absent": sum(1 for r in mine if r["status_type"] == "absent"),
                "leave": sum(1 for r in mine if r["status_type"] == "leave"),
                "pending": sum(1 for r in mine if r["status_type"] == "pending"),
                "late_in": sum(1 for r in mine if r["late_in"]),
                "attendance_percentage": round(attended * 100.0 / len(due), 1) if due else None,
            })
        return overview

    # -- endpoint -----------------------------------------------------------------

    def respond(self, request, has_right, session_factory, loader, page_uri, source):
        """The report endpoint's response. The caller passes its own
        `has_right`, `session_factory` and `loader`, so tests can patch them on
        the report's module."""
        from jobs.permissions import identity_from_request

        identity, refusal = identity_from_request(request)
        if refusal:
            return JsonResponse({"error": refusal}, status=401)
        # Only users granted the page in Assign Rights; no superuser bypass.
        if not has_right(identity.get("user_id"), page_uri):
            return JsonResponse({"error": f"The {self.label} report has not been assigned to you."}, status=403)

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
        if all(self.duties_on(d) is None for d in days):
            return JsonResponse({"error": f"No {self.label} shift schedule has been entered for these dates."},
                                status=404)

        session = session_factory()
        try:
            employees, punches, leaves, official = loader(session, self.erp_ids(), fromdate, todate)
        finally:
            session.close()

        rows, summary, unrostered = self.build_report(
            fromdate, todate, employees, punches, leaves, official, datetime.now())
        return JsonResponse({
            "rows": rows,
            "summary": summary,
            "shifts": self.shift_overview(rows),
            "unrostered_dates": unrostered,
            "shift_times": {kind: {"start": s.strftime("%H:%M"), "end": e.strftime("%H:%M")}
                            for kind, (s, e) in self.shift_times.items()},
            "late_grace_minutes": 30,
            "source": source,
        })


def load(session, erp_ids, fromdate, todate):
    """(employees, punches, approved leaves, approved official work) for the
    given ERP IDs, from the evening before the range to the morning after it."""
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
