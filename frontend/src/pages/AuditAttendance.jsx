import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { StationSelect } from "../shared";
import { Card, ErrorNote, Page, Status, Table, fmt, useAction, useLoad, useToast } from "../ui";

const STATUSES = ["", "pending", "verified", "non_compliant", "timed_out"];

export default function AuditAttendance() {
  const { can } = useAuth();
  const run = useAction();
  const toast = useToast();
  const [station, setStation] = useState("");
  const [status, setStatus] = useState("");
  const { data, error, reload } = useLoad(() => api.get("/api/audit-attendance", { station_id: station, status, limit: 200 }), [station, status], { poll: 15000 });

  return (
    <Page
      title="Audit Attendance"
      actions={can("settings.manage") && (
        <button className="btn" onClick={async () => {
          const r = await run(() => api.post("/api/audit-attendance/scheduler/tick"));
          if (r) { toast(`Scheduler tick: ${r.triggered} triggered, ${r.timed_out} timed out`); reload(); }
        }}>Run scheduler now</button>
      )}
    >
      <Card>
        <div className="row" style={{ marginBottom: 12 }}>
          <StationSelect value={station} onChange={setStation} />
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            {STATUSES.map((s) => <option key={s} value={s}>{s ? s.replace("_", " ") : "Any status"}</option>)}
          </select>
          <span className="muted">
            Every request is kept whatever the outcome — a missed response is recorded as <b>timed out</b>, not left blank. Trigger a manual audit from a staff member’s page.
          </span>
        </div>
        <ErrorNote error={error} />
        <Table
          rows={data?.items}
          empty="No audit requests"
          columns={[
            { title: "Triggered", render: (r) => fmt.dt(r.triggered_at) },
            { title: "Staff", render: (r) => `${r.staff_name} (${r.employee_code})` },
            { title: "Source", key: "trigger_source" },
            { title: "Channel", key: "alert_channel" },
            { title: "Respond by", render: (r) => fmt.dt(r.respond_by) },
            { title: "Response", render: (r) => fmt.dt(r.responded_at) },
            { title: "Took (s)", render: (r) => (r.response_seconds === null ? "-" : Math.round(r.response_seconds)) },
            { title: "Face score", render: (r) => fmt.score(r.face_match_score) },
            { title: "Offline", render: (r) => (r.responded_offline ? "yes" : "") },
            { title: "Outcome", render: (r) => <Status value={r.response_status} /> },
            { title: "Note", render: (r) => r.note || "" },
          ]}
        />
      </Card>
    </Page>
  );
}
