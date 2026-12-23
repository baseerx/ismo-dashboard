"""NCC Attendance: the shift staff of NCC (System Operation, ISMO Islamabad)
measured against the Revised Shift Schedule of NCC instead of office hours.

Source: Office Order /DPC dated 29-06-2026 (System Operation), "Shift Schedule
for attendance record". It splits the staff into four shifts, A, B, C and D.
Every date has one shift on Morning, one on Evening, one on Night and one at
Rest, in blocks of four days:

    Morning  07:00 to 14:00
    Evening  14:00 to 21:00
    Night    21:00 the evening before to 07:00 on the date

(The order gives no times; these are the times the NCC staff punch at.)

Adding dates: copy each shift's letters (M, E, N or R, one per date) from the
schedule into ROSTERS below. Each member is keyed by ERP ID, so names and
designations come from the employees table; `role` is the designation printed
on the order (Supervisory Shift Engineer, Shift Engineer, ...).

Matching, statuses and extra duty: see shift_schedule.py (shared with the
RCC (North) Shift Attendance report).
"""

from datetime import time

from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from db import SessionLocal
from jobs.permissions import _has_menu_right

from .shift_schedule import (  # noqa: F401  (re-exported for callers and tests)
    EVENING, GROUPS, KINDS, MORNING, NIGHT, REPORT_MAX_DAYS, Member, ShiftSchedule, assess, load,
    match_punches,
)

PAGE_URI = "/attendance/ncc-attendance"

SHIFT_TIMES = {
    MORNING: (time(7, 0), time(14, 0)),
    EVENING: (time(14, 0), time(21, 0)),
    NIGHT: (time(21, 0), time(7, 0)),   # from the evening before, to the date's morning
}

SSE = "Supervisory Shift Engineer"
SE = "Shift Engineer"
JE = "Junior Executive"
DEO = "Data Entry Operator"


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


SCHEDULE = ShiftSchedule("NCC Attendance", MEMBERS, ROSTERS, SHIFT_TIMES, TRANSPORT)

# Module-level names kept for team_shifts.py and the tests.
duties_on = SCHEDULE.duties_on
shift_bounds = SCHEDULE.shift_bounds
build_report = SCHEDULE.build_report
summarise = SCHEDULE.summarise
shift_overview = SCHEDULE.shift_overview
_load = load


@csrf_exempt
@require_POST
def ncc_attendance_report(request):
    """Rostered NCC shift duties with check-in / check-out against the shift
    times, a per-employee summary and a per-shift overview."""
    return SCHEDULE.respond(request, _has_menu_right, SessionLocal, _load, PAGE_URI,
                            "Office Order /DPC dated 29-06-2026 (System Operation)")
