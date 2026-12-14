import { useRef, useState } from "react";
import { api } from "../api";
import { Card, Page, Table, fmt, useAction, useLoad } from "../ui";

export default function BulkUpload() {
  const run = useAction();
  const fileRef = useRef();
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const batches = useLoad(() => api.get("/api/staff/bulk-batches"), []);

  const upload = async () => {
    const file = fileRef.current.files[0];
    if (!file) return;
    setBusy(true);
    const r = await run(() => api.upload("/api/staff/bulk-upload", file));
    setBusy(false);
    if (r) {
      setResult(r);
      batches.reload();
    }
  };

  return (
    <Page title="Bulk Staff Upload">
      <Card title="Upload CSV or Excel">
        <p className="muted">
          Required columns: <code>employee_code, name, contact_number, station_code</code>; optional <code>vendor_code</code> plus one column per active custom staff field (named by its key — the template download lists them).
          Each row is validated on its own — a bad row is reported below and never stops the rest of the file.
        </p>
        <div className="row">
          <input ref={fileRef} type="file" accept=".csv,.xlsx" />
          <button className="btn primary" disabled={busy} onClick={upload}>{busy ? "Uploading…" : "Upload"}</button>
          <button className="btn" onClick={() => api.download("/api/staff/bulk-template", {}, "staff_template.csv")}>Download template</button>
        </div>
      </Card>
      {result && (
        <Card title={`Result: ${result.imported} imported, ${result.failed} failed of ${result.total_rows}`}>
          <Table
            rows={result.failures}
            empty="Every row imported successfully 🎉"
            columns={[
              { title: "Row", key: "row" },
              { title: "Error", render: (f) => <span style={{ color: "var(--bad)" }}>{f.error}</span> },
              { title: "Data", render: (f) => <code>{[f.data.employee_code, f.data.name, f.data.station_code].join(" · ")}</code> },
            ]}
          />
        </Card>
      )}
      <Card title="Previous uploads">
        <Table
          rows={batches.data}
          columns={[
            { title: "When", render: (b) => fmt.dt(b.created_at) },
            { title: "File", key: "filename" },
            { title: "Rows", key: "total_rows" },
            { title: "Imported", key: "imported" },
            { title: "Failed", key: "failed" },
          ]}
        />
      </Card>
    </Page>
  );
}
