"""What a leave or official-work application makes of a day with no punch.

One rule for every attendance report, so none of them shows "Absent" for a day
an employee has applied for:

- approved leave           -> the leave type             (kind "leave")
- approved official work   -> the official work type     (kind "official")
- pending leave            -> "Leave Pending (<type>)"   (kind "pending")
- pending official work    -> "Leave Pending (<type>)"   (kind "pending")
- rejected / cancelled     -> nothing: the day stays Absent.

Precedence when two cover the same day: approved leave, approved official
work, pending leave, pending official work. A pending *short* leave covers only
some hours, so it does not excuse a whole day and is left out. A pending day is
not absent, and like leave it is left out of attendance percentages.

A punch always wins: these labels apply only to days with no attendance.
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import bindparam, text

PENDING = "Leave Pending"

_RANK = {("leave", "approved"): 0, ("official", "approved"): 1,
         ("leave", "pending"): 2, ("official", "pending"): 3}


def pending_label(leave_type):
    return f"{PENDING} ({(leave_type or '').strip() or 'Leave'})"


def _day(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


def cover_map(session, fromdate, todate, erp_ids=None, statuses=("approved", "pending")):
    """{(erp_id, date): (label, kind)} for every day in [fromdate, todate]
    covered by an application with one of `statuses`. `erp_ids` limits it to
    those employees (None: everyone)."""
    fromdate, todate = _day(fromdate), _day(todate)
    if erp_ids is not None:
        erp_ids = sorted({int(e) for e in erp_ids if e is not None})
        if not erp_ids:
            return {}
    only = "AND erp_id IN :ids" if erp_ids is not None else ""
    query = text(f"""
        SELECT 'leave' AS source, erp_id, leave_type, LOWER(status) AS status,
               CAST(start_date AS DATE) AS start_date, CAST(end_date AS DATE) AS end_date
        FROM leaves
        WHERE LOWER(status) IN :statuses
          AND NOT (LOWER(status) = 'pending'
                   AND LOWER(LTRIM(RTRIM(ISNULL(leave_type, '')))) = 'short leave')
          AND end_date >= :f AND start_date <= :t {only}
        UNION ALL
        SELECT 'official', erp_id, leave_type, LOWER(status),
               CAST(start_date AS DATE), CAST(end_date AS DATE)
        FROM official_work_leaves
        WHERE LOWER(status) IN :statuses
          AND end_date >= :f AND start_date <= :t {only}
    """).bindparams(bindparam("statuses", expanding=True))
    params = {"statuses": list(statuses), "f": fromdate, "t": todate}
    if erp_ids is not None:
        query = query.bindparams(bindparam("ids", expanding=True))
        params["ids"] = erp_ids

    best = {}
    for row in session.execute(query, params).fetchall():
        rank = _RANK.get((row.source, row.status))
        if rank is None or row.start_date is None or row.end_date is None:
            continue
        if row.status == "pending":
            label, kind = pending_label(row.leave_type), "pending"
        else:
            label, kind = (row.leave_type or "").strip() or "Leave", row.source
        day, last = max(_day(row.start_date), fromdate), min(_day(row.end_date), todate)
        while day <= last:
            key = (row.erp_id, day)
            if key not in best or rank < best[key][0]:
                best[key] = (rank, label, kind)
            day += timedelta(days=1)
    return {key: (label, kind) for key, (_, label, kind) in best.items()}


def day_cover(session, erp_id, day):
    """For the older per-day reports: an object whose `leave_type` is the
    day's label (see module docstring), or None when nothing covers it."""
    if erp_id is None or day is None:
        return None
    found = cover_map(session, day, day, [erp_id]).get((int(erp_id), _day(day)))
    return SimpleNamespace(leave_type=found[0], kind=found[1]) if found else None


def mark_pending_days(session, records):
    """Turn each Absent day record (section_day_records shape: erp_id, date,
    flag, flag_type) covered by a pending application into Leave Pending, in
    place. Approved leave is already applied by the caller's own query."""
    absent = [r for r in records if r.get("flag_type") == "absent"]
    if not absent:
        return records
    dates = [_day(r["date"]) for r in absent]
    pending = cover_map(session, min(dates), max(dates), {r["erp_id"] for r in absent},
                        statuses=("pending",))
    for record in absent:
        found = pending.get((record["erp_id"], _day(record["date"])))
        if found:
            record["flag"], record["flag_type"] = found[0], "pending"
            record["pending_leave"] = found[0][len(PENDING) + 2:-1]
    return records
