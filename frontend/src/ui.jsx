import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

// ---------- toasts
const ToastCtx = createContext(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);
  const push = useCallback((msg, kind = "ok") => {
    const id = Math.random();
    setItems((x) => [...x, { id, msg, kind }]);
    setTimeout(() => setItems((x) => x.filter((i) => i.id !== id)), kind === "err" ? 7000 : 3500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts">
        {items.map((t) => (
          <div key={t.id} className={`toast ${t.kind}`}>{t.msg}</div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

// ---------- data loading
export function useLoad(fn, deps = [], { poll } = {}) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const seq = useRef(0); // a slow, older response must not overwrite a newer one
  const reload = useCallback(async () => {
    const n = ++seq.current;
    try {
      const data = await fnRef.current();
      if (n === seq.current) setState({ data, error: null, loading: false });
    } catch (e) {
      if (n === seq.current) setState((s) => ({ ...s, error: e.message, loading: false }));
    }
  }, []);
  useEffect(() => {
    setState((s) => ({ ...s, loading: true }));
    reload();
    if (!poll) return undefined;
    const id = setInterval(reload, poll);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, poll]);
  return { ...state, reload };
}

export function useAction() {
  const toast = useToast();
  return useCallback(
    async (fn, okMsg) => {
      try {
        const r = await fn();
        if (okMsg) toast(okMsg);
        return r ?? true;
      } catch (e) {
        toast(e.message, "err");
        return false;
      }
    },
    [toast]
  );
}

// ---------- components
export function Page({ title, actions, children }) {
  return (
    <div className="page">
      <div className="page-head">
        <h1>{title}</h1>
        <div className="row">{actions}</div>
      </div>
      {children}
    </div>
  );
}

export function Card({ title, children, actions }) {
  return (
    <section className="card">
      {(title || actions) && (
        <div className="card-head">
          <h3>{title}</h3>
          <div className="row">{actions}</div>
        </div>
      )}
      {children}
    </section>
  );
}

export function Status({ value }) {
  const v = String(value ?? "");
  const kind = {
    active: "good", accepted: "good", verified: "good", approved: "good", delivered: "good",
    pending: "warn", pending_kyc: "warn", queued: "warn",
    blacklisted: "bad", rejected: "bad", non_compliant: "bad", timed_out: "bad", disabled: "bad", inactive: "muted",
  }[v] || "muted";
  return <span className={`badge ${kind}`}>{v.replaceAll("_", " ")}</span>;
}

export function Table({ columns, rows, empty = "No records", onRow }) {
  if (!rows) return <Loading />;
  if (!rows.length) return <div className="empty">{empty}</div>;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>{columns.map((c) => <th key={c.key || c.title}>{c.title}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r.id || i} onClick={onRow ? () => onRow(r) : undefined} className={onRow ? "clickable" : ""}>
              {columns.map((c) => <td key={c.key || c.title}>{c.render ? c.render(r) : r[c.key] ?? "-"}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export const Loading = () => <div className="empty">Loading…</div>;
export const ErrorNote = ({ error }) => (error ? <div className="alert">{error}</div> : null);

export function Modal({ title, onClose, children, wide }) {
  useEffect(() => {
    const h = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  return (
    <div className="modal-back" onMouseDown={onClose}>
      <div className={`modal ${wide ? "wide" : ""}`} onMouseDown={(e) => e.stopPropagation()}>
        <div className="card-head">
          <h3>{title}</h3>
          <button className="btn ghost" onClick={onClose} aria-label="Close">✕</button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Field({ label, children, hint }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  );
}

export function ReasonDialog({ title, confirmLabel = "Confirm", minLength = 5, onSubmit, onClose, danger }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <Modal title={title} onClose={onClose}>
      <Field label="Reason (recorded in the compliance audit log)" hint={`At least ${minLength} characters`}>
        <textarea autoFocus rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
      <div className="row end">
        <button className="btn ghost" onClick={onClose}>Cancel</button>
        <button
          className={`btn ${danger ? "danger" : "primary"}`}
          disabled={reason.trim().length < minLength || busy}
          onClick={async () => {
            setBusy(true);
            const ok = await onSubmit(reason.trim());
            setBusy(false);
            if (ok) onClose();
          }}
        >
          {confirmLabel}
        </button>
      </div>
    </Modal>
  );
}

export const fmt = {
  dt: (v) => (v ? new Date(v).toLocaleString() : "-"),
  d: (v) => (v ? String(v) : "-"),
  score: (v) => (v === null || v === undefined ? "-" : Number(v).toFixed(3)),
};
