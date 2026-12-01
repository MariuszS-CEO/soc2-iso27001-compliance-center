import { FormEvent, useState } from "react";
import { api, auth } from "../api";
import { Alert, Field } from "../components/ui";

export default function Login({ onLoggedIn }: { onLoggedIn: () => void }) {
  const [tenant, setTenant] = useState("brightpath");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      const res = await api.post<{ access_token: string }>("/auth/login", { tenant, email, password });
      auth.set(res.access_token);
      onLoggedIn();
    } catch (err) { setError((err as Error).message); }
    finally { setBusy(false); }
  };

  return (
    <div className="login">
      <form className="card login-card" onSubmit={submit}>
        <div className="brand big"><span className="logo">◆</span> Compliance Center</div>
        <p className="muted">SOC 2 · ISO 27001 · NIST CSF · GDPR</p>
        <Field label="Workspace"><input value={tenant} onChange={(e) => setTenant(e.target.value)} required autoComplete="organization" /></Field>
        <Field label="Email"><input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username" /></Field>
        <Field label="Password"><input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" /></Field>
        <Alert>{error}</Alert>
        <button className="primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        <p className="muted small">
          Demo workspace <code>brightpath</code> is fictional sample data. Example user:{" "}
          <code>marcus.chen@brightpath.example</code> (compliance manager).
        </p>
      </form>
    </div>
  );
}
