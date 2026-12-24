import PageBreadcrumb from "../../components/common/PageBreadCrumb";
import ComponentCard from "../../components/common/ComponentCard";
import PageMeta from "../../components/common/PageMeta";
import EnhancedDataTable from "../../components/tables/DataTables/DataTableOne";
import axios from "../../api/axios";
import { useState, useEffect, useMemo } from "react";
import moment from "moment";
import { ToastContainer, toast } from "react-toastify";
import { ColumnDef } from "@tanstack/react-table";
import DatePicker from "../../components/form/date-picker";

/**
 * Detailed Attendance Summary Report: one row per section per day, plus (for
 * a range) each section's totals over the range.
 *
 * The server classifies each employee-day once - present (any punch), else on
 * approved leave, else on approved official work, else absent - and gives the
 * percentage: (present + official work) / (employees - on leave), on working
 * days only. Weekends and public holidays have no percentage
 * (attendance/absence.py).
 */

type AttendanceRow = {
  date: string;
  section: string;
  total_employees: number;
  total_present: number;
  total_leave: number;
  total_official_work: number;
  /** No punch, leave / official work applied and awaiting approval. */
  total_pending: number;
  total_absent: number;
  // null on weekends, public holidays and days not yet reached.
  attendance_percentage: number | null;
  day_type: string;
  day_label: string;
  status: string;
};

/** A section's totals over every working day of the range. */
type SectionSummary = {
  section: string;
  employees: number;
  working_days: number;
  present: number;
  leave: number;
  official: number;
  absent: number;
  attendance_percentage: number | null;
};

const DAY_LABEL: Record<string, string> = {
  working: "Working day",
  weekend: "Weekend",
  future: "Not yet reached",
};

const percentTone = (value: number) =>
  value >= 90
    ? "bg-success-50 text-success-600 dark:bg-success-500/15 dark:text-success-500"
    : value >= 75
    ? "bg-warning-50 text-warning-600 dark:bg-warning-500/15 dark:text-warning-500"
    : "bg-error-50 text-error-600 dark:bg-error-500/15 dark:text-error-500";

const percentText = (value: number | null) => (value == null ? "-" : `${value.toFixed(1)}%`);

const PercentBadge = ({ value }: { value: number | null }) =>
  value == null ? (
    <span className="text-gray-400">-</span>
  ) : (
    <span
      className={`inline-flex items-center justify-center px-4 py-1 rounded-full font-semibold ${percentTone(value)}`}
    >
      {percentText(value)}
    </span>
  );

const pill = (tone: string, value: number) => (
  <span className={`inline-flex items-center justify-center px-5 py-1 rounded-full font-semibold ${tone}`}>
    {value}
  </span>
);

const TONES = {
  present: "bg-success-50 text-success-600 dark:bg-success-500/15 dark:text-success-500",
  leave: "bg-warning-50 text-warning-600 dark:bg-warning-500/15 dark:text-warning-500",
  official: "bg-blue-50 text-blue-600 dark:bg-blue-500/15 dark:text-blue-400",
  pending: "bg-orange-50 text-orange-600 dark:bg-orange-500/15 dark:text-orange-400",
  absent: "bg-error-50 text-error-600 dark:bg-error-500/15 dark:text-error-500",
};

export default function DetailedAbsentReport() {
  const [attendancedata, setAttendanceData] = useState<AttendanceRow[]>([]);
  const [fromdate, setFromdate] = useState<string>(moment().format("YYYY-MM-DD"));
  const [todate, setTodate] = useState<string>(moment().format("YYYY-MM-DD"));

  useEffect(() => {
    if (fromdate <= todate) {
      fetchAttendanceData();
    } else {
      toast.error("from date cannot be greater than to date");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [todate, fromdate]);

  const fetchAttendanceData = async () => {
    try {
      toast.loading(`Fetching attendance data from ${fromdate} to ${todate}`, {
        toastId: "attendance-fetch-success",
      });

      const response = await axios.post("/attendance/detailed-absent-report/", {
        fromdate,
        todate,
      });

      const cleanedData: AttendanceRow[] = response.data.map((item: any) => ({
        date: moment(item.date).format("DD-MM-YYYY"),
        section: item.section ?? "-",
        total_employees: Number(item.total_employees),
        total_present: Number(item.total_present),
        total_leave: Number(item.total_leave),
        total_official_work: Number(item.total_official_work),
        total_pending: Number(item.total_pending) || 0,
        total_absent: Number(item.total_absent),
        attendance_percentage:
          item.attendance_percentage == null ? null : Number(item.attendance_percentage),
        day_type: item.day_type,
        day_label:
          item.day_type === "holiday"
            ? `Holiday${item.holiday_name ? ` - ${item.holiday_name}` : ""}`
            : DAY_LABEL[item.day_type] ?? item.day_type,
        status: item.status,
      }));

      toast.dismiss("attendance-fetch-success");
      setAttendanceData(cleanedData);
    } catch (err: any) {
      toast.dismiss("attendance-fetch-success");
      console.error(err);
      setAttendanceData([]);
      toast.error(err?.response?.data?.error ?? "Failed to fetch attendance report.");
    }
  };

  // Each section over the whole range, counting working days only so that
  // weekends and holidays do not drag the percentage down.
  const sectionSummary: SectionSummary[] = useMemo(() => {
    const bySection = new Map<string, SectionSummary>();
    attendancedata.forEach((row) => {
      const entry = bySection.get(row.section) ?? {
        section: row.section,
        employees: row.total_employees,
        working_days: 0,
        present: 0,
        leave: 0,
        official: 0,
        absent: 0,
        attendance_percentage: null,
      };
      entry.employees = row.total_employees;
      if (row.day_type === "working") {
        entry.working_days += 1;
        entry.present += row.total_present;
        entry.leave += row.total_leave;
        entry.official += row.total_official_work;
        entry.absent += row.total_absent;
      }
      bySection.set(row.section, entry);
    });
    return [...bySection.values()].map((entry) => {
      // Employee-days expected in: every working day, less approved leave.
      const expected = entry.present + entry.official + entry.absent;
      return {
        ...entry,
        attendance_percentage:
          expected > 0 ? Math.round(((entry.present + entry.official) / expected) * 1000) / 10 : null,
      };
    });
  }, [attendancedata]);

  const summaryColumns: ColumnDef<SectionSummary>[] = [
    { accessorKey: "section", header: "Section" },
    { accessorKey: "employees", header: "Employees" },
    { accessorKey: "working_days", header: "Working Days" },
    { accessorKey: "present", header: "Present (employee-days)" },
    { accessorKey: "leave", header: "Leave" },
    { accessorKey: "official", header: "Official Work" },
    { accessorKey: "absent", header: "Absent" },
    {
      accessorKey: "attendance_percentage",
      header: "Attendance %",
      cell: ({ getValue }) => <PercentBadge value={getValue<number | null>()} />,
    },
  ];

  const columns: ColumnDef<AttendanceRow>[] = [
    { accessorKey: "date", header: "Date" },
    { accessorKey: "day_label", header: "Day Type" },
    { accessorKey: "section", header: "Section" },
    { accessorKey: "total_employees", header: "Total Employees" },
    {
      accessorKey: "total_present",
      header: "Present",
      cell: ({ getValue }) => pill(TONES.present, getValue<number>()),
    },
    {
      accessorKey: "total_leave",
      header: "Leave",
      cell: ({ getValue }) => pill(TONES.leave, getValue<number>()),
    },
    {
      accessorKey: "total_official_work",
      header: "Official Work",
      cell: ({ getValue }) => pill(TONES.official, getValue<number>()),
    },
    {
      accessorKey: "total_pending",
      header: "Leave Pending",
      cell: ({ getValue }) => pill(TONES.pending, getValue<number>()),
    },
    {
      accessorKey: "total_absent",
      header: "Absent",
      cell: ({ getValue }) => pill(TONES.absent, getValue<number>()),
    },
    {
      accessorKey: "attendance_percentage",
      header: "Attendance %",
      cell: ({ getValue }) => <PercentBadge value={getValue<number | null>()} />,
    },
    {
      accessorKey: "status",
      header: "Summary",
      // The summary is a full sentence of badges; on paper the column is narrow
      // enough that they would stack into a tall vertical strip, so keep the
      // printed cell on a single line.
      meta: { getTdClassName: () => "print-nowrap" },
      cell: ({ row }) => {
        const { total_present, total_leave, total_official_work, total_pending, total_absent } = row.original;
        return (
          <div className="flex flex-wrap gap-2">
            <span className={`inline-flex items-center px-3 py-1 rounded-full font-semibold ${TONES.present}`}>
              Present : {total_present}
            </span>
            <span className={`inline-flex items-center px-3 py-1 rounded-full font-semibold ${TONES.leave}`}>
              Leave : {total_leave}
            </span>
            <span className={`inline-flex items-center px-3 py-1 rounded-full font-semibold ${TONES.official}`}>
              Official Work : {total_official_work}
            </span>
            {total_pending > 0 && (
              <span className={`inline-flex items-center px-3 py-1 rounded-full font-semibold ${TONES.pending}`}>
                Leave Pending : {total_pending}
              </span>
            )}
            <span className={`inline-flex items-center px-3 py-1 rounded-full font-semibold ${TONES.absent}`}>
              Absent : {total_absent}
            </span>
          </div>
        );
      },
    },
  ];

  const isRange = fromdate !== todate;

  return (
    <>
      <PageMeta
        title="ISMO - Detailed Attendance Summary Report"
        description="ISMO Admin Dashboard - Detailed Attendance Summary Report"
      />

      <PageBreadcrumb pageTitle="Detailed Attendance Summary Report" />
      <div className="space-y-6">
        <ComponentCard
          title={
            isRange
              ? `Attendance from ${moment(fromdate).format("DD MMM YYYY")} to ${moment(todate).format("DD MMM YYYY")}`
              : `Attendance on ${moment(fromdate).format("DD MMM YYYY")}`
          }
          desc="Each employee counts once a day: present (any punch), else on approved leave, else on approved official work, else absent. Attendance % = (Present + Official Work) / (Employees - Leave), on working days only; weekends and public holidays show no percentage."
        >
          <ToastContainer position="bottom-right" />

          <div className="no-print flex justify-between items-center mb-4 gap-1">
            <div className="w-1/2">
              <DatePicker
                id="from-date-picker"
                defaultDate={fromdate}
                label="from date"
                placeholder="Select a date"
                onChange={(_dates, currentDateString) => setFromdate(currentDateString)}
              />
            </div>
            <div className="w-1/2">
              <DatePicker
                id="to-date-picker"
                defaultDate={todate}
                label="to date"
                placeholder="Select a date"
                onChange={(_dates, currentDateString) => setTodate(currentDateString)}
              />
            </div>
          </div>

          <div className="print-area">
            {/* Letterhead — only rendered on paper, where the page chrome and
                the card title are not printed. */}
            <div className="print-only mb-3 border-b border-gray-300 pb-2 text-center">
              <div className="text-[13pt] font-bold">
                Independent System &amp; Market Operator (ISMO)
              </div>
              <div className="text-[10pt] font-semibold">Detailed Attendance Summary Report</div>
              <div className="text-[7pt] text-gray-600">
                {moment(fromdate).format("DD-MMM-YYYY")} – {moment(todate).format("DD-MMM-YYYY")} ·
                Generated {moment().format("DD-MMM-YYYY HH:mm")}
              </div>
            </div>

            {isRange && sectionSummary.length > 0 && (
              <div className="mb-6">
                <h3 className="mb-2 text-sm font-semibold text-gray-700 dark:text-gray-300">
                  Section summary for the whole range (working days only)
                </h3>
                <EnhancedDataTable<SectionSummary>
                  data={sectionSummary}
                  columns={summaryColumns}
                  getExportHeaders={() => [
                    "Section", "Employees", "Working Days", "Present (employee-days)",
                    "Leave", "Official Work", "Absent", "Attendance %",
                  ]}
                  getExportRows={(rows) =>
                    rows.map((row) => [
                      row.section, row.employees, row.working_days, row.present,
                      row.leave, row.official, row.absent, percentText(row.attendance_percentage),
                    ])
                  }
                />
                <h3 className="mb-2 mt-6 text-sm font-semibold text-gray-700 dark:text-gray-300">
                  Day by day
                </h3>
              </div>
            )}

            <EnhancedDataTable<AttendanceRow>
              data={attendancedata}
              columns={columns}
              fromdate={fromdate}
              todate={todate}
              printable
              getExportHeaders={() => [
                "Date",
                "Day Type",
                "Section",
                "Total Employees",
                "Present",
                "Leave",
                "Official Work",
                "Leave Pending",
                "Absent",
                "Attendance %",
                "Summary",
              ]}
              getExportRows={(rows) =>
                rows.map((row) => [
                  row.date,
                  row.day_label,
                  row.section,
                  row.total_employees,
                  row.total_present,
                  row.total_leave,
                  row.total_official_work,
                  row.total_pending,
                  row.total_absent,
                  percentText(row.attendance_percentage),
                  row.status,
                ])
              }
            />
          </div>
        </ComponentCard>
      </div>
    </>
  );
}
