import { useCallback, useEffect, useMemo, useState } from "react";
import moment from "moment";
import { ColumnDef } from "@tanstack/react-table";
import { ToastContainer, toast } from "react-toastify";
import PageBreadcrumb from "../../components/common/PageBreadCrumb";
import ComponentCard from "../../components/common/ComponentCard";
import PageMeta from "../../components/common/PageMeta";
import EnhancedDataTable from "../../components/tables/DataTables/DataTableOne";
import DateField from "../../components/form/DateField";
import Label from "../../components/form/Label";
import Select from "../../components/form/Select";
import TextArea from "../../components/form/input/TextArea";
import Button from "../../components/ui/button/Button";
import { Modal } from "../../components/ui/modal";
import LeaveTimelineModal from "../../components/leaves/LeaveTimelineModal";
import axios from "../../api/axios";

/**
 * All Leaves Report: every employee's leaves and official work, with Edit and
 * Delete.
 *
 * Only the leave administrator (ERP 546) can open it; the server refuses
 * everyone else (leaves/admin_report.py). Leave edits are recorded on the
 * leave's Track log, and the database keeps a copy of every edited or deleted
 * row (leaves and official work alike).
 */

type Kind = "leave" | "official";

type Row = {
  kind: Kind;
  id: number;
  erp_id: number;
  name: string;
  section: string;
  designation: string;
  grade: string;
  active: boolean;
  leave_type: string;
  start_date: string;
  end_date: string;
  start_time: string | null;
  end_time: string | null;
  short_leave_hours: string | null;
  total_days: number;
  reason: string;
  status: string;
  head_erpid: number | null;
  head_name: string;
  created_at: string | null;
  remarks: string;
  decided_by_name: string;
  decided_at: string | null;
};

type Draft = {
  kind: Kind;
  id: number;
  leave_type: string;
  start_date: string;
  end_date: string;
  start_time: string;
  end_time: string;
  status: string;
  head_erpid: string;
  reason: string;
  remarks: string;
};

const SHORT_LEAVE = "short leave";

const authHeaders = () => {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : undefined;
};

const errorText = (error: unknown, fallback: string) => {
  const data = (error as { response?: { data?: { error?: string; errors?: Record<string, string> } } })?.response?.data;
  return data?.error ?? (data?.errors ? Object.values(data.errors).join(" ") : fallback);
};

const statusTone = (status: string) =>
  status === "approved"
    ? "bg-success-50 text-success-600 dark:bg-success-500/15 dark:text-success-500"
    : status === "rejected"
    ? "bg-error-50 text-error-600 dark:bg-error-500/15 dark:text-error-500"
    : status === "cancelled"
    ? "bg-gray-100 text-gray-600 dark:bg-white/5 dark:text-gray-400"
    : "bg-warning-50 text-warning-600 dark:bg-warning-500/15 dark:text-warning-500";

const STATUS_OPTIONS = [
  { value: "all", label: "All statuses" },
  { value: "pending", label: "Pending" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
  { value: "cancelled", label: "Cancelled" },
];

const KIND_OPTIONS = [
  { value: "all", label: "Leaves and official work" },
  { value: "leave", label: "Leaves only" },
  { value: "official", label: "Official work only" },
];

const rowKey = (row: { kind: Kind; id: number }) => `${row.kind}-${row.id}`;

const fyStart = () => {
  const today = moment();
  const year = today.month() >= 6 ? today.year() : today.year() - 1;
  return `${year}-07-01`;
};
const fyEnd = () => `${Number(fyStart().slice(0, 4)) + 1}-06-30`;

export default function AllLeavesReport() {
  const [fromDate, setFromDate] = useState(fyStart());
  const [toDate, setToDate] = useState(fyEnd());
  const [section, setSection] = useState("all");
  const [status, setStatus] = useState("all");
  const [leaveType, setLeaveType] = useState("all");
  const [kind, setKind] = useState("all");
  const [officialTypes, setOfficialTypes] = useState<string[]>([]);
  const [sections, setSections] = useState<{ value: string; label: string }[]>([{ value: "all", label: "All sections" }]);
  const [leaveTypes, setLeaveTypes] = useState<string[]>([]);
  const [rows, setRows] = useState<Row[]>([]);
  const [loading, setLoading] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const [draft, setDraft] = useState<Draft | null>(null);
  const [draftRow, setDraftRow] = useState<Row | null>(null);
  const [saving, setSaving] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<Row | null>(null);
  const [trackId, setTrackId] = useState<number | null>(null);

  useEffect(() => {
    axios
      .get("/sections/get/")
      .then((response) =>
        setSections([
          { value: "all", label: "All sections" },
          ...(Array.isArray(response.data) ? response.data : []).map((item: { id: number; name: string }) => ({
            value: String(item.id),
            label: item.name,
          })),
        ])
      )
      .catch(() => undefined);
    axios
      .get("/leaves/types/")
      .then((response) =>
        setLeaveTypes((response.data?.leave_types ?? []).map((t: { leave_type: string }) => t.leave_type))
      )
      .catch(() => undefined);
  }, []);

  // `quiet` refreshes without blanking the table, so it stays on its page.
  const load = useCallback(
    async (quiet = false) => {
      if (!fromDate || !toDate) return;
      if (!quiet) setLoading(true);
      try {
        const response = await axios.post(
          "/leaves/all-leaves/",
          { fromdate: fromDate, todate: toDate, section, status, leave_type: leaveType, kind },
          { headers: authHeaders() }
        );
        setRows(response.data?.rows ?? []);
        setOfficialTypes(response.data?.official_work_types ?? []);
        setProblem(null);
      } catch (error) {
        setRows([]);
        setProblem(errorText(error, "The report could not be loaded"));
      } finally {
        if (!quiet) setLoading(false);
      }
    },
    [fromDate, toDate, section, status, leaveType, kind]
  );

  useEffect(() => {
    load();
  }, [load]);

  const openEdit = (row: Row) => {
    setEditError(null);
    setDraftRow(row);
    setDraft({
      kind: row.kind,
      id: row.id,
      leave_type: row.leave_type,
      start_date: row.start_date,
      end_date: row.end_date,
      start_time: row.start_time ?? "",
      end_time: row.end_time ?? "",
      status: row.status || "pending",
      head_erpid: row.head_erpid ? String(row.head_erpid) : "",
      reason: row.reason,
      remarks: row.remarks,
    });
  };

  const saveEdit = async () => {
    if (!draft) return;
    setSaving(true);
    setEditError(null);
    try {
      const response = await axios.post(
        "/leaves/admin-edit/",
        { ...draft, head_erpid: draft.head_erpid ? Number(draft.head_erpid) : 0 },
        { headers: authHeaders() }
      );
      const changed: string[] = response.data?.changed ?? [];
      const noun = draft.kind === "official" ? "Official work" : "Leave";
      toast.success(changed.length ? `${noun} updated` : "Nothing was changed");
      setDraft(null);
      if (changed.length) load(true);
    } catch (error) {
      setEditError(errorText(error, "The leave could not be saved"));
    } finally {
      setSaving(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleting) return;
    setSaving(true);
    try {
      await axios.post("/leaves/admin-delete/", { id: deleting.id, kind: deleting.kind }, { headers: authHeaders() });
      setRows((current) => current.filter((row) => rowKey(row) !== rowKey(deleting)));
      toast.success(deleting.kind === "official" ? "Official work deleted" : "Leave deleted");
      setDeleting(null);
    } catch (error) {
      toast.error(errorText(error, "The leave could not be deleted"));
    } finally {
      setSaving(false);
    }
  };

  // Filter choices cover both; the edit dialog offers only the record's own kind.
  const typeOptions = useMemo(() => {
    const names = new Set([...leaveTypes, ...officialTypes]);
    rows.forEach((row) => row.leave_type && names.add(row.leave_type));
    return [...names].sort().map((name) => ({ value: name, label: name }));
  }, [leaveTypes, officialTypes, rows]);
  const editTypeOptions = useMemo(() => {
    if (!draft) return [];
    const names = new Set(draft.kind === "official" ? officialTypes : leaveTypes);
    rows.forEach((row) => row.kind === draft.kind && row.leave_type && names.add(row.leave_type));
    return [...names].sort().map((name) => ({ value: name, label: name }));
  }, [draft, leaveTypes, officialTypes, rows]);

  const counts = useMemo(
    () => ({
      total: rows.length,
      pending: rows.filter((r) => r.status === "pending").length,
      approved: rows.filter((r) => r.status === "approved").length,
      rejected: rows.filter((r) => r.status === "rejected").length,
      cancelled: rows.filter((r) => r.status === "cancelled").length,
      official: rows.filter((r) => r.kind === "official").length,
      employees: new Set(rows.map((r) => r.erp_id)).size,
    }),
    [rows]
  );

  const period = (row: Row) =>
    row.start_date === row.end_date
      ? moment(row.start_date).format("DD MMM YYYY")
      : `${moment(row.start_date).format("DD MMM YYYY")} – ${moment(row.end_date).format("DD MMM YYYY")}`;

  const columns: ColumnDef<Row>[] = [
    { accessorKey: "erp_id", header: "ERP ID" },
    {
      accessorKey: "name",
      header: "Name",
      cell: ({ row }) => (
        <div className="leading-tight">
          <div className="font-medium text-gray-800 dark:text-white/90">{row.original.name}</div>
          <div className="text-xs text-gray-500">
            {row.original.designation}
            {row.original.grade ? `, ${row.original.grade}` : ""}
            {row.original.active ? "" : " · inactive"}
          </div>
        </div>
      ),
    },
    { accessorKey: "section", header: "Section" },
    {
      id: "kind",
      header: "Record",
      accessorFn: (row) => (row.kind === "official" ? "Official work" : "Leave"),
      cell: ({ row }) => (
        <span
          className={`inline-flex whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ${
            row.original.kind === "official"
              ? "bg-blue-light-50 text-blue-light-600 dark:bg-blue-light-500/15 dark:text-blue-light-400"
              : "bg-gray-100 text-gray-700 dark:bg-white/5 dark:text-gray-300"
          }`}
        >
          {row.original.kind === "official" ? "Official work" : "Leave"}
        </span>
      ),
    },
    { accessorKey: "leave_type", header: "Type" },
    {
      id: "period",
      header: "Period",
      accessorFn: (row) => `${row.start_date} ${row.end_date}`,
      cell: ({ row }) => (
        <div className="whitespace-nowrap leading-tight">
          <div>{period(row.original)}</div>
          <div className="text-xs text-gray-500">
            {row.original.start_time && row.original.end_time
              ? `${row.original.start_time} – ${row.original.end_time}${
                  row.original.short_leave_hours ? ` (${row.original.short_leave_hours} hrs)` : ""
                }`
              : `${row.original.total_days} day${row.original.total_days === 1 ? "" : "s"}`}
          </div>
        </div>
      ),
    },
    {
      accessorKey: "created_at",
      header: "Applied On",
      cell: ({ getValue }) => {
        const value = getValue<string | null>();
        return value ? <span className="whitespace-nowrap">{moment(value).format("DD MMM YYYY, hh:mm A")}</span> : "-";
      },
    },
    {
      accessorKey: "reason",
      header: "Reason",
      cell: ({ getValue }) => (
        <div className="max-w-56 truncate" title={getValue<string>()}>
          {getValue<string>() || "-"}
        </div>
      ),
    },
    {
      accessorKey: "head_name",
      header: "Approver",
      cell: ({ row }) =>
        row.original.head_erpid ? (
          <div className="leading-tight">
            <div>{row.original.head_name || "-"}</div>
            <div className="text-xs text-gray-500">ERP {row.original.head_erpid}</div>
          </div>
        ) : (
          "-"
        ),
    },
    {
      accessorKey: "status",
      header: "Status",
      cell: ({ getValue }) => (
        <span className={`inline-flex rounded-full px-3 py-0.5 text-xs font-semibold capitalize ${statusTone(getValue<string>())}`}>
          {getValue<string>() || "-"}
        </span>
      ),
    },
    {
      accessorKey: "remarks",
      header: "Remarks",
      cell: ({ row }) =>
        row.original.remarks ? (
          <div className="max-w-56 leading-snug">
            <div>{row.original.remarks}</div>
            {row.original.decided_by_name && <div className="text-xs text-gray-500">{row.original.decided_by_name}</div>}
          </div>
        ) : (
          "-"
        ),
    },
    {
      id: "actions",
      header: "Actions",
      cell: ({ row }) => (
        <div className="flex gap-2 whitespace-nowrap">
          <Button size="xs" variant="primary" onClick={() => openEdit(row.original)}>
            Edit
          </Button>
          <button
            type="button"
            onClick={() => setDeleting(row.original)}
            className="rounded-lg bg-error-500 px-3 py-1 text-xs font-medium text-white hover:bg-error-600"
          >
            Delete
          </button>
          {/* Official work has no tracking log. */}
          {row.original.kind === "leave" && (
            <button
              type="button"
              onClick={() => setTrackId(row.original.id)}
              className="rounded-lg border border-brand-200 px-3 py-1 text-xs font-medium text-brand-600 hover:bg-brand-50 dark:border-brand-500/30 dark:text-brand-400"
            >
              Track
            </button>
          )}
        </div>
      ),
    },
  ];

  const isOfficial = draft?.kind === "official";
  const isShort = !isOfficial && draft?.leave_type.toLowerCase() === SHORT_LEAVE;
  const inputClass =
    "h-11 w-full rounded-lg border border-gray-300 bg-transparent px-4 text-sm text-gray-800 focus:border-brand-300 focus:outline-none dark:border-gray-700 dark:text-white/90";

  return (
    <>
      <PageMeta title="ISMO - All Leaves Report" description="ISMO Admin Dashboard - all employees' leaves with edit and delete" />
      <PageBreadcrumb pageTitle="All Leaves Report" />
      <ToastContainer position="bottom-right" />
      <div className="space-y-6">
        <ComponentCard
          title="All Leaves Report"
          desc="Every employee's leaves and official work that overlap the chosen dates. Edit corrects a record's details or status; Delete removes it. Both are recorded."
        >
          <div className="mb-4 grid grid-cols-1 gap-4 md:grid-cols-3 xl:grid-cols-6">
            <div>
              <Label htmlFor="al-from">From</Label>
              <DateField id="al-from" value={fromDate} onChange={setFromDate} placeholder="From date" />
            </div>
            <div>
              <Label htmlFor="al-to">To</Label>
              <DateField id="al-to" value={toDate} minDate={fromDate || undefined} onChange={setToDate} placeholder="To date" />
            </div>
            <div>
              <Label>Section</Label>
              <Select options={sections} value={section} onChange={setSection} placeholder="All sections" className="dark:bg-dark-900" />
            </div>
            <div>
              <Label>Record</Label>
              <Select options={KIND_OPTIONS} value={kind} onChange={setKind} placeholder="Leaves and official work" className="dark:bg-dark-900" />
            </div>
            <div>
              <Label>Type</Label>
              <Select
                options={[{ value: "all", label: "All types" }, ...typeOptions]}
                value={leaveType}
                onChange={setLeaveType}
                placeholder="All types"
                className="dark:bg-dark-900"
              />
            </div>
            <div>
              <Label>Status</Label>
              <Select options={STATUS_OPTIONS} value={status} onChange={setStatus} placeholder="All statuses" className="dark:bg-dark-900" />
            </div>
          </div>

          {problem && (
            <p className="mb-4 rounded-lg border border-warning-200 bg-warning-50 px-4 py-3 text-sm text-warning-700 dark:border-warning-500/30 dark:bg-warning-500/10 dark:text-warning-400">
              {problem}
            </p>
          )}

          <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
            {[
              ["Records", counts.total],
              ["Official work", counts.official],
              ["Employees", counts.employees],
              ["Pending", counts.pending],
              ["Approved", counts.approved],
              ["Rejected", counts.rejected],
              ["Cancelled", counts.cancelled],
            ].map(([label, value]) => (
              <div key={label} className="rounded-xl border border-gray-200 px-4 py-3 dark:border-gray-800">
                <div className="text-xs text-gray-500 dark:text-gray-400">{label}</div>
                <div className="mt-1 text-lg font-semibold text-gray-800 dark:text-white/90">{loading ? "…" : value}</div>
              </div>
            ))}
          </div>

          {loading ? (
            <p className="py-8 text-center text-sm text-gray-400">Loading…</p>
          ) : (
            <EnhancedDataTable<Row>
              data={rows}
              columns={columns}
              keepPageOnDataChange
              pageSize={20}
              fromdate={fromDate}
              todate={toDate}
              getExportHeaders={() => [
                "ERP ID", "Name", "Designation", "Grade", "Section", "Record", "Type", "Start Date", "End Date",
                "Time", "Days", "Applied On", "Reason", "Approver ERP", "Approver", "Status", "Remarks",
              ]}
              getExportRows={(data) =>
                data.map((r) => [
                  r.erp_id, r.name, r.designation, r.grade, r.section,
                  r.kind === "official" ? "Official work" : "Leave", r.leave_type, r.start_date, r.end_date,
                  r.start_time && r.end_time ? `${r.start_time} - ${r.end_time}` : "", r.total_days,
                  r.created_at ? moment(r.created_at).format("DD-MM-YYYY HH:mm") : "", r.reason,
                  r.head_erpid ?? "", r.head_name, r.status, r.remarks,
                ])
              }
            />
          )}
        </ComponentCard>
      </div>

      {draft && draftRow && (
        <Modal isOpen onClose={() => !saving && setDraft(null)} className="max-w-[640px] m-4">
          <div className="max-h-[85vh] overflow-y-auto p-6 sm:p-8">
            <h4 className="mb-1 text-xl font-semibold text-gray-800 dark:text-white/90">
              {isOfficial ? "Edit official work" : "Edit leave"}
            </h4>
            <p className="mb-5 text-sm text-gray-500 dark:text-gray-400">
              {draftRow.name} (ERP {draftRow.erp_id}) · {draftRow.section}
            </p>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <Label>{isOfficial ? "Official work type" : "Leave type"}</Label>
                <Select
                  options={editTypeOptions}
                  value={draft.leave_type}
                  onChange={(value) => setDraft({ ...draft, leave_type: value })}
                  placeholder={isOfficial ? "Official work type" : "Leave type"}
                  className="dark:bg-dark-900"
                />
              </div>
              <div>
                <Label>Status</Label>
                <Select
                  options={STATUS_OPTIONS.slice(1)}
                  value={draft.status}
                  onChange={(value) => setDraft({ ...draft, status: value })}
                  placeholder="Status"
                  className="dark:bg-dark-900"
                />
              </div>
              <div>
                <Label htmlFor="edit-start">Start date</Label>
                <DateField
                  id="edit-start"
                  value={draft.start_date}
                  onChange={(value) => setDraft({ ...draft, start_date: value, end_date: isShort ? value : draft.end_date })}
                />
              </div>
              <div>
                <Label htmlFor="edit-end">End date</Label>
                <DateField
                  id="edit-end"
                  value={draft.end_date}
                  minDate={draft.start_date || undefined}
                  disabled={isShort}
                  onChange={(value) => setDraft({ ...draft, end_date: value })}
                />
              </div>
              {isShort && (
                <>
                  <div>
                    <Label htmlFor="edit-st">From time</Label>
                    <input id="edit-st" type="time" className={inputClass} value={draft.start_time} onChange={(e) => setDraft({ ...draft, start_time: e.target.value })} />
                  </div>
                  <div>
                    <Label htmlFor="edit-et">To time</Label>
                    <input id="edit-et" type="time" className={inputClass} value={draft.end_time} onChange={(e) => setDraft({ ...draft, end_time: e.target.value })} />
                  </div>
                </>
              )}
              <div className="sm:col-span-2">
                <Label htmlFor="edit-head">Approver ERP ID</Label>
                <input
                  id="edit-head"
                  inputMode="numeric"
                  className={inputClass}
                  value={draft.head_erpid}
                  onChange={(e) => setDraft({ ...draft, head_erpid: e.target.value.replace(/\D/g, "") })}
                  placeholder="ERP ID of the approving officer"
                />
              </div>
              <div className="sm:col-span-2">
                <Label htmlFor="edit-reason">Reason</Label>
                <TextArea id="edit-reason" rows={2} value={draft.reason} onChange={(value) => setDraft({ ...draft, reason: value })} placeholder="Employee's reason" />
              </div>
              {!isOfficial && (
              <div className="sm:col-span-2">
                <Label htmlFor="edit-remarks">
                  Approver remarks {draft.status === "rejected" && <span className="text-error-500">* required when rejected</span>}
                </Label>
                <TextArea
                  id="edit-remarks"
                  rows={2}
                  value={draft.remarks}
                  onChange={(value) => setDraft({ ...draft, remarks: value })}
                  placeholder={draft.status === "rejected" ? "Why the leave is rejected" : "Remarks shown with the decision"}
                  error={draft.status === "rejected" && draft.remarks.trim().length < 3}
                />
              </div>
              )}
            </div>
            {editError && <p className="mt-3 text-sm text-error-500">{editError}</p>}
            <div className="mt-6 flex justify-end gap-3">
              <Button size="sm" variant="outline" onClick={() => setDraft(null)} disabled={saving}>
                Cancel
              </Button>
              <Button size="sm" variant="primary" onClick={saveEdit} disabled={saving}>
                {saving ? "Saving..." : "Save changes"}
              </Button>
            </div>
          </div>
        </Modal>
      )}

      {deleting && (
        <Modal isOpen onClose={() => !saving && setDeleting(null)} className="max-w-[480px] m-4">
          <div className="p-6 sm:p-8">
            <h4 className="mb-2 text-xl font-semibold text-gray-800 dark:text-white/90">
              {deleting.kind === "official" ? "Delete this official work?" : "Delete this leave?"}
            </h4>
            <p className="text-sm text-gray-600 dark:text-gray-400">
              {deleting.name} (ERP {deleting.erp_id}) · {deleting.leave_type} · {period(deleting)} ·{" "}
              <span className="capitalize">{deleting.status}</span>
            </p>
            <p className="mt-3 text-sm text-gray-500 dark:text-gray-400">
              {deleting.kind === "official"
                ? "It will disappear from the employee's official work and every report. A copy is kept in the database log."
                : "It will disappear from the employee's leaves and every report, and their balance will be restored. A copy is kept in the database log."}
            </p>
            <div className="mt-6 flex justify-end gap-3">
              <Button size="sm" variant="outline" onClick={() => setDeleting(null)} disabled={saving}>
                Cancel
              </Button>
              <button
                type="button"
                onClick={confirmDelete}
                disabled={saving}
                className="rounded-lg bg-error-500 px-4 py-2 text-sm font-medium text-white hover:bg-error-600 disabled:opacity-50"
              >
                {saving ? "Deleting..." : deleting.kind === "official" ? "Delete official work" : "Delete leave"}
              </button>
            </div>
          </div>
        </Modal>
      )}

      <LeaveTimelineModal leaveId={trackId} onClose={() => setTrackId(null)} />
    </>
  );
}
