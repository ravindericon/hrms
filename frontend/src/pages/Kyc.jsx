import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { StationSelect } from "../shared";
import { Card, ErrorNote, Page, Status, Table, useLoad } from "../ui";

export default function Kyc() {
  const nav = useNavigate();
  const { can } = useAuth();
  const [station, setStation] = useState("");
  const pending = useLoad(() => api.get("/api/staff", { station_id: station, status: "pending_kyc", limit: 100 }), [station]);
  const docs = useLoad(() => (can("reports.read") ? api.get("/api/reports/document_tracking", { station_id: station }) : null), [station]);
  const flagged = docs.data?.rows.filter((r) => r[6] !== "ok");

  return (
    <Page title="KYC & Document Tracking" actions={<StationSelect value={station} onChange={setStation} />}>
      <Card title={`New joiners awaiting KYC${pending.data ? ` (${pending.data.total})` : ""}`}>
        <ErrorNote error={pending.error} />
        <Table
          rows={pending.data?.items}
          empty="No one is waiting - new employees who sign up in the app appear here"
          onRow={(r) => nav(`/staff/${r.id}`)}
          columns={[
            { title: "Code", key: "employee_code" },
            { title: "Name", key: "name" },
            { title: "Mobile", key: "contact_number" },
            { title: "Source", render: (r) => (r.enrolled_via === "mobile_self_onboard" ? <span className="badge warn">Self-registered (app)</span> : r.enrolled_via) },
            { title: "Registered", render: (r) => (r.created_at ? new Date(r.created_at).toLocaleDateString("en-IN") : "-") },
            { title: "Face", render: (r) => (r.has_face_template ? "enrolled" : "missing") },
            { title: "Status", render: (r) => <Status value={r.status} /> },
          ]}
        />
      </Card>
      {docs.data && (
        <Card
          title="Statutory documents needing attention"
          actions={
            <>
              <span className="muted">{Object.entries(docs.data.summary).map(([k, v]) => `${k}: ${v}`).join(" · ")}</span>
              <button className="btn small" onClick={() => api.download("/api/reports/document_tracking", { station_id: station, format: "xlsx" }, "document_tracking.xlsx")}>Excel</button>
              <button className="btn small" onClick={() => api.download("/api/reports/document_tracking", { station_id: station, format: "pdf" }, "document_tracking.pdf")}>PDF</button>
            </>
          }
        >
          <Table
            rows={flagged}
            empty="All documents are valid and verified"
            columns={docs.data.columns.map((c, i) => ({
              title: c,
              render: (r) => {
                if (i !== 6) return r[i] ?? "-";
                const bad = /^(EXPIRED|REJECTED|MISSING)/.test(r[i]);
                return <span className={`badge ${bad ? "bad" : "warn"}`}>{r[i]}</span>;
              },
            }))}
          />
        </Card>
      )}
    </Page>
  );
}
