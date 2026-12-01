import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from "react";
import type { Counts, Me, User } from "../api";

// ---- session --------------------------------------------------------------------------------
export interface Session { me: Me; users: User[]; can: (permission: string) => boolean; userName: (id: string | null) => string }
export const SessionContext = createContext<Session | null>(null);
export function useSession(): Session {
  const s = useContext(SessionContext);
  if (!s) throw new Error("SessionContext missing");
  return s;
}

// ---- data loading ---------------------------------------------------------------------------
export function useLoad<T>(load: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const run = useCallback(load, deps);
  const reload = useCallback(() => {
    setLoading(true);
    run().then((d) => { setData(d); setError(null); })
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  }, [run]);
  useEffect(reload, [reload]);
  return { data, error, loading, reload };
}

/** Runs a mutation, surfaces its error, and refreshes on success. */
export function useAction() {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<unknown>, after?: () => void) => {
    setBusy(true); setError(null);
    try { await fn(); after?.(); return true; }
    catch (e) { setError((e as Error).message); return false; }
    finally { setBusy(false); }
  };
  return { error, busy, run, clear: () => setError(null) };
}

// ---- presentation ---------------------------------------------------------------------------
export const label = (v: string) => v.replace(/_/g, " ");
export const fmtDate = (v: string | null | undefined) => (v ? new Date(v.length === 10 ? `${v}T00:00:00` : v).toLocaleDateString() : "—");

const TONES: Record<string, string> = {
  implemented: "green", accepted: "green", approved: "green", active: "green", closed: "green", low: "green",
  partial: "amber", in_progress: "amber", pending_review: "amber", in_review: "amber", medium: "amber", onboarding: "amber", in_treatment: "amber",
  missing: "red", rejected: "red", high: "orange", critical: "red", open: "red", not_started: "red",
  not_applicable: "gray", retired: "gray", draft: "blue", offboarded: "gray", accepted_risk: "gray",
};
export function Badge({ value, tone }: { value: string; tone?: string }) {
  return <span className={`badge ${tone ?? TONES[value] ?? "gray"}`}>{label(value)}</span>;
}

export function Stat({ label: l, value, hint, tone }: { label: string; value: ReactNode; hint?: string; tone?: string }) {
  return (
    <div className={`card stat ${tone ?? ""}`}>
      <div className="muted small">{l}</div>
      <div className="stat-value">{value}</div>
      {hint && <div className="muted small">{hint}</div>}
    </div>
  );
}

export function StackedBar({ counts }: { counts: Counts }) {
  const total = counts.implemented + counts.partial + counts.missing + counts.not_applicable || 1;
  return (
    <div className="stacked" role="img" aria-label={`implemented ${counts.implemented}, partial ${counts.partial}, missing ${counts.missing}`}>
      {(["implemented", "partial", "missing", "not_applicable"] as const).map((k) =>
        counts[k] ? <span key={k} className={`seg ${k}`} style={{ width: `${(100 * counts[k]) / total}%` }} title={`${label(k)}: ${counts[k]}`} /> : null)}
    </div>
  );
}

export function Heatmap({ matrix }: { matrix: number[][] }) {
  const tone = (l: number, i: number) => { const s = l * i; return s >= 20 ? "critical" : s >= 12 ? "high" : s >= 6 ? "medium" : "low"; };
  return (
    <div className="heatmap">
      <div className="heat-axis-y">Likelihood</div>
      <div className="heat-grid">
        {[5, 4, 3, 2, 1].map((l) => [1, 2, 3, 4, 5].map((i) => (
          <div key={`${l}-${i}`} className={`heat-cell ${tone(l, i)}`} title={`Likelihood ${l} × Impact ${i}`}>
            {matrix[l - 1][i - 1] || ""}
          </div>
        )))}
      </div>
      <div className="heat-axis-x">Impact →</div>
    </div>
  );
}

export function Drawer({ title, onClose, children }: { title: ReactNode; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside className="drawer" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
        <header className="drawer-head"><h2>{title}</h2><button className="ghost" onClick={onClose} aria-label="Close">✕</button></header>
        <div className="drawer-body">{children}</div>
      </aside>
    </div>
  );
}

export function Field({ label: l, children, wide }: { label: string; children: ReactNode; wide?: boolean }) {
  return <label className={`field ${wide ? "wide" : ""}`}><span>{l}</span>{children}</label>;
}

export function Alert({ children, tone = "error" }: { children: ReactNode; tone?: "error" | "info" }) {
  return children ? <div className={`alert ${tone}`} role={tone === "error" ? "alert" : "status"}>{children}</div> : null;
}

export function PageHead({ title, sub, actions }: { title: string; sub?: string; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div><h1>{title}</h1>{sub && <p className="muted">{sub}</p>}</div>
      <div className="actions">{actions}</div>
    </div>
  );
}

export function Loading({ error, loading }: { error: string | null; loading: boolean }) {
  if (error) return <Alert>{error}</Alert>;
  return loading ? <div className="muted pad">Loading…</div> : null;
}

export function UserSelect({ value, onChange, allowEmpty = true }: { value: string | null; onChange: (v: string | null) => void; allowEmpty?: boolean }) {
  const { users } = useSession();
  return (
    <select value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}>
      {allowEmpty && <option value="">Unassigned</option>}
      {users.filter((u) => u.is_active).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
    </select>
  );
}
