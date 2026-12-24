import PageBreadcrumb from "../../components/common/PageBreadCrumb";
import ComponentCard from "../../components/common/ComponentCard";
import PageMeta from "../../components/common/PageMeta";
import EnhancedDataTable from "../../components/tables/DataTables/DataTableOne";
import axios from "../../api/axios";
import { useEffect, useMemo, useRef, useState } from "react";
import moment from "moment";
import { ToastContainer, toast } from "react-toastify";
import { ColumnDef } from "@tanstack/react-table";
import DatePicker from "../../components/form/date-picker";
import Label from "../../components/form/Label";
import Select from "../../components/form/Select";

/**
 * Team Level Attendance Report: a section head's view of their own team.
 *
 * The server works out the team from the sign-in token (the viewer's section,
 * their grade and below, plus the section's internees), so the browser never
 * says whose team to show. Administrators may pick any section.
 * See backend/attendance/team_report.py for every figure's definition.
 */

type Today = {
  flag: string;
  flag_type: string;
  checkin_time: string;
  checkout_time: string;
  late_status: string;
} | null;

type Day = {
  date: string;
  checkin_time: string;
  checkout_time: string;
  worked_hours: string;
  late_status: string;
  early_status: string;
  flag: string;
  flag_type: string;
  short_leave: string | null;
  pending_leave: string | null;
};

type Employee = {
  erp_id: number;
  name: string;
  designation: string;
  grade: string;
  section: string;
  shift: string | null;
  sub_section: string;
  location: string;
  position: string;
  gender: string;
  present: number;
  absent: number;
  leave: number;
  pending: number;
  official: number;
  holiday: number;
  weekend: number;
  rest: number;
  leave_breakdown: Record<string, number>;
  pending_breakdown: Record<string, number>;
  short_leaves: number;
  late_in: number;
  early_out: number;
  missing_checkout: number;
  checkin_count: number;
  checkout_count: number;
  first_checkin: string;
  last_checkout: string;
  hours_days: number;
  avg_checkin: string;
  avg_checkout: string;
  total_hours: string;
  total_hours_value: number;
  avg_hours: string;
  avg_hours_value: number | null;
  attendance_percentage: number | null;
  today: Today;
  days: Day[];
};

type Team = {
  members: number;
  shift_members: number;
  today: { present: number; absent: number; leave: number; pending: number; official: number; off: number; late: number };
  present_days: number;
  absent_days: number;
  official_days: number;
  pending_days: number;
  late_in: number;
  early_out: number;
  avg_checkin: string;
  avg_checkout: string;
  total_hours: string;
  avg_hours: string;
  attendance_percentage: number | null;
};

type Report = {
  section: string;
  scope: string;
  viewer: string | null;
  is_admin: boolean;
  today: string;
  team: Team;
  employees: Employee[];
};

const TONES: Record<string, string> = {
  present: "bg-success-50 text-success-600 dark:bg-success-500/15 dark:text-success-500",
  absent: "bg-error-50 text-error-600 dark:bg-error-500/15 dark:text-error-500",
  leave: "bg-warning-50 text-warning-600 dark:bg-warning-500/15 dark:text-warning-500",
  pending: "bg-orange-50 text-orange-600 dark:bg-orange-500/15 dark:text-orange-400",
  official: "bg-blue-50 text-blue-600 dark:bg-blue-500/15 dark:text-blue-400",
  neutral: "bg-gray-100 text-gray-600 dark:bg-white/5 dark:text-gray-400",
};

const badge = (tone: string, text: string | number) => (
  <span className={`inline-flex items-center justify-center px-3 py-0.5 rounded-full text-sm font-semibold whitespace-nowrap ${tone}`}>
    {text}
  </span>
);

const toneFor = (flagType?: string) => TONES[flagType ?? ""] ?? TONES.neutral;
const percentText = (value: number | null) => (value == null ? "-" : `${value.toFixed(1)}%`);
const percentTone = (value: number | null) =>
  value == null ? TONES.neutral : value >= 90 ? TONES.present : value >= 75 ? TONES.leave : TONES.absent;
const clock = (stamp: string) => (stamp && stamp !== "-" ? stamp.slice(11, 16) : "-");
const hhmm = (value: string) => (value && value !== "-" ? value.slice(0, 5) : "-");

function todayLabel(today: Today) {
  if (!today) return "-";
  if (today.flag_type !== "present") return today.flag;
  if (today.checkout_time !== "-") return `Out ${clock(today.checkout_time)}`;
  return `In ${clock(today.checkin_time)}${today.late_status === "Late" ? " (Late)" : ""}`;
}

const Tile = ({ label, value, hint, tone }: { label: string; value: string | number; hint?: string; tone?: string }) => (
  <div className="rounded-xl border border-gray-200 bg-white p-4 dark:border-gray-800 dark:bg-white/[0.03]">
    <div className="text-xs font-medium uppercase tracking-wide text-gray-500 dark:text-gray-400">{label}</div>
    <div className={`mt-1 text-2xl font-bold ${tone ?? "text-gray-800 dark:text-white/90"}`}>{value}</div>
    {hint && <div className="mt-0.5 text-xs text-gray-500 dark:text-gray-400">{hint}</div>}
  </div>
);

const Info = ({ label, value }: { label: string; value: string | number }) => (
  <div>
    <div className="text-xs text-gray-500 dark:text-gray-400">{label}</div>
    <div className="font-medium text-gray-800 dark:text-white/90">{value || "-"}</div>
  </div>
);

const authHeaders = () => {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : undefined;
};

export default function TeamLevel() {
  const user = JSON.parse(localStorage.getItem("user") || "{}");
  const isAdmin = !!user.is_superuser;

  const [fromdate, setFromdate] = useState(moment().startOf("month").format("YYYY-MM-DD"));
  const [todate, setTodate] = useState(moment().format("YYYY-MM-DD"));
  const [sectionId, setSectionId] = useState("");
  const [sections, setSections] = useState<{ value: string; label: string }[]>([]);
  const [report, setReport] = useState<Report | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const detailRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!isAdmin) return;
    axios
      .get("/sections/get/")
      .then((response) =>
        setSections([
          { value: "", label: "My own section" },
          ...response.data.map((s: any) => ({ value: String(s.id), label: s.name })),
        ])
      )
      .catch(() => setSections([]));
  }, [isAdmin]);

  useEffect(() => {
    if (fromdate > todate) {
      toast.error("From date cannot be after To date");
      return;
    }
    fetchReport();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fromdate, todate, sectionId]);

  const fetchReport = async () => {
    try {
      toast.loading(`Fetching team attendance from ${fromdate} to ${todate}`, { toastId: "team-level" });
      const response = await axios.post(
        "/attendance/team-level/",
        { fromdate, todate, ...(sectionId ? { section_id: sectionId } : {}) },
        { headers: authHeaders() }
      );
      setReport(response.data);
      setSelected(null);
      toast.dismiss("team-level");
    } catch (err: any) {
      toast.dismiss("team-level");
      setReport(null);
      toast.error(err?.response?.data?.error ?? "Failed to fetch the team report.");
    }
  };

  const employees = report?.employees ?? [];
  const team = report?.team;
  const person = useMemo(() => employees.find((e) => e.erp_id === selected) ?? null, [employees, selected]);

  const openEmployee = (erpId: number) => {
    setSelected(erpId);
    setTimeout(() => detailRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
  };

  const columns: ColumnDef<Employee>[] = [
    {
      accessorKey: "name",
      header: "Employee",
      cell: ({ row }) => (
        <button
          type="button"
          onClick={() => openEmployee(row.original.erp_id)}
          className="text-left font-medium text-brand-600 hover:underline dark:text-brand-400"
        >
          {row.original.name}
          <div className="text-xs font-normal text-gray-500 dark:text-gray-400">
            ERP {row.original.erp_id} · {row.original.grade}
            {row.original.shift ? ` · ${row.original.shift}` : ""}
          </div>
        </button>
      ),
    },
    { accessorKey: "designation", header: "Designation" },
    { accessorKey: "sub_section", header: "Sub-section" },
    { accessorKey: "location", header: "Location" },
    {
      id: "today",
      header: "Today",
      accessorFn: (row) => todayLabel(row.today),
      cell: ({ row }) =>
        badge(
          row.original.today?.late_status === "Late" && row.original.today.flag_type === "present"
            ? TONES.leave
            : toneFor(row.original.today?.flag_type),
          todayLabel(row.original.today)
        ),
    },
    { accessorKey: "present", header: "Present", cell: ({ getValue }) => badge(TONES.present, getValue<number>()) },
    { accessorKey: "absent", header: "Absent", cell: ({ getValue }) => badge(TONES.absent, getValue<number>()) },
    { accessorKey: "leave", header: "Leave", cell: ({ getValue }) => badge(TONES.leave, getValue<number>()) },
    {
      accessorKey: "pending",
      header: "Leave Pending",
      cell: ({ row }) => {
        const count = row.original.pending;
        const types = Object.entries(row.original.pending_breakdown ?? {}).map(([t, n]) => `${t}: ${n}`).join(", ");
        return count ? <span title={`Applied, not yet approved - ${types}`}>{badge(TONES.pending, count)}</span> : badge(TONES.neutral, 0);
      },
    },
    { accessorKey: "official", header: "Official" },
    { accessorKey: "late_in", header: "Late In" },
    { accessorKey: "early_out", header: "Early Out" },
    { accessorKey: "checkin_count", header: "Check-ins" },
    { accessorKey: "checkout_count", header: "Check-outs" },
    { accessorKey: "avg_checkin", header: "Avg Check-in", cell: ({ getValue }) => hhmm(getValue<string>()) },
    { accessorKey: "avg_checkout", header: "Avg Check-out", cell: ({ getValue }) => hhmm(getValue<string>()) },
    { accessorKey: "total_hours", header: "Total Hours" },
    { accessorKey: "avg_hours", header: "Avg Hours / Day" },
    {
      accessorKey: "attendance_percentage",
      header: "Attendance %",
      cell: ({ getValue }) => {
        const value = getValue<number | null>();
        return badge(percentTone(value), percentText(value));
      },
    },
  ];

  const dayColumns: ColumnDef<Day>[] = [
    { accessorKey: "date", header: "Date", cell: ({ getValue }) => moment(getValue<string>()).format("ddd DD-MM-YYYY") },
    { accessorKey: "checkin_time", header: "Check-in", cell: ({ getValue }) => clock(getValue<string>()) },
    { accessorKey: "checkout_time", header: "Check-out", cell: ({ getValue }) => clock(getValue<string>()) },
    { accessorKey: "worked_hours", header: "Hours" },
    {
      accessorKey: "late_status",
      header: "Check-in Mark",
      cell: ({ getValue }) => {
        const v = getValue<string>();
        return v === "-" ? "-" : badge(v === "Late" ? TONES.leave : TONES.present, v);
      },
    },
    {
      accessorKey: "early_status",
      header: "Check-out Mark",
      cell: ({ getValue }) => {
        const v = getValue<string>();
        return v === "-" ? "-" : badge(v === "Early" ? TONES.leave : TONES.present, v === "Early" ? "Early Out" : v);
      },
    },
    { accessorKey: "flag", header: "Day", cell: ({ row }) => badge(toneFor(row.original.flag_type), row.original.flag) },
    { accessorKey: "short_leave", header: "Short Leave", cell: ({ getValue }) => getValue<string | null>() ?? "-" },
  ];

  const range = `${moment(fromdate).format("DD MMM YYYY")} to ${moment(todate).format("DD MMM YYYY")}`;

  return (
    <>
      <PageMeta title="ISMO - Team Level Attendance Report" description="ISMO Admin Dashboard - Team Level Attendance Report" />
      <PageBreadcrumb pageTitle="Team Level Attendance Report" />
      <ToastContainer position="bottom-right" />
      <div className="space-y-6">
        <ComponentCard
          title={report ? `${report.section} team, ${range}` : `Team attendance, ${range}`}
          desc={
            report
              ? `${report.scope === "whole section" ? "Whole section" : `Grades ${report.scope}, plus the section's internees`}. Averages and hours are taken over days with both a check-in and a check-out and no full day of leave. Attendance % = (present + official work) / (present + official work + absent). Leave Pending = an absent day covered by a leave or official-work application not yet approved; it is not counted as absent.${report.team.shift_members ? ` ${report.team.shift_members} shift employees (NCC / Jamshoro) are counted against their shift roster: duties as present or absent, rest days not counted, and left out of the team's average check-in, check-out and hours.` : ""}`
              : undefined
          }
        >
          <div className="no-print grid grid-cols-1 gap-3 md:grid-cols-3">
            <DatePicker id="from-date-picker" defaultDate={fromdate} label="From date" placeholder="Select a date"
              onChange={(_d, value) => setFromdate(value)} />
            <DatePicker id="to-date-picker" defaultDate={todate} label="To date" placeholder="Select a date"
              onChange={(_d, value) => setTodate(value)} />
            {isAdmin && sections.length > 0 && (
              <div>
                <Label>Section (administrators)</Label>
                <Select options={sections} defaultValue="" onChange={setSectionId} />
              </div>
            )}
          </div>

          {team && (
            <>
              <div>
                <h3 className="mb-2 text-sm font-semibold text-gray-700 dark:text-gray-300">
                  Today, {moment(report!.today).format("dddd DD MMM YYYY")}
                </h3>
                <div className="grid grid-cols-2 gap-3 md:grid-cols-7">
                  {team.shift_members ? (
                    // System Operation: general duty and shift staff side by side.
                    <div className="rounded-xl border border-gray-200 bg-white p-4 dark:border-gray-800 dark:bg-white/[0.03]">
                      <div className="text-xs font-medium uppercase tracking-wide text-gray-500 dark:text-gray-400">
                        Team members <span className="normal-case text-gray-400">· {team.members}</span>
                      </div>
                      <div className="mt-1 grid grid-cols-2 divide-x divide-gray-200 dark:divide-gray-800">
                        <div className="pr-2">
                          <div className="text-2xl font-bold text-gray-800 dark:text-white/90">
                            {team.members - team.shift_members}
                          </div>
                          <div className="text-xs text-gray-500 dark:text-gray-400">General duty</div>
                        </div>
                        <div className="pl-2" title="NCC / RCC(N) / Jamshoro shift staff, counted against their roster">
                          <div className="text-2xl font-bold text-brand-600 dark:text-brand-400">{team.shift_members}</div>
                          <div className="text-xs text-gray-500 dark:text-gray-400">Shift</div>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <Tile label="Team members" value={team.members} />
                  )}
                  <Tile label="Present" value={team.today.present} tone="text-success-600" />
                  <Tile label="Late in" value={team.today.late} tone="text-warning-600" />
                  <Tile label="On leave" value={team.today.leave} tone="text-warning-600" />
                  <Tile label="Leave pending" value={team.today.pending} tone="text-orange-600"
                    hint="Applied, not yet approved" />
                  <Tile label="Official work" value={team.today.official} tone="text-blue-600" />
                  <Tile label="Absent" value={team.today.absent} tone="text-error-600"
                    hint={team.today.off ? `${team.today.off} off (holiday / weekend)` : undefined} />
                </div>
              </div>
              <div>
                <h3 className="mb-2 text-sm font-semibold text-gray-700 dark:text-gray-300">Over the range</h3>
                <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
                  <Tile label="Attendance" value={percentText(team.attendance_percentage)}
                    tone={team.attendance_percentage != null && team.attendance_percentage < 75 ? "text-error-600" : "text-success-600"} />
                  <Tile label="Avg check-in" value={hhmm(team.avg_checkin)} />
                  <Tile label="Avg check-out" value={hhmm(team.avg_checkout)} />
                  <Tile label="Avg hours / day" value={team.avg_hours} hint={`Total ${team.total_hours} h`} />
                  <Tile label="Late ins" value={team.late_in} hint={`${team.early_out} early outs`} tone="text-warning-600" />
                  <Tile label="Absent days" value={team.absent_days} hint={`${team.present_days} present days${team.pending_days ? `, ${team.pending_days} leave pending` : ""}`} tone="text-error-600" />
                </div>
              </div>
            </>
          )}

          {person && (
            <div ref={detailRef} className="rounded-2xl border border-brand-200 bg-brand-25 p-5 dark:border-brand-500/30 dark:bg-brand-500/5">
              <div className="mb-4 flex items-start justify-between gap-4">
                <div>
                  <div className="text-lg font-bold text-gray-800 dark:text-white/90">{person.name}</div>
                  <div className="text-sm text-gray-500 dark:text-gray-400">
                    {person.designation} · {person.grade} · ERP {person.erp_id}
                    {person.shift ? ` · ${person.shift} (counted against the shift roster)` : ""}
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  {badge(person.today?.late_status === "Late" && person.today.flag_type === "present" ? TONES.leave : toneFor(person.today?.flag_type),
                    `Today: ${todayLabel(person.today)}`)}
                  <button type="button" onClick={() => setSelected(null)}
                    className="rounded-lg border border-gray-300 px-3 py-1 text-sm text-gray-600 hover:bg-gray-100 dark:border-gray-700 dark:text-gray-300 dark:hover:bg-white/5">
                    Close
                  </button>
                </div>
              </div>

              <div className="mb-4 grid grid-cols-2 gap-4 rounded-xl bg-white p-4 md:grid-cols-4 dark:bg-white/[0.03]">
                <Info label="Section" value={person.section} />
                <Info label="Sub-section" value={person.sub_section} />
                <Info label="Location" value={person.location} />
                <Info label="Position" value={person.position} />
              </div>

              <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-6">
                <Tile label="Attendance" value={percentText(person.attendance_percentage)}
                  tone={person.attendance_percentage != null && person.attendance_percentage < 75 ? "text-error-600" : "text-success-600"} />
                <Tile label="Present / Absent" value={`${person.present} / ${person.absent}`}
                  hint={`${person.official} official work${person.pending ? `, ${person.pending} leave pending` : ""}`} />
                <Tile label="Avg check-in" value={hhmm(person.avg_checkin)} hint={`Earliest ${hhmm(person.first_checkin)}`} />
                <Tile label="Avg check-out" value={hhmm(person.avg_checkout)} hint={`Latest ${hhmm(person.last_checkout)}`} />
                <Tile label="Total hours" value={person.total_hours} hint={`Avg ${person.avg_hours} over ${person.hours_days} day(s)`} />
                <Tile label="Late / Early" value={`${person.late_in} / ${person.early_out}`}
                  hint={person.missing_checkout ? `${person.missing_checkout} without check-out` : "Check-ins " + person.checkin_count + ", outs " + person.checkout_count}
                  tone="text-warning-600" />
              </div>

              {(person.leave > 0 || person.short_leaves > 0) && (
                <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
                  <span className="font-medium text-gray-700 dark:text-gray-300">Leave in range:</span>
                  {Object.entries(person.leave_breakdown).map(([type, count]) => (
                    <span key={type}>{badge(TONES.leave, `${type}: ${count}`)}</span>
                  ))}
                  {person.short_leaves > 0 && badge(TONES.leave, `Short leaves: ${person.short_leaves}`)}
                </div>
              )}

              {person.pending > 0 && (
                <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
                  <span className="font-medium text-gray-700 dark:text-gray-300">Leave pending approval (not counted as absent):</span>
                  {Object.entries(person.pending_breakdown).map(([type, count]) => (
                    <span key={type}>{badge(TONES.pending, `${type}: ${count}`)}</span>
                  ))}
                </div>
              )}

              <EnhancedDataTable<Day>
                data={person.days}
                columns={dayColumns}
                pageSize={31}
                getExportHeaders={() => ["Date", "Check-in", "Check-out", "Hours", "Check-in Mark", "Check-out Mark", "Day", "Short Leave"]}
                getExportRows={(rows) =>
                  rows.map((d) => [d.date, clock(d.checkin_time), clock(d.checkout_time), d.worked_hours,
                    d.late_status, d.early_status, d.flag, d.short_leave ?? "-"])
                }
              />
            </div>
          )}

          <div className="print-area">
            <div className="print-only mb-3 border-b border-gray-300 pb-2 text-center">
              <div className="text-[13pt] font-bold">Independent System &amp; Market Operator (ISMO)</div>
              <div className="text-[10pt] font-semibold">Team Level Attendance Report - {report?.section}</div>
              <div className="text-[7pt] text-gray-600">
                {range} · Generated {moment().format("DD-MMM-YYYY HH:mm")}
              </div>
            </div>
            <h3 className="mb-2 text-sm font-semibold text-gray-700 dark:text-gray-300">
              Team members ({employees.length}) - click a name for their details
            </h3>
            <EnhancedDataTable<Employee>
              data={employees}
              columns={columns}
              fromdate={fromdate}
              todate={todate}
              printable
              pageSize={25}
              getExportHeaders={() => [
                "ERP ID", "Name", "Designation", "Grade", "Section", "Shift", "Sub-section", "Location", "Today",
                "Present", "Absent", "Leave", "Leave Pending", "Official Work", "Late In", "Early Out", "Check-ins", "Check-outs",
                "Avg Check-in", "Avg Check-out", "Total Hours", "Avg Hours / Day", "Attendance %",
              ]}
              getExportRows={(rows) =>
                rows.map((e) => [
                  e.erp_id, e.name, e.designation, e.grade, e.section, e.shift ?? "-", e.sub_section, e.location, todayLabel(e.today),
                  e.present, e.absent, e.leave, e.pending, e.official, e.late_in, e.early_out, e.checkin_count, e.checkout_count,
                  hhmm(e.avg_checkin), hhmm(e.avg_checkout), e.total_hours, e.avg_hours, percentText(e.attendance_percentage),
                ])
              }
            />
          </div>
        </ComponentCard>
      </div>
    </>
  );
}
