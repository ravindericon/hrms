import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, getToken } from "../api";
import { useAuth } from "../auth";
import { CustomFieldInputs, LoginFields, fetchFile, inr, loginReady, showValue, stationName, useStaffFields, useStations } from "../shared";
import { Card, ErrorNote, Field, Loading, Modal, Page, ReasonDialog, Status, Table, fmt, useAction, useLoad } from "../ui";

export default function StaffDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const run = useAction();
  const stations = useStations();
  const fieldDefs = useStaffFields();
  const [custom, setCustom] = useState(null);
  const staff = useLoad(() => api.get(`/api/staff/${id}`), [id]);
  const history = useLoad(() => (can("auditlog.read") ? api.get("/api/audit-log", { target_id: id, limit: 25 }) : null), [id]);
  const [dialog, setDialog] = useState(null);
  const s = staff.data;
  if (staff.error) return <Page title="Staff"><ErrorNote error={staff.error} /></Page>;
  if (!s) return <Loading />;
  const after = () => { staff.reload(); history.reload?.(); };

  const post = (path, body, msg) => run(async () => { await api.post(`/api/staff/${id}/${path}`, body); after(); }, msg);

  return (
    <Page
      title={`${s.name} · ${s.employee_code}`}
      actions={
        <>
          {can("kyc.verify") && ["pending_kyc", "inactive"].includes(s.status) && <button className="btn primary" onClick={() => post("activate", undefined, "Staff activated")}>Activate</button>}
          {can("audit_attendance.trigger") && s.status === "active" && <button className="btn" onClick={() => setDialog("audit")}>Trigger audit attendance</button>}
          {can("staff.blacklist") && s.status !== "blacklisted" && <button className="btn danger" onClick={() => setDialog("blacklist")}>Blacklist</button>}
          {can("staff.blacklist") && s.status === "blacklisted" && <button className="btn" onClick={() => setDialog("whitelist")}>Whitelist</button>}
          {can("staff.write") && ["active", "pending_kyc"].includes(s.status) && <button className="btn" onClick={() => setDialog("deactivate")}>Deactivate</button>}
        </>
      }
    >
      <Link to="/staff" className="muted">← All staff</Link>
      <Card title="Profile">
        <div className="grid">
          <div><span className="muted">Status</span><div><Status value={s.status} /></div></div>
          <div><span className="muted">Branch</span><div>{stationName(stations, s.station_id)}</div></div>
          <div><span className="muted">Phone</span><div>{s.contact_number}</div></div>
          <div><span className="muted">Enrolled via</span><div>{s.enrolled_via}</div></div>
          <div><span className="muted">Face template</span><div>{s.has_face_template ? "Enrolled (encrypted)" : "Not enrolled"}</div></div>
        </div>
        {can("face.enroll") && (
          <div className="row" style={{ marginTop: 12 }}>
            <button className="btn" onClick={() => setDialog("enroll")}>{s.has_face_template ? "Replace face" : "Register face"}</button>
            {can("face.delete") && s.has_face_template && <button className="btn danger" onClick={() => setDialog("delface")}>Delete face template</button>}
          </div>
        )}
      </Card>

      <ManagerAndLeave staff={s} onChanged={after} />

      {fieldDefs.length > 0 && (
        <Card title="Additional details" actions={can("staff.write") && (custom
          ? <><button className="btn small" onClick={() => setCustom(null)}>Cancel</button>
              <button className="btn small primary" onClick={() => run(async () => { await api.patch(`/api/staff/${id}`, { custom_fields: custom }); setCustom(null); after(); }, "Details saved")}>Save</button></>
          : <button className="btn small" onClick={() => setCustom({ ...(s.custom_fields || {}) })}>Edit</button>)}>
          {custom ? (
            <div className="form-grid"><CustomFieldInputs defs={fieldDefs} values={custom} onChange={setCustom} /></div>
          ) : (
            <div className="grid">{fieldDefs.map((d) => <div key={d.key}><span className="muted">{d.label}</span><div>{showValue(d, s.custom_fields?.[d.key])}</div></div>)}</div>
          )}
        </Card>
      )}

      <Documents staff={s} onChanged={after} />

      {can("payroll.manage") && <Salary staffId={id} />}

      {history.data && (
        <Card title="Compliance history">
          <Table
            rows={history.data.items}
            columns={[
              { title: "When", render: (r) => fmt.dt(r.timestamp) },
              { title: "Action", key: "action" },
              { title: "By", key: "actor" },
              { title: "Reason", render: (r) => r.reason || "" },
            ]}
          />
        </Card>
      )}

      {dialog === "blacklist" && <ReasonDialog danger title="Blacklist staff" confirmLabel="Blacklist" onClose={() => setDialog(null)} onSubmit={(reason) => post("blacklist", { reason }, "Staff blacklisted")} />}
      {dialog === "whitelist" && <ReasonDialog title="Whitelist staff" confirmLabel="Whitelist" onClose={() => setDialog(null)} onSubmit={(reason) => post("whitelist", { reason }, "Staff whitelisted")} />}
      {dialog === "deactivate" && <ReasonDialog danger title="Deactivate staff" confirmLabel="Deactivate" onClose={() => setDialog(null)} onSubmit={(reason) => post("deactivate", { reason }, "Staff deactivated")} />}
      {dialog === "delface" && <ReasonDialog danger title="Delete face template" confirmLabel="Delete template" onClose={() => setDialog(null)}
        onSubmit={(reason) => run(async () => { await api.del(`/api/staff/${id}/face`, { reason }); after(); }, "Face template deleted")} />}
      {dialog === "audit" && <ReasonDialog minLength={0} title="Trigger audit attendance" confirmLabel="Send audit request" onClose={() => setDialog(null)}
        onSubmit={(reason) => run(() => api.post("/api/audit-attendance/trigger", { staff_id: id, reason: reason || null }), "Audit request sent")} />}
      {dialog === "enroll" && <EnrollDialog id={id} replacing={s.has_face_template} onClose={() => setDialog(null)} onDone={after} />}
    </Page>
  );
}

const MAX_PHOTO = 10 * 1024 * 1024;

function EnrollDialog({ id, replacing, onClose, onDone }) {
  const run = useAction();
  const [photo, setPhoto] = useState(null); // { url, error }
  const [busy, setBusy] = useState(false);
  const pick = (file) => {
    if (!file) return setPhoto(null);
    if (file.size > MAX_PHOTO) return setPhoto({ error: "Photo is larger than 10 MB" });
    const r = new FileReader();
    r.onload = () => setPhoto({ url: r.result });
    r.onerror = () => setPhoto({ error: "Could not read this file" });
    r.readAsDataURL(file);
  };
  const save = async () => {
    setBusy(true);
    const ok = await run(() => api.put(`/api/staff/${id}/face-photo`, { image_base64: photo.url }), "Face registered");
    setBusy(false);
    if (ok) { onDone(); onClose(); }
  };
  return (
    <Modal title={replacing ? "Replace registered face" : "Register face"} onClose={onClose}>
      <p className="muted">
        Use a clear, front-facing photo of the employee alone, in good light and without sunglasses or a mask. It is used to check their
        attendance punches. Only an encrypted face code is stored, not the photo.
      </p>
      <Field label="Photo" hint="JPG or PNG · max 10 MB"><input type="file" accept="image/jpeg,image/png" onChange={(e) => pick(e.target.files?.[0])} /></Field>
      <ErrorNote error={photo?.error} />
      {photo?.url && <img src={photo.url} alt="Selected" style={{ maxHeight: 240, maxWidth: "100%", borderRadius: 12, display: "block", margin: "8px 0" }} />}
      <div className="row end">
        <button className="btn ghost" onClick={onClose}>Cancel</button>
        <button className="btn primary" disabled={!photo?.url || busy} onClick={save}>{busy ? "Checking…" : "Register face"}</button>
      </div>
    </Modal>
  );
}

function LoginDialog({ staff, onClose, onDone }) {
  const run = useAction();
  const [login, setLogin] = useState({ email: staff.app_login_email || "", password: "" });
  const exists = !!staff.app_login_email;
  return (
    <Modal title={exists ? "Reset app password" : "Create app login"} onClose={onClose}>
      <p className="muted">{staff.name} signs in to the Empvanta HRMS app with this email and password.{exists ? " The old password stops working." : ""}</p>
      <LoginFields value={login} onChange={setLogin} />
      <div className="row end">
        <button className="btn ghost" onClick={onClose}>Cancel</button>
        <button className="btn primary" disabled={!loginReady(login)} onClick={async () => {
          const ok = await run(() => api.post(`/api/staff/${staff.id}/app-login`, { email: login.email.trim(), password: login.password }), exists ? "Login updated" : "App login created");
          if (ok) { onDone(); onClose(); }
        }}>{exists ? "Save" : "Create login"}</button>
      </div>
    </Modal>
  );
}

function ManagerAndLeave({ staff, onChanged }) {
  const { can } = useAuth();
  const run = useAction();
  const canEdit = can("staff.write");
  const candidates = useLoad(() => (canEdit ? api.get("/api/staff/manager-candidates") : null), [canEdit]).data || [];
  const balance = useLoad(() => (can("leave.read") ? api.get(`/api/leave/balance/${staff.id}`) : null), [staff.id]).data;
  const [mgr, setMgr] = useState(staff.manager_user_id || "");
  const dirty = (staff.manager_user_id || "") !== mgr;
  const [loginOpen, setLoginOpen] = useState(false);
  return (
    <Card title="Login, manager & leave">
      <div className="grid">
        <div>
          <span className="muted">Reporting manager (approves leave)</span>
          {canEdit ? (
            <div className="row">
              <select value={mgr} onChange={(e) => setMgr(e.target.value)}>
                <option value="">— none (branch approvers) —</option>
                {candidates.filter((u) => u.email !== staff.app_login_email).map((u) => (
                  <option key={u.id} value={u.id}>{u.name} · {u.role_label}</option>
                ))}
              </select>
              {dirty && (
                <button className="btn small primary" onClick={() => run(async () => {
                  await api.put(`/api/staff/${staff.id}/manager`, { manager_user_id: mgr || null });
                  onChanged();
                }, "Manager updated")}>Save</button>
              )}
            </div>
          ) : (
            <div>{staff.manager_name || "-"}</div>
          )}
        </div>
        <div>
          <span className="muted">Mobile app login</span>
          <div className="row">
            <span>{staff.app_login_email || "Not created"}</span>
            {canEdit && (!staff.app_login_role || staff.app_login_role === "staff") && (
              <button className="btn small" onClick={() => setLoginOpen(true)}>{staff.app_login_email ? "Reset password" : "Create login"}</button>
            )}
          </div>
          {staff.app_login_role && staff.app_login_role !== "staff" && <small className="muted">Dashboard user: change the password in Configuration → Users.</small>}
        </div>
      </div>
      {loginOpen && <LoginDialog staff={staff} onClose={() => setLoginOpen(false)} onDone={onChanged} />}
      {balance && (
        <div style={{ marginTop: 12 }}>
          <Table
            rows={balance}
            columns={[
              { title: `Leave balance ${balance[0]?.year || ""}`, key: "name" },
              { title: "Quota", render: (b) => (b.annual_quota ?? "no limit") },
              { title: "Used", key: "used" },
              { title: "Pending", key: "pending" },
              { title: "Remaining", render: (b) => (b.remaining ?? "-") },
            ]}
          />
        </div>
      )}
    </Card>
  );
}

// ---------------- documents
const STANDARD_DOCS = [["pan", "PAN"], ["aadhaar", "Aadhaar"], ["uan", "UAN"], ["class10", "10th"], ["class12", "12th"], ["degree", "Degree"]];
const MAX_FILE = 5 * 1024 * 1024;

function Documents({ staff, onChanged }) {
  const { can } = useAuth();
  const run = useAction();
  const types = useLoad(() => api.get("/api/document-types"), []).data || [];
  const [uploading, setUploading] = useState(false);
  const [rejecting, setRejecting] = useState(null);
  const docs = staff.documents || [];
  const typeOf = (code) => types.find((t) => t.code === code);
  const usable = docs.filter((d) => d.status !== "rejected");
  const missing = STANDARD_DOCS.filter(([code]) => !usable.some((d) => d.doc_type === code)).map(([, l]) => l);
  const verify = (d) => run(async () => { await api.post(`/api/staff/documents/${d.id}/verify`, { status: "verified" }); onChanged(); }, "Document verified");
  const remove = (d) => {
    if (!window.confirm(`Delete ${d.label || d.doc_type}? This cannot be undone.`)) return;
    run(async () => { await api.del(`/api/staff/documents/${d.id}`); onChanged(); }, "Document deleted");
  };
  const detailText = (d) => {
    const fields = typeOf(d.doc_type)?.fields || [];
    const det = d.details || {};
    const keys = fields.length ? fields.filter((f) => f.key !== "degree").map((f) => [f.label, det[f.key]]) : Object.entries(det);
    return keys.filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => `${k}: ${v}`).join(" · ") || "-";
  };

  return (
    <Card title="Documents" actions={can("staff.write") && <button className="btn small primary" onClick={() => setUploading(true)}>+ Upload document</button>}>
      <div className="row" style={{ marginBottom: 10 }}>
        {missing.length
          ? <span><span className="badge warn">Missing</span> {missing.join(", ")}</span>
          : <span className="badge good">All standard documents uploaded</span>}
        {staff.status === "pending_kyc" && !docs.some((d) => d.status === "verified") && <span className="muted">Verify at least one document before activating.</span>}
      </div>
      <Table
        rows={docs}
        empty="No documents yet"
        columns={[
          { title: "Document", render: (d) => <><b>{d.label || typeOf(d.doc_type)?.label || d.doc_type}</b>{d.doc_type === "degree" && d.details?.degree && <div className="muted">{d.details.degree}{d.details.specialization ? ` · ${d.details.specialization}` : ""}</div>}</> },
          { title: "Number", render: (d) => d.doc_number || "-" },
          { title: "Details", render: (d) => <span style={{ whiteSpace: "normal" }}>{detailText(d)}</span> },
          { title: "Uploaded", render: (d) => <>{d.uploaded_via === "app" ? "Employee app" : "Dashboard"}<div className="muted">{fmt.dt(d.created_at)}</div></> },
          { title: "Status", render: (d) => <><Status value={d.status} />{d.status === "rejected" && d.reject_reason && <div className="muted" style={{ whiteSpace: "normal", maxWidth: 220 }}>{d.reject_reason}</div>}</> },
          {
            title: "",
            render: (d) => (
              <span className="row" style={{ flexWrap: "nowrap" }}>
                {d.has_file && <button className="btn small" title={d.file_name || ""} onClick={() => run(() => fetchFile(`/api/documents/${d.id}/file`))}>View</button>}
                {d.has_file && <button className="btn small ghost" onClick={() => run(() => fetchFile(`/api/documents/${d.id}/file`, d.file_name || `${d.doc_type}`))}>Download</button>}
                {can("kyc.verify") && d.status !== "verified" && <button className="btn small" onClick={() => verify(d)}>Verify</button>}
                {can("kyc.verify") && d.status !== "rejected" && <button className="btn small danger" onClick={() => setRejecting(d)}>Reject</button>}
                {can("staff.write") && <button className="btn small ghost" onClick={() => remove(d)} title="Delete">Delete</button>}
              </span>
            ),
          },
        ]}
      />
      {uploading && <UploadDoc staff={staff} types={types} docs={docs} onClose={() => setUploading(false)} onDone={onChanged} />}
      {rejecting && <ReasonDialog danger title={`Reject ${rejecting.label || rejecting.doc_type}`} confirmLabel="Reject" onClose={() => setRejecting(null)}
        onSubmit={(reason) => run(async () => { await api.post(`/api/staff/documents/${rejecting.id}/verify`, { status: "rejected", reason }); onChanged(); }, "Document rejected")} />}
    </Card>
  );
}

function UploadDoc({ staff, types, docs, onClose, onDone }) {
  const [code, setCode] = useState(() => (types.find((t) => !docs.some((d) => d.doc_type === t.code && d.status !== "rejected")) || types[0])?.code || "");
  const [number, setNumber] = useState("");
  const [details, setDetails] = useState({});
  const [file, setFile] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const t = types.find((x) => x.code === code);
  const exists = t && !t.multiple && docs.some((d) => d.doc_type === t.code && d.status !== "rejected");
  const fileError = file && file.size > MAX_FILE ? "File is larger than 5 MB" : null;
  const ready = t && !fileError && (!t.file_required || file) && (!t.has_number || number.trim());

  const submit = async () => {
    setBusy(true); setError(null);
    const form = new FormData();
    form.append("doc_type", code);
    if (t.has_number && number.trim()) form.append("doc_number", number.trim());
    const det = Object.fromEntries(Object.entries(details).filter(([, v]) => String(v).trim()));
    if (Object.keys(det).length) form.append("details", JSON.stringify(det));
    if (file) form.append("file", file);
    try {
      const res = await fetch(`/api/staff/${staff.id}/documents/upload`, { method: "POST", headers: { Authorization: `Bearer ${getToken()}` }, body: form });
      if (!res.ok) {
        let msg = `Upload failed (${res.status})`;
        try {
          const b = await res.json();
          if (typeof b?.detail === "string") msg = b.detail;
          else if (Array.isArray(b?.detail)) msg = b.detail.map((e) => e.msg).join("; ");
        } catch { /* not json */ }
        throw new Error(msg);
      }
      onDone(); onClose();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title="Upload document" onClose={onClose}>
      <Field label="Document type">
        <select value={code} onChange={(e) => { setCode(e.target.value); setNumber(""); setDetails({}); }}>
          {types.map((x) => <option key={x.code} value={x.code}>{x.label}</option>)}
        </select>
      </Field>
      {exists && <div className="note" style={{ marginBottom: 10 }}>This employee already has a {t.label}. Delete or reject it first if you want to replace it.</div>}
      {t?.has_number && <Field label={t.number_label || "Number"}><input value={number} onChange={(e) => setNumber(e.target.value)} /></Field>}
      {t?.fields?.length > 0 && (
        <div className="form-grid">
          {t.fields.map((f) => (
            <Field key={f.key} label={f.label}><input value={details[f.key] || ""} onChange={(e) => setDetails({ ...details, [f.key]: e.target.value })} /></Field>
          ))}
        </div>
      )}
      <Field label={`File${t?.file_required ? "" : " (optional)"}`} hint="PDF, JPG, PNG or WEBP · max 5 MB">
        <input type="file" accept=".pdf,.jpg,.jpeg,.png,.webp" onChange={(e) => setFile(e.target.files?.[0] || null)} />
      </Field>
      <ErrorNote error={fileError || error} />
      <div className="row end" style={{ marginTop: 10 }}>
        <button className="btn ghost" onClick={onClose}>Cancel</button>
        <button className="btn primary" disabled={!ready || busy} onClick={submit}>{busy ? "Uploading…" : "Upload"}</button>
      </div>
    </Modal>
  );
}

// ---------------- salary
function Salary({ staffId }) {
  const run = useAction();
  const sal = useLoad(() => api.get(`/api/staff/${staffId}/salary`), [staffId]);
  const [edit, setEdit] = useState(null);
  const s = sal.data;
  const startEdit = () => setEdit({
    monthly_gross: s?.monthly_gross ?? "", basic_pct: s?.basic_pct ?? 50, hra_pct_of_basic: s?.hra_pct_of_basic ?? 50,
    pf_enabled: s?.pf_enabled ?? true, professional_tax: s?.professional_tax ?? 200, bank_name: s?.bank_name || "",
    account_number: s?.account_number || "", ifsc: s?.ifsc || "", account_holder: s?.account_holder || "",
    effective_from: s?.effective_from || new Date().toISOString().slice(0, 10),
  });
  const set = (k) => (e) => setEdit({ ...edit, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const acctOk = !edit?.account_number || /^[0-9]{6,20}$/.test(edit.account_number);
  const ifscOk = !edit?.ifsc || /^[A-Z]{4}0[A-Z0-9]{6}$/.test(edit.ifsc);
  const save = async () => {
    const body = {
      monthly_gross: Number(edit.monthly_gross), basic_pct: Number(edit.basic_pct), hra_pct_of_basic: Number(edit.hra_pct_of_basic),
      pf_enabled: !!edit.pf_enabled, professional_tax: Number(edit.professional_tax),
      bank_name: edit.bank_name.trim() || null, account_number: edit.account_number.trim() || null,
      ifsc: edit.ifsc.trim() || null, account_holder: edit.account_holder.trim() || null, effective_from: edit.effective_from || null,
    };
    if (await run(() => api.put(`/api/staff/${staffId}/salary`, body), "Salary saved")) { setEdit(null); sal.reload(); }
  };

  return (
    <Card title="Salary" actions={edit
      ? <><button className="btn small" onClick={() => setEdit(null)}>Cancel</button>
          <button className="btn small primary" disabled={!(Number(edit.monthly_gross) > 0) || !acctOk || !ifscOk} onClick={save}>Save</button></>
      : <button className="btn small" onClick={startEdit}>{s ? "Edit" : "Set up salary"}</button>}>
      <ErrorNote error={sal.error} />
      {edit ? (
        <div className="form-grid">
          <Field label="Monthly gross (₹)"><input type="number" min="1" value={edit.monthly_gross} onChange={set("monthly_gross")} /></Field>
          <Field label="Basic (% of gross)"><input type="number" min="10" max="100" value={edit.basic_pct} onChange={set("basic_pct")} /></Field>
          <Field label="HRA (% of basic)"><input type="number" min="0" max="100" value={edit.hra_pct_of_basic} onChange={set("hra_pct_of_basic")} /></Field>
          <Field label="Professional tax (₹ / month)"><input type="number" min="0" max="2500" value={edit.professional_tax} onChange={set("professional_tax")} /></Field>
          <Field label="Provident fund"><label className="row" style={{ gap: 6 }}><input type="checkbox" checked={edit.pf_enabled} onChange={set("pf_enabled")} />Deduct employee PF (12% of basic)</label></Field>
          <Field label="Effective from"><input type="date" value={edit.effective_from} onChange={set("effective_from")} /></Field>
          <Field label="Bank name"><input value={edit.bank_name} onChange={set("bank_name")} /></Field>
          <Field label="Account holder"><input value={edit.account_holder} onChange={set("account_holder")} /></Field>
          <Field label="Account number" hint={acctOk ? "6–20 digits" : "Digits only, 6–20"}><input inputMode="numeric" value={edit.account_number} onChange={(e) => setEdit({ ...edit, account_number: e.target.value.replace(/\D/g, "") })} /></Field>
          <Field label="IFSC" hint={ifscOk ? "e.g. HDFC0001234" : "Format: 4 letters, 0, 6 letters/digits"}><input value={edit.ifsc} onChange={(e) => setEdit({ ...edit, ifsc: e.target.value.toUpperCase().trim() })} maxLength={11} /></Field>
        </div>
      ) : sal.loading && !s ? <Loading /> : !s ? (
        <div className="empty">No salary set up yet. Payslips are not generated for this employee until it is.</div>
      ) : (
        <div className="grid">
          <div><span className="muted">Monthly gross</span><div><b>{inr(s.monthly_gross)}</b></div></div>
          <div><span className="muted">Annual CTC</span><div><b>{inr(s.annual_ctc)}</b></div></div>
          <div><span className="muted">Basic ({s.basic_pct}% of gross)</span><div>{inr(s.breakup?.basic)}</div></div>
          <div><span className="muted">HRA ({s.hra_pct_of_basic}% of basic)</span><div>{inr(s.breakup?.hra)}</div></div>
          <div><span className="muted">Special allowance</span><div>{inr(s.breakup?.special)}</div></div>
          <div><span className="muted">PF / Professional tax</span><div>{s.pf_enabled ? "PF 12% of basic" : "No PF"} · PT {inr(s.professional_tax)}</div></div>
          <div><span className="muted">Bank</span><div>{s.bank_name || "-"}{s.account_holder ? ` · ${s.account_holder}` : ""}</div></div>
          <div><span className="muted">Account / IFSC</span><div>{s.account_number || "-"} · {s.ifsc || "-"}</div></div>
          <div><span className="muted">Effective from</span><div>{fmt.d(s.effective_from)}</div></div>
        </div>
      )}
    </Card>
  );
}
