import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { StationSelect } from "../shared";
import { Card, ErrorNote, Page, ReasonDialog, Table, useAction, useLoad } from "../ui";

const SEV = { high: "bad", medium: "warn", low: "muted" };
const JOB_LABEL = {
  demo_data: "Demo attendance (demo company only)",
  roster: "Shift roster & nozzle allotment",
  muster: "Monthly muster roll",
  compliance: "Compliance checks",
};
const jobSummary = (j) => {
  const d = j.detail || {};
  if (j.name === "roster") return `${d.branches ?? 0} branch(es), ${d.assignments ?? 0} shifts, ${d.nozzles ?? 0} nozzles${d.errors?.length ? ` · ${d.errors.join("; ")}` : ""}`;
  if (j.name === "demo_data") return `${d.demo_punches ?? 0} demo punches added`;
  if (j.name === "muster") return d.period ? `Saved ${d.period} for ${d.rows} staff` : "-";
  if (j.name === "compliance") return `${d.raised ?? 0} raised, ${d.cleared ?? 0} cleared, ${d.open ?? 0} open`;
  return "-";
};

/** Alerts raised by the nightly compliance checks, and the automation jobs that produce them. */
export default function Compliance() {
  const nav = useNavigate();
  const { can } = useAuth();
  const run = useAction();
  const [station, setStation] = useState("");
  const [status, setStatus] = useState("open");
  const [kind, setKind] = useState("");
  const [resolving, setResolving] = useState(null);
  const alerts = useLoad(() => api.get("/api/compliance/alerts", { status, kind, station_id: station }), [status, kind, station]);
  const jobs = useLoad(() => api.get("/api/automation/status"), []);
  const data = alerts.data;

  const runJob = async (name) => {
    if (await run(() => api.post(`/api/automation/${name}/run`), `${JOB_LABEL[name]} finished`)) {
      jobs.reload();
      alerts.reload();
    }
  };

  return (
    <Page title="Compliance & Automation" actions={<StationSelect value={station} onChange={setStation} />}>
      <Card title="Automation (runs every night)">
        <ErrorNote error={jobs.error} />
        <Table
          rows={jobs.data}
          columns={[
            { title: "Job", render: (j) => <b>{JOB_LABEL[j.name]}</b> },
            { title: "Last run", render: (j) => (j.last_run_at ? new Date(j.last_run_at).toLocaleString("en-IN") : <span className="muted">Not run yet</span>) },
            { title: "Result", render: jobSummary },
            { title: "", render: (j) => can("settings.manage") && <button className="btn small" onClick={() => runJob(j.name)}>Run now</button> },
          ]}
        />
      </Card>

      <Card
        title={`Compliance alerts${data ? ` (${data.items.length})` : ""}`}
        actions={
          <span className="row">
            <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Type">
              <option value="">All types</option>
              {data && Object.entries(data.kinds).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
              <option value="open">Open</option>
              <option value="resolved">Resolved by HR</option>
              <option value="cleared">Cleared automatically</option>
              <option value="all">All</option>
            </select>
          </span>
        }
      >
        {data && Object.keys(data.counts).length > 0 && (
          <div className="row" style={{ flexWrap: "wrap", gap: 8, marginBottom: 10 }}>
            {Object.entries(data.counts).map(([k, n]) => (
              <button key={k} className={`badge ${kind === k ? "good" : "muted"}`} style={{ border: 0, cursor: "pointer" }} onClick={() => setKind(kind === k ? "" : k)}>
                {data.kinds[k] || k}: {n}
              </button>
            ))}
          </div>
        )}
        <ErrorNote error={alerts.error} />
        <Table
          rows={data?.items}
          empty={status === "open" ? "No open alerts - everything is compliant" : "Nothing here"}
          columns={[
            { title: "Severity", render: (a) => <span className={`badge ${SEV[a.severity] || "muted"}`}>{a.severity}</span> },
            { title: "Type", key: "kind_label" },
            { title: "Alert", render: (a) => a.title },
            { title: "Branch", render: (a) => a.station_name || "-" },
            { title: "Since", render: (a) => new Date(a.first_seen).toLocaleDateString("en-IN") },
            {
              title: "",
              render: (a) => (
                <span className="row">
                  {a.staff && <button className="btn small ghost" onClick={() => nav(`/staff/${a.staff.id}`)}>Open staff</button>}
                  {a.status === "open" && can("staff.blacklist") && <button className="btn small" onClick={() => setResolving(a)}>Resolve</button>}
                  {a.status !== "open" && <span className="muted" title={a.note || ""}>{a.status === "cleared" ? "auto-cleared" : `resolved${a.note ? `: ${a.note}` : ""}`}</span>}
                </span>
              ),
            },
          ]}
        />
      </Card>
      {resolving && (
        <ReasonDialog
          title={`Resolve: ${resolving.title}`}
          confirmLabel="Mark resolved"
          minLength={3}
          onClose={() => setResolving(null)}
          onSubmit={async (note) => {
            if (await run(() => api.post(`/api/compliance/alerts/${resolving.id}/resolve`, { note }), "Alert resolved")) {
              setResolving(null);
              alerts.reload();
            }
          }}
        />
      )}
    </Page>
  );
}
