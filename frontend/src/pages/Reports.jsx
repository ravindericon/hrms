import { useEffect, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { StationSelect } from "../shared";
import { Card, ErrorNote, Loading, Page, Table, useAction, useLoad } from "../ui";

const iso = (d) => d.toISOString().slice(0, 10);

export default function Reports() {
  const { can } = useAuth();
  const run = useAction();
  const catalogue = useLoad(() => api.get("/api/reports"), []);
  const [key, setKey] = useState("");
  const [station, setStation] = useState("");
  const [from, setFrom] = useState(iso(new Date(Date.now() - 29 * 864e5)));
  const [to, setTo] = useState(iso(new Date()));
  const [period, setPeriod] = useState(new Date().toISOString().slice(0, 7));
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!key && catalogue.data?.length) setKey(catalogue.data[0].key);
  }, [catalogue.data, key]);

  const def = catalogue.data?.find((r) => r.key === key);
  const params = {
    station_id: station,
    ...(def?.params.includes("from") ? { date_from: from, date_to: to } : {}),
    ...(def?.params.includes("period") ? { period } : {}),
  };

  useEffect(() => {
    if (!key) return;
    setLoading(true);
    setError("");
    api.get(`/api/reports/${key}`, params).then(setResult).catch((e) => { setError(e.message); setResult(null); }).finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, station, from, to, period]);

  return (
    <Page title="Reports">
      <Card>
        <div className="row">
          <select value={key} onChange={(e) => setKey(e.target.value)} style={{ minWidth: 280 }}>
            {(catalogue.data || []).map((r) => <option key={r.key} value={r.key}>{r.title}</option>)}
          </select>
          <StationSelect value={station} onChange={setStation} />
          {def?.params.includes("from") && <><input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /><input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></>}
          {def?.params.includes("period") && <input type="month" value={period} onChange={(e) => setPeriod(e.target.value)} />}
          <span style={{ flex: 1 }} />
          <button className="btn" disabled={!result} onClick={() => run(() => api.download(`/api/reports/${key}`, { ...params, format: "xlsx" }, `${key}.xlsx`))}>Export Excel</button>
          <button className="btn" disabled={!result} onClick={() => run(() => api.download(`/api/reports/${key}`, { ...params, format: "pdf" }, `${key}.pdf`))}>Export PDF</button>
          {key === "muster_roll" && can("reports.muster_generate") && (
            <button className="btn primary" onClick={() => run(() => api.post("/api/reports/muster_roll/generate", undefined, { period, station_id: station }), "Muster roll saved for the period")}>Save muster roll</button>
          )}
        </div>
        {def && <p className="muted" style={{ marginBottom: 0 }}>{def.description}</p>}
      </Card>
      <ErrorNote error={error} />
      {loading && <Loading />}
      {result && !loading && (
        <Card title={result.title} actions={<span className="muted">{result.rows.length} rows</span>}>
          {Object.keys(result.summary).length > 0 && (
            <div className="row" style={{ marginBottom: 10 }}>
              {Object.entries(result.summary).map(([k, v]) => <span key={k} className="badge muted">{k}: {String(v)}</span>)}
            </div>
          )}
          <Table rows={result.rows.map((r, i) => ({ id: i, r }))} empty="No data for the selected filters" columns={result.columns.map((c, i) => ({ title: c, render: (row) => String(row.r[i] ?? "-") }))} />
        </Card>
      )}
    </Page>
  );
}
