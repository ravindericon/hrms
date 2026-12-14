import { useEffect, useState } from "react";
import { api } from "../api";
import { fetchFile, inr } from "../shared";
import { Card, ErrorNote, Field, Modal, Page, Table, fmt, useAction, useLoad } from "../ui";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const periodLabel = (p) => (p ? `${MONTHS[Number(p.slice(5, 7)) - 1]} ${p.slice(0, 4)}` : "");
const lastMonth = () => {
  const d = new Date();
  d.setDate(1);
  d.setMonth(d.getMonth() - 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
};

function SlipStatus({ value }) {
  const [kind, text] = {
    generated: ["muted", "awaiting employee"],
    verified: ["good", "verified by employee"],
    query: ["bad", "query · on hold"],
    paid: ["good", "paid"],
  }[value] || ["muted", value];
  return <span className={`badge ${kind}`}>{text}</span>;
}

function RunStatus({ value }) {
  return <span className={`badge ${value === "paid" ? "good" : "warn"}`}>{value}</span>;
}

export default function Payroll() {
  const run = useAction();
  const runs = useLoad(() => api.get("/api/payroll/runs"), []);
  const [period, setPeriod] = useState(null);
  const [genMonth, setGenMonth] = useState(lastMonth());
  const [busy, setBusy] = useState(false);
  const [detailKey, setDetailKey] = useState(0);
  useEffect(() => {
    if (!period && runs.data?.length) setPeriod(runs.data[0].period);
  }, [runs.data, period]);
  const existing = (runs.data || []).find((r) => r.period === genMonth);

  const generate = async (regenerate) => {
    setBusy(true);
    const r = await run(() => api.post("/api/payroll/runs", { period: genMonth, regenerate }), regenerate ? "Payroll recalculated" : "Payroll generated");
    setBusy(false);
    if (r) { runs.reload(); setPeriod(genMonth); setDetailKey((k) => k + 1); }
  };

  return (
    <Page title="Payroll">
      <div className="note" style={{ marginBottom: 12 }}>
        Payslips for the previous month are generated automatically on the <b>1st at 09:00</b>. Employees get a reminder in the app to
        check and verify their payslip, and salary is credited on the <b>7th</b>. If an employee raises a query, that payslip is put
        <b> on hold</b> until you reply to it here.
      </div>

      <Card title="Payroll runs" actions={
        <span className="row">
          <input type="month" value={genMonth} onChange={(e) => setGenMonth(e.target.value)} aria-label="Month" />
          {existing && existing.status !== "paid"
            ? <button className="btn primary" disabled={busy} onClick={() => generate(true)}>Recalculate {periodLabel(genMonth)}</button>
            : <button className="btn primary" disabled={busy || !!existing || !genMonth} onClick={() => generate(false)}>Generate payroll</button>}
        </span>
      }>
        {existing?.status === "paid" && <div className="muted" style={{ marginBottom: 8 }}>{periodLabel(genMonth)} is already paid and cannot be recalculated.</div>}
        <ErrorNote error={runs.error} />
        <Table
          rows={runs.data}
          empty="No payroll runs yet"
          onRow={(r) => setPeriod(r.period)}
          columns={[
            { title: "Month", render: (r) => <b style={r.period === period ? { color: "var(--brand)" } : undefined}>{periodLabel(r.period)}</b> },
            { title: "Status", render: (r) => <RunStatus value={r.status} /> },
            { title: "Employees", render: (r) => r.totals?.employees ?? "-" },
            { title: "Gross", render: (r) => inr(r.totals?.gross) },
            { title: "Net pay", render: (r) => inr(r.totals?.net) },
            { title: "On hold", render: (r) => (r.totals?.on_hold ? <span className="badge bad">{r.totals.on_hold}</span> : 0) },
            { title: "Credit date", render: (r) => fmt.d(r.credit_date) },
            { title: "Generated", render: (r) => <>{fmt.dt(r.generated_at)}<div className="muted">{r.generated_by === "system" ? "automatic" : r.generated_by}</div></> },
            { title: "Paid at", render: (r) => fmt.dt(r.paid_at) },
          ]}
        />
      </Card>

      {period && <RunDetail key={`${period}-${detailKey}`} period={period} onChanged={runs.reload} />}
    </Page>
  );
}

function RunDetail({ period, onChanged }) {
  const run = useAction();
  const detail = useLoad(() => api.get(`/api/payroll/runs/${period}`), [period]);
  const [view, setView] = useState(null);
  const d = detail.data;
  const slips = d?.payslips || [];
  const sum = (k) => slips.reduce((a, s) => a + (Number(s[k]) || 0), 0);
  const reload = () => { detail.reload(); onChanged(); };
  const pdf = (s) => run(() => fetchFile(`/api/payslips/${s.id}/pdf`, `payslip-${s.employee_code}-${period}.pdf`));

  const rows = slips.length ? [...slips, { id: "__total", total: true }] : slips;
  return (
    <Card title={`Payslips · ${periodLabel(period)}`} actions={d && (
      <span className="row">
        <RunStatus value={d.run.status} />
        {d.run.status === "generated" && (
          <button className="btn primary" onClick={async () => {
            if (!window.confirm(`Mark ${periodLabel(period)} payroll as paid? Payslips on hold stay on hold.`)) return;
            if (await run(() => api.post(`/api/payroll/runs/${period}/mark-paid`), "Payroll marked as paid")) reload();
          }}>Mark run as paid</button>
        )}
      </span>
    )}>
      <ErrorNote error={detail.error} />
      {d && <div className="muted" style={{ marginBottom: 8 }}>Credit date {fmt.d(d.run.credit_date)} · {slips.filter((s) => s.status === "query").length} on hold</div>}
      {!d && !detail.error ? <div className="empty">Loading…</div> : (
        <Table
          rows={d ? rows : []}
          empty="No payslips in this run"
          columns={[
            { title: "Employee", render: (s) => (s.total ? <b>Total ({slips.length})</b> : <><b>{s.staff_name}</b> <span className="muted">{s.employee_code}</span><div className="muted">{[s.designation, s.department].filter(Boolean).join(" · ")}</div></>) },
            { title: "Paid days", render: (s) => (s.total ? "" : `${s.paid_days} / ${s.days_in_month}`) },
            { title: "LOP", render: (s) => (s.total ? sum("lop_days") : s.lop_days || 0) },
            { title: "Gross", render: (s) => <span className="money">{inr(s.total ? sum("gross_earnings") : s.gross_earnings)}</span> },
            { title: "Deductions", render: (s) => <span className="money">{inr(s.total ? sum("total_deductions") : s.total_deductions)}</span> },
            { title: "Net pay", render: (s) => <b className="money">{inr(s.total ? sum("net_pay") : s.net_pay)}</b> },
            { title: "Status", render: (s) => (s.total ? "" : <SlipStatus value={s.status} />) },
            {
              title: "",
              render: (s) => !s.total && (
                <span className="row" style={{ flexWrap: "nowrap" }}>
                  <button className="btn small" onClick={() => setView(s)}>{s.status === "query" ? "View & reply" : "View"}</button>
                  <button className="btn small ghost" onClick={() => pdf(s)}>PDF</button>
                </span>
              ),
            },
          ]}
        />
      )}
      {view && <SlipModal s={view} period={period} onPdf={() => pdf(view)} onClose={() => setView(null)} onChanged={reload} />}
    </Card>
  );
}

function SlipModal({ s, period, onPdf, onClose, onChanged }) {
  const run = useAction();
  const [reply, setReply] = useState("");
  const a = s.attendance || {};
  return (
    <Modal wide title={`${s.staff_name} · ${periodLabel(period)}`} onClose={onClose}>
      <div className="row" style={{ marginBottom: 10 }}>
        <SlipStatus value={s.status} />
        <span className="muted">{s.employee_code} · {[s.designation, s.department].filter(Boolean).join(" · ")}</span>
        {s.employee_verified_at && <span className="muted">Verified by employee {fmt.dt(s.employee_verified_at)}</span>}
      </div>

      <div className="att-chips">
        {[["Present", a.present], ["Half day", a.half_day], ["Absent", a.absent], ["Missing punch", a.missing_punch], ["Leave", a.leave],
          ["Holidays", a.holiday], ["Weekly off", a.weekly_off], ["Late", a.late], ["Worked hours", a.worked_hours]].map(([l, n]) => (
          <div key={l} className="att-chip"><b>{n ?? 0}</b><span>{l}</span></div>
        ))}
        <div className="att-chip"><b>{s.paid_days} / {s.days_in_month}</b><span>Paid days</span></div>
        <div className="att-chip"><b>{s.lop_days || 0}</b><span>LOP days</span></div>
      </div>

      <div className="grid" style={{ alignItems: "start" }}>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Earnings</th><th className="money">Full month</th><th className="money">This month</th></tr></thead>
            <tbody>
              {(s.earnings || []).map((e) => <tr key={e.name}><td>{e.name}</td><td className="money muted">{inr(e.full)}</td><td className="money">{inr(e.amount)}</td></tr>)}
              <tr className="total"><td>Gross earnings</td><td /><td className="money">{inr(s.gross_earnings)}</td></tr>
            </tbody>
          </table>
        </div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Deductions</th><th className="money">Amount</th></tr></thead>
            <tbody>
              {(s.deductions || []).map((e) => <tr key={e.name}><td>{e.name}</td><td className="money">{inr(e.amount)}</td></tr>)}
              <tr className="total"><td>Total deductions</td><td className="money">{inr(s.total_deductions)}</td></tr>
            </tbody>
          </table>
        </div>
      </div>
      <div className="row" style={{ justifyContent: "space-between", margin: "12px 0" }}>
        <span className="muted">
          {s.bank?.bank_name ? `${s.bank.bank_name} · ${s.bank.account || ""} · ${s.bank.ifsc || ""}` : "No bank account on file"}
          {s.bank?.account_holder ? ` · ${s.bank.account_holder}` : ""} · credit {fmt.d(s.credit_date)}
        </span>
        <span style={{ fontSize: 18 }}>Net pay <b>{inr(s.net_pay)}</b></span>
      </div>

      {s.query_text && (
        <div className="note" style={{ marginBottom: 10 }}>
          <b>Employee query:</b> {s.query_text}
          {s.query_reply && <div style={{ marginTop: 6 }}><b>Reply:</b> {s.query_reply}</div>}
        </div>
      )}
      {s.status === "query" && (
        <Field label="Reply to the employee" hint="Sending the reply resolves the query and releases the payslip from hold">
          <textarea rows={3} value={reply} onChange={(e) => setReply(e.target.value)} />
        </Field>
      )}
      <div className="row end">
        <button className="btn ghost" onClick={onClose}>Close</button>
        <button className="btn" onClick={onPdf}>Download PDF</button>
        {s.status === "query" && (
          <button className="btn primary" disabled={reply.trim().length < 2} onClick={async () => {
            if (await run(() => api.post(`/api/payroll/payslips/${s.id}/reply`, { reply: reply.trim(), resolve: true }), "Reply sent, payslip released")) { onChanged(); onClose(); }
          }}>Send reply & resolve</button>
        )}
      </div>
    </Modal>
  );
}
