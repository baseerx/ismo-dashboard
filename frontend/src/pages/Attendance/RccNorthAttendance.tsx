import ShiftScheduleReport, { ShiftReportConfig } from "./ShiftScheduleReport";

/**
 * RCC (North) Shift Attendance: control room officers and staff of RCC(N)
 * ISMO Islamabad against their monthly Shift Duty Roster.
 * Roster and members: backend/attendance/rcc_north_shifts.py.
 */
const RCC_NORTH: ShiftReportConfig = {
  title: "RCC (North) Shift Attendance",
  heading: "RCC(N) shift attendance",
  endpoint: "/attendance/rcc-north-attendance/",
  description:
    "Control room officers and staff of RCC(N) ISMO Islamabad measured against the Shift Duty Roster: Morning 0730-1400 Hrs, Evening 1400-2100 Hrs, Night 2100-0730 Hrs (from the evening before the date). Late In = check-in more than 30 minutes after the shift start; Early Out = check-out before the shift end. Punches on a rest day, or on another shift, are listed as extra duty.",
  printTitle: "Shift Duty Attendance - Control Room Officers & Staff, RCC(N) ISMO Islamabad",
  timings: { Morning: "07:30 - 14:00", Evening: "14:00 - 21:00", Night: "21:00 - 07:30" },
  id: "rcc-north-attendance",
};

export default function RccNorthAttendance() {
  return <ShiftScheduleReport config={RCC_NORTH} />;
}
