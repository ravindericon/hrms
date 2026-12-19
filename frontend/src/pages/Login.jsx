import { useState } from "react";
import { useAuth } from "../auth";

export default function Login() {
  const { login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await login(email, password);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login">
      <form className="card" onSubmit={submit}>
        <div className="login-brand">
          <img src="/favicon.svg" alt="" width="44" height="44" />
          <div><span className="lb-emp">Empvanta</span> <span className="lb-hrms">HRMS</span><div className="lb-tag">SMART ATTENDANCE &amp; HR MANAGEMENT</div></div>
        </div>
        <p className="muted">Sign in to the workforce attendance dashboard.</p>
        {error && <div className="alert">{error}</div>}
        <label className="field"><span>Email</span>
          <input type="email" autoFocus required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="field"><span>Password</span>
          <input type="password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        <button className="btn primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      </form>
    </div>
  );
}
