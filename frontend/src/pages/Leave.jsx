import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { StationSelect } from "../shared";
import { Card, ErrorNote, Field, Modal, Page, ReasonDialog, Status, Table, fmt, useAction, useLoad } from "../ui";

export function useLeaveTypes() {
  return useLoad(() => api.get("/api/leave-types"), []).data || [];
}

export default function Leave() {
  const { can } = useAuth();
  const run = useAction();
  const [station, setStation] = useState("");
  const [status, setStatus] = useState("pending");
  const [mineOnly, setMineOnly] = useState(false);
  const [applying, setApplying] = useState(false);
  const [rejecting, setRejecting] = useState(null);
  const { data, error, reload } = useLoad(() => api.get("/api/leave", { station_id: station, status }), [station, status], { poll: 30000 });
  const rows = mineOnly ? data?.filter((r) => r.can_decide) : data;
  const waiting = data?.filter((r) => r.can_decide).length || 0;

  return (
    <Page title="Leave" actions={can("leave.write") && <button className="btn primary" onClick={() => setApplying(true)}>+ Record leave</button>}>
      <Card>
        <div className="row" style={{ marginBottom: 12 }}>
          <StationSelect value={station} onChange={setStation} />
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">Any status</option>
            {["pending", "approved", "rejected", "cancelled"].map((s) => <option key={s} value={s}>{s[0].toUpperCase() + s.slice(1)}</option>)}
          </select>
          <label className="row" style={{ gap: 4 }}>
            <input type="checkbox" checked={mineOnly} onChange={(e) => setMineOnly(e.target.checked)} />
            Only what I can approve {waiting > 0 && <span className="badge warn">{waiting}</span>}
          </label>
          <span className="muted">Requests go to the staff member’s reporting manager (set on the staff page). Head-office admins can step in.</span>
        </div>
        <ErrorNote error={error} />
        <Table
          rows={rows}
          empty="No leave requests"
          columns={[
            { title: "Staff", render: (r) => <>{r.staff_name} <span className="muted">{r.employee_code}</span></> },
            { title: "Type", key: "leave_type_name" },
            { title: "Dates", render: (r) => (r.start_date === r.end_date ? r.start_date : `${r.start_date} → ${r.end_date}`) },
            { title: "Days", render: (r) => r.days },
            { title: "Reason", render: (r) => r.reason || "" },
            { title: "Manager", render: (r) => r.approver_name || <span className="muted">none (branch approvers)</span> },
            { title: "Status", render: (r) => <Status value={r.status} /> },
            { title: "Decided", render: (r) => (r.decided_by_name ? <span title={r.decision_note || ""}>{r.decided_by_name}<div className="muted">{fmt.dt(r.decided_at)}</div></span> : "") },
            { title: "Via", key: "applied_via" },
            {
              title: "",
              render: (r) => (
                <span className="row">
                  {r.can_decide && <button className="btn small" onClick={() => run(async () => { await api.post(`/api/leave/${r.id}/decide`, { status: "approved" }); reload(); }, "Approved")}>Approve</button>}
                  {r.can_decide && <button className="btn small danger" onClick={() => setRejecting(r)}>Reject</button>}
                  {can("leave.approve") && r.status === "approved" && !r.reconciled && <button className="btn small" onClick={() => run(async () => { await api.post(`/api/leave/${r.id}/reconcile`); reload(); }, "Marked reconciled")}>Reconcile</button>}
                </span>
              ),
            },
          ]}
        />
      </Card>
      {applying && <Apply onClose={() => setApplying(false)} onDone={reload} defaultStation={station} />}
      {rejecting && <ReasonDialog danger minLength={3} title="Reject leave" confirmLabel="Reject" onClose={() => setRejecting(null)}
        onSubmit={(reason) => run(async () => { await api.post(`/api/leave/${rejecting.id}/decide`, { status: "rejected", reason }); reload(); }, "Rejected")} />}
    </Page>
  );
}

function Apply({ onClose, onDone, defaultStation }) {
  const run = useAction();
  const types = useLeaveTypes();
  const [station, setStation] = useState(defaultStation);
  const staff = useLoad(() => api.get("/api/staff", { station_id: station, limit: 500 }), [station]).data?.items || [];
  const [f, setF] = useState({ staff_id: "", leave_type: "casual", start_date: "", end_date: "", reason: "" });
  const balance = useLoad(() => (f.staff_id ? api.get(`/api/leave/balance/${f.staff_id}`) : null), [f.staff_id]).data;
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const bal = balance?.find((b) => b.code === f.leave_type);
  return (
    <Modal title="Record leave" onClose={onClose}>
      <Field label="Branch"><StationSelect value={station} onChange={setStation} /></Field>
      <Field label="Staff"><select value={f.staff_id} onChange={set("staff_id")}><option value="">Select…</option>{staff.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.employee_code})</option>)}</select></Field>
      <Field label="Type" hint={bal ? (bal.remaining === null ? "No yearly limit" : `${bal.remaining} of ${bal.annual_quota} day(s) left this year`) : undefined}>
        <select value={f.leave_type} onChange={set("leave_type")}>{types.map((t) => <option key={t.code} value={t.code}>{t.name}</option>)}</select>
      </Field>
      <div className="form-grid">
        <Field label="From"><input type="date" value={f.start_date} onChange={set("start_date")} /></Field>
        <Field label="To"><input type="date" value={f.end_date} onChange={set("end_date")} /></Field>
      </div>
      <Field label={types.find((t) => t.code === f.leave_type)?.requires_reason ? "Reason (required)" : "Reason"}><input value={f.reason} onChange={set("reason")} /></Field>
      <div className="row end">
        <button className="btn ghost" onClick={onClose}>Cancel</button>
        <button className="btn primary" disabled={!f.staff_id || !f.start_date || !f.end_date} onClick={async () => {
          if (await run(() => api.post("/api/leave", { ...f, reason: f.reason || null }), "Leave recorded")) { onDone(); onClose(); }
        }}>Save</button>
      </div>
    </Modal>
  );
}
