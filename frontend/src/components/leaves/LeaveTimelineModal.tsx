import { useEffect, useState } from "react";
import moment from "moment";
import axios from "../../api/axios";
import { Modal } from "../ui/modal";

/**
 * Where a leave has been and where it is now: applied -> forwarded ... ->
 * pending with / approved / rejected, with each officer's profile, the time of
 * each step and the remarks given.
 */

type Person = { erp_id: number; name: string; designation: string; grade: string; section: string };

type Step = {
  action: "applied" | "forwarded" | "edited" | "approved" | "rejected" | "cancelled" | "pending";
  actor?: Person | null;
  from?: Person | null;
  to?: Person | null;
  at?: string | null;
  since?: string | null;
  remarks?: string;
};

type Timeline = {
  leave: { id: number; leave_type: string; status: string; start_date: string; end_date: string; applicant: Person };
  steps: Step[];
  complete_history: boolean;
};

const authHeaders = () => {
  const token = localStorage.getItem("token");
  return token ? { Authorization: `Bearer ${token}` } : undefined;
};

const when = (value?: string | null) => (value ? moment(value).format("DD MMM YYYY, hh:mm A") : "Time not recorded");

const TONE: Record<Step["action"], { dot: string; label: string }> = {
  applied: { dot: "bg-brand-500", label: "Applied" },
  forwarded: { dot: "bg-blue-light-500", label: "Forwarded" },
  edited: { dot: "bg-gray-400", label: "Edited" },
  approved: { dot: "bg-success-500", label: "Approved" },
  rejected: { dot: "bg-error-500", label: "Rejected" },
  cancelled: { dot: "bg-gray-500", label: "Cancelled" },
  pending: { dot: "bg-warning-500 animate-pulse", label: "Pending" },
};

function Profile({ person }: { person?: Person | null }) {
  if (!person) return <span className="text-gray-400">-</span>;
  return (
    <span>
      <span className="font-medium text-gray-800 dark:text-white/90">{person.name}</span>
      <span className="text-gray-500 dark:text-gray-400">
        {" "}
        (ERP {person.erp_id}){person.designation ? ` · ${person.designation}` : ""}
        {person.grade ? `, ${person.grade}` : ""}
        {person.section ? ` · ${person.section}` : ""}
      </span>
    </span>
  );
}

function describe(step: Step) {
  switch (step.action) {
    case "applied":
      return (
        <>
          <Profile person={step.actor} /> applied and sent it to <Profile person={step.to} />
        </>
      );
    case "forwarded":
      return (
        <>
          <Profile person={step.actor} /> forwarded it to <Profile person={step.to} />
        </>
      );
    case "edited":
      return (
        <>
          Corrected by <Profile person={step.actor} />
        </>
      );
    case "approved":
    case "rejected":
      return (
        <>
          {step.action === "approved" ? "Approved" : "Rejected"} by <Profile person={step.actor} />
        </>
      );
    case "cancelled":
      return (
        <>
          Cancelled before approval by <Profile person={step.actor} />
        </>
      );
    default:
      return (
        <>
          Waiting for <Profile person={step.actor} />
        </>
      );
  }
}

export default function LeaveTimelineModal({ leaveId, onClose }: { leaveId: number | null; onClose: () => void }) {
  const [data, setData] = useState<Timeline | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    setData(null);
    setProblem(null);
    if (!leaveId) return;
    let cancelled = false;
    axios
      .get(`/leaves/timeline/${leaveId}/`, { headers: authHeaders() })
      .then((response) => !cancelled && setData(response.data))
      .catch((error) => !cancelled && setProblem(error?.response?.data?.error ?? "Could not load the leave's progress"));
    return () => {
      cancelled = true;
    };
  }, [leaveId]);

  if (!leaveId) return null;

  const steps = data?.steps ?? [];
  // Applied -> (forwarded) -> decision; progress is how far along that path it is.
  const path = steps.filter((s) => s.action !== "edited");
  const done = path.filter((s) => s.action !== "pending").length;
  const progress = path.length ? Math.round((done / path.length) * 100) : 0;
  const last = steps[steps.length - 1];

  return (
    <Modal isOpen onClose={onClose} className="max-w-[680px] m-4">
      <div className="p-6 sm:p-8">
        <h4 className="mb-1 text-xl font-semibold text-gray-800 dark:text-white/90">Leave progress</h4>
        {data && (
          <p className="mb-4 text-sm text-gray-500 dark:text-gray-400">
            {data.leave.applicant?.name} · {data.leave.leave_type} ·{" "}
            {data.leave.start_date === data.leave.end_date
              ? moment(data.leave.start_date).format("DD MMM YYYY")
              : `${moment(data.leave.start_date).format("DD MMM YYYY")} – ${moment(data.leave.end_date).format("DD MMM YYYY")}`}
          </p>
        )}

        {problem && <p className="text-sm text-error-500">{problem}</p>}
        {!data && !problem && <p className="py-6 text-center text-sm text-gray-400">Loading...</p>}

        {data && (
          <>
            <div className="mb-6">
              <div className="mb-1 flex justify-between text-xs text-gray-500 dark:text-gray-400">
                <span>Applied</span>
                <span className="font-medium capitalize">
                  {last?.action === "pending" ? `Pending with ${last.actor?.name ?? "approver"}` : data.leave.status}
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-gray-100 dark:bg-gray-800">
                <div
                  className={`h-full rounded-full ${
                    data.leave.status === "rejected" ? "bg-error-500" : data.leave.status === "cancelled" ? "bg-gray-400" : last?.action === "pending" ? "bg-warning-500" : "bg-success-500"
                  }`}
                  style={{ width: `${progress}%` }}
                />
              </div>
            </div>

            <ol className="relative ml-2 border-l border-gray-200 dark:border-gray-700">
              {steps.map((step, index) => (
                <li key={index} className="mb-6 ml-6 last:mb-0">
                  <span className={`absolute -left-[7px] mt-1.5 h-3.5 w-3.5 rounded-full ring-4 ring-white dark:ring-gray-900 ${TONE[step.action].dot}`} />
                  <div className="text-xs font-semibold uppercase tracking-wide text-gray-500 dark:text-gray-400">
                    {TONE[step.action].label}
                    <span className="ml-2 font-normal normal-case tracking-normal">
                      {step.action === "pending"
                        ? `since ${when(step.since)}${step.since ? ` (${moment(step.since).fromNow(true)})` : ""}`
                        : when(step.at)}
                    </span>
                  </div>
                  <div className="mt-1 text-sm">{describe(step)}</div>
                  {step.remarks ? (
                    <div className="mt-1 rounded-lg bg-gray-50 px-3 py-2 text-sm text-gray-700 dark:bg-white/5 dark:text-gray-300">
                      {step.action === "applied" ? "Reason: " : step.action === "edited" ? "" : "Remarks: "}
                      {step.remarks}
                    </div>
                  ) : null}
                </li>
              ))}
            </ol>

            {!data.complete_history && (
              <p className="mt-5 text-xs text-gray-400">
                This leave was applied before tracking began, so any earlier forwarding is not shown.
              </p>
            )}
          </>
        )}
      </div>
    </Modal>
  );
}
