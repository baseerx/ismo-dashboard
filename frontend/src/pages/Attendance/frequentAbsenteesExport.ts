import moment from "moment";
import * as XLSX from "xlsx";
import { dateRanges, exportReportPdf } from "../../utils/reportPdf";
import type { Row } from "./FrequentAbsentees";

/** PDF and Excel exports of the Frequent Absentees report (FrequentAbsentees.tsx). */
export type ExportMeta = {
  /** "period (n working days) | section | n or more absent days" */
  criteria: string;
  fileStem: string;
  workingDays: number | null;
  employeesChecked: number | null;
};

export const biometricLabel = (registered: boolean) => (registered ? "Registered" : "Not registered");

/** Some names in HRIS carry stray spaces (" Adeel Khan"). */
const clean = (value: string) => String(value ?? "").replace(/\s+/g, " ").trim();

const pct = (value: number | null) => (value == null ? "-" : `${value.toFixed(1)}%`);

// Landscape A4 with every column on the page, the header repeated on each
// page and no row split across pages. Absent dates are written as ranges of
// consecutive working days, so a long date range still fits its column.
export function exportFrequentAbsenteesPdf(list: Row[], meta: ExportMeta) {
  const RED: [number, number, number] = [180, 35, 24];
  const center = { halign: "center" as const };
  exportReportPdf({
    filename: `${meta.fileStem}.pdf`,
    title: "Frequent Absentees Report",
    subtitle:
      `${meta.criteria}.  Absent = a working day (Monday to Friday, not a public holiday) with no biometric check-in ` +
      "or check-out and no approved leave or official work. Attendance % = (Present + Official Work) / " +
      "(Working Days - Approved Leave). Today is not counted until it is over. Biometric: Yes = punches have been " +
      "recorded on a device against the employee's biometric ID; No = none ever (in HRIS but not enrolled on a device).",
    summary: [
      { label: "Working days in range", value: meta.workingDays ?? "-" },
      { label: "Employees checked", value: meta.employeesChecked ?? "-" },
      { label: "Employees listed", value: list.length },
      { label: "Critical: 20+ absent days", value: list.filter((r) => r.absent_days >= 20).length },
      { label: "High: 10-19 absent days", value: list.filter((r) => r.absent_days >= 10 && r.absent_days < 20).length },
      { label: "Not registered on biometric", value: list.filter((r) => !r.biometric_registered).length },
      {
        label: "No attendance at all in range",
        value: list.filter((r) => r.present_days === 0 && r.official_days === 0).length,
      },
    ],
    sections: [
      {
        title: "Employees ranked by unexplained absent days",
        note:
          "Red rows: 20 or more absent days; amber rows: 10 to 19. In Absent Dates a range such as " +
          "\"14-18 Sep\" means every working day in it was an unexplained absence (weekends inside a range are not absences).",
        head: [
          "#", "ERP\nID", "Employee\n(designation, grade)", "Section", "Bio-\nmetric", "Work\ndays", "Present", "Appr.\nleave",
          "Official\nwork", "Absent", "Absence\n%", "Attend.\n%", "Max\nstreak", "Absent\nMon/Fri",
          "No\ncheck-in", "No\ncheck-out", "Late\nin", "Off-day\nworked", "Last\nattended",
          "Absent dates",
        ],
        body: list.map((r, i) => [
          i + 1,
          r.erp_id,
          `${clean(r.name)}\n${[...new Set([r.designation, r.grade])].filter((v) => v && v !== "-").join(", ")}`,
          r.section,
          r.biometric_registered ? "Yes" : "No",
          r.working_days,
          r.present_days,
          r.leave_days,
          r.official_days,
          r.absent_days,
          pct(r.absence_percentage),
          pct(r.attendance_percentage),
          r.longest_absent_streak,
          r.absent_around_weekend,
          r.missing_checkin,
          r.missing_checkout,
          r.late_days,
          r.off_days_worked,
          r.last_attendance ? moment(r.last_attendance).format("DD MMM YY") : "None",
          dateRanges(r.absent_dates),
        ]),
        highlight: (i) =>
          (list[i]?.absent_days ?? 0) >= 20 ? [254, 243, 242] : (list[i]?.absent_days ?? 0) >= 10 ? [255, 250, 235] : null,
        fontSize: 7,
        headFontSize: 6.5,
        columnStyles: {
          0: { cellWidth: 20, ...center },
          1: { cellWidth: 27, ...center },
          2: { cellWidth: 98 },
          3: { cellWidth: 54 },
          4: { cellWidth: 30, ...center },
          5: { cellWidth: 28, ...center },
          6: { cellWidth: 30, ...center },
          7: { cellWidth: 32, ...center },
          8: { cellWidth: 30, ...center },
          9: { cellWidth: 30, ...center, fontStyle: "bold", textColor: RED },
          10: { cellWidth: 32, ...center },
          11: { cellWidth: 32, ...center },
          12: { cellWidth: 30, ...center },
          13: { cellWidth: 30, ...center },
          14: { cellWidth: 32, ...center },
          15: { cellWidth: 38, ...center },
          16: { cellWidth: 24, ...center },
          17: { cellWidth: 34, ...center },
          18: { cellWidth: 38, ...center },
          19: { cellWidth: "auto", fontSize: 6.5 },
        },
      },
    ],
  });
}

// One value per cell with numbers kept as numbers, sized columns, a
// filterable header row, and the absent dates both as ranges and in full.
export function exportFrequentAbsenteesExcel(list: Row[], meta: ExportMeta) {
  const header = [
    "#", "ERP ID", "Name", "Designation", "Grade", "Section", "Biometric Registration", "Working Days", "Present", "Approved Leave",
    "Official Work", "Absent (Unexplained)", "Absence %", "Attendance %", "Longest Absent Streak (days)",
    "Absent on Mon / Fri", "Missing Check-in", "Missing Check-out", "Late Arrivals",
    "Weekend / Holiday Days Worked", "Last Attendance", "Absent Dates (ranges)", "Absent Dates (each day)",
  ];
  const titleRows = [
    ["Independent System & Market Operator (ISMO)"],
    ["Frequent Absentees Report"],
    [meta.criteria],
    [
      "Absent = a working day (Mon-Fri, not a public holiday) with no check-in or check-out and no approved " +
        "leave or official work. Attendance % = (Present + Official Work) / (Working Days - Approved Leave).",
    ],
    [],
  ];
  const body = list.map((r, i) => [
    i + 1, r.erp_id, clean(r.name), r.designation, r.grade, r.section, biometricLabel(r.biometric_registered),
    r.working_days, r.present_days, r.leave_days,
    r.official_days, r.absent_days, r.absence_percentage, r.attendance_percentage ?? "-",
    r.longest_absent_streak, r.absent_around_weekend, r.missing_checkin, r.missing_checkout, r.late_days,
    r.off_days_worked, r.last_attendance ? moment(r.last_attendance).format("DD-MM-YYYY") : "None in range",
    dateRanges(r.absent_dates), r.absent_dates.map((d) => moment(d).format("DD-MM-YYYY")).join(", "),
  ]);
  const sheet = XLSX.utils.aoa_to_sheet([...titleRows, header, ...body]);
  const headerRow = titleRows.length; // 0-based row of the column headings
  sheet["!cols"] = [4, 8, 30, 28, 7, 26, 14, 9, 8, 9, 9, 10, 10, 11, 12, 10, 10, 10, 8, 12, 15, 45, 60].map((wch) => ({ wch }));
  sheet["!merges"] = [0, 1, 2, 3].map((r) => ({ s: { r, c: 0 }, e: { r, c: header.length - 1 } }));
  sheet["!autofilter"] = {
    ref: XLSX.utils.encode_range({ s: { r: headerRow, c: 0 }, e: { r: headerRow + body.length, c: header.length - 1 } }),
  };
  body.forEach((_, i) => {
    [12, 13].forEach((c) => {
      const cell = sheet[XLSX.utils.encode_cell({ r: headerRow + 1 + i, c })];
      if (cell && typeof cell.v === "number") cell.z = "0.0";
    });
  });
  const book = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(book, sheet, "Frequent Absentees");
  XLSX.writeFile(book, `${meta.fileStem}.xlsx`);
}
