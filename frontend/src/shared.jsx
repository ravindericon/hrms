import { api, getToken } from "./api";
import { useState } from "react";
import { Field, useLoad } from "./ui";

export function useStations() {
  const { data } = useLoad(() => api.get("/api/stations"), []);
  return data || [];
}

export function StationSelect({ value, onChange, allLabel = "All branches (in scope)", required }) {
  const stations = useStations();
  return (
    <select value={value || ""} onChange={(e) => onChange(e.target.value)} aria-label="Branch">
      {!required && <option value="">{allLabel}</option>}
      {required && !value && <option value="">Select branch…</option>}
      {stations.map((s) => (
        <option key={s.id} value={s.id}>{s.name}</option>
      ))}
    </select>
  );
}

export const stationName = (stations, id) => stations.find((s) => s.id === id)?.name || "-";

// ---- admin-configurable staff fields
export function useStaffFields() {
  const { data } = useLoad(() => api.get("/api/staff-fields"), []);
  return data || [];
}

export function CustomFieldInputs({ defs, values, onChange }) {
  const set = (k, v) => onChange({ ...values, [k]: v });
  return defs.map((d) => {
    const v = values[d.key] ?? "";
    let input;
    if (d.field_type === "select") {
      input = (
        <select value={v} onChange={(e) => set(d.key, e.target.value)}>
          <option value="">{d.required ? "Select…" : "—"}</option>
          {d.options.map((o) => <option key={o}>{o}</option>)}
        </select>
      );
    } else if (d.field_type === "boolean") {
      input = (
        <select value={v === true ? "yes" : v === false ? "no" : ""} onChange={(e) => set(d.key, e.target.value === "" ? "" : e.target.value === "yes")}>
          <option value="">—</option><option value="yes">Yes</option><option value="no">No</option>
        </select>
      );
    } else {
      input = <input type={d.field_type === "number" ? "number" : d.field_type === "date" ? "date" : "text"} step="any" value={v} onChange={(e) => set(d.key, e.target.value)} />;
    }
    return (
      <label className="field" key={d.key}>
        <span>{d.label}{d.required ? " *" : ""}</span>
        {input}
      </label>
    );
  });
}

export const showValue = (d, v) => (v === undefined || v === null || v === "" ? "-" : v === true ? "Yes" : v === false ? "No" : String(v));

// ---- employee app login
export const loginReady = (l) => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(l.email.trim()) && l.password.length >= 8;

/** 10 characters without look-alikes (0/O, 1/l/I), always with a letter and a digit. */
function randomPassword() {
  const letters = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ", digits = "23456789";
  const pick = (set) => set[crypto.getRandomValues(new Uint32Array(1))[0] % set.length];
  return Array.from({ length: 10 }, (_, i) => pick(i % 3 === 2 ? digits : letters)).join("");
}

export function LoginFields({ value, onChange }) {
  const [show, setShow] = useState(false);
  const set = (k) => (e) => onChange({ ...value, [k]: e.target.value });
  return (
    <div className="form-grid">
      <Field label="Login email"><input type="email" autoComplete="off" value={value.email} onChange={set("email")} /></Field>
      <div>
        <Field label="Password" hint="Minimum 8 characters. It is not shown again, so give it to the employee now.">
          <input type={show ? "text" : "password"} autoComplete="new-password" value={value.password} onChange={set("password")} />
        </Field>
        <div className="row">
          <button type="button" className="btn small" onClick={() => setShow(!show)}>{show ? "Hide" : "Show"}</button>
          <button type="button" className="btn small" onClick={() => { onChange({ ...value, password: randomPassword() }); setShow(true); }}>Suggest password</button>
        </div>
      </div>
    </div>
  );
}

// ---- money / files
export const inr = (v) => (v === null || v === undefined || v === "" ? "-" : `₹${Number(v).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`);

/** Fetch a protected file (Authorization header) and open it in a new tab, or download it when `filename` is given. */
export async function fetchFile(path, filename) {
  const res = await fetch(path, { headers: { Authorization: `Bearer ${getToken()}` } });
  if (!res.ok) {
    let msg = `Download failed (${res.status})`;
    try { const b = await res.json(); if (typeof b?.detail === "string") msg = b.detail; } catch { /* not json */ }
    throw new Error(msg);
  }
  const url = URL.createObjectURL(await res.blob());
  if (filename) {
    const a = document.createElement("a");
    a.href = url; a.download = filename; a.click();
  } else {
    window.open(url, "_blank", "noopener");
  }
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

export const hm = (mins) => {
  const m = Math.round(Number(mins) || 0);
  return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`;
};
