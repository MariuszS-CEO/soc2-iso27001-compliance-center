import { useCallback, useEffect, useMemo, useState } from "react";
import { api, auth, Me, User } from "./api";
import { Session, SessionContext } from "./components/ui";
import Controls from "./pages/Controls";
import Dashboard from "./pages/Dashboard";
import EvidencePage from "./pages/Evidence";
import Gaps from "./pages/Gaps";
import Login from "./pages/Login";
import Policies from "./pages/Policies";
import Reports from "./pages/Reports";
import Risks from "./pages/Risks";
import Users from "./pages/Users";
import Vendors from "./pages/Vendors";

const ROUTES = [
  { path: "dashboard", label: "Dashboard", icon: "◧", page: Dashboard },
  { path: "controls", label: "Controls", icon: "☷", page: Controls },
  { path: "evidence", label: "Evidence", icon: "⎘", page: EvidencePage },
  { path: "policies", label: "Policies", icon: "§", page: Policies },
  { path: "risks", label: "Risk register", icon: "⚠", page: Risks },
  { path: "vendors", label: "Vendors", icon: "⇄", page: Vendors },
  { path: "gaps", label: "Gap analysis", icon: "◔", page: Gaps },
  { path: "reports", label: "Reports", icon: "⤓", page: Reports },
  { path: "admin", label: "Users & audit log", icon: "⚙", page: Users },
] as const;

const currentPath = () => window.location.hash.replace(/^#\/?/, "") || "dashboard";

export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  const [path, setPath] = useState(currentPath());
  const [booting, setBooting] = useState(Boolean(auth.get()));

  const loadSession = useCallback(async () => {
    try {
      const [m, u] = await Promise.all([api.get<Me>("/auth/me"), api.get<User[]>("/users")]);
      setMe(m); setUsers(u);
    } catch { setMe(null); }
    finally { setBooting(false); }
  }, []);

  useEffect(() => {
    if (auth.get()) loadSession();
    const onHash = () => setPath(currentPath());
    const onLogout = () => setMe(null);
    window.addEventListener("hashchange", onHash);
    window.addEventListener("cc:logout", onLogout);
    return () => { window.removeEventListener("hashchange", onHash); window.removeEventListener("cc:logout", onLogout); };
  }, [loadSession]);

  const session = useMemo<Session | null>(() => me && {
    me, users,
    can: (p: string) => me.permissions.includes(p),
    userName: (id: string | null) => users.find((u) => u.id === id)?.full_name ?? "—",
  }, [me, users]);

  if (booting) return <div className="center muted">Loading…</div>;
  if (!session) return <Login onLoggedIn={loadSession} />;

  const route = ROUTES.find((r) => r.path === path) ?? ROUTES[0];
  const Page = route.page;
  const logout = async () => { await api.post("/auth/logout").catch(() => undefined); auth.clear(); setMe(null); };

  return (
    <SessionContext.Provider value={session}>
      <div className="shell">
        <nav className="sidebar" aria-label="Main">
          <div className="brand"><span className="logo">◆</span> Compliance Center</div>
          <div className="tenant">{session.me.tenant.name}</div>
          {ROUTES.map((r) => (
            <a key={r.path} href={`#/${r.path}`} className={r.path === route.path ? "active" : ""}>
              <span className="icon" aria-hidden>{r.icon}</span>{r.label}
            </a>
          ))}
          <div className="sidebar-foot">
            <div>{session.me.user.full_name}</div>
            <div className="muted small">{session.me.user.role.replace(/_/g, " ")}</div>
            <button className="ghost small" onClick={logout}>Sign out</button>
          </div>
        </nav>
        <main className="content"><Page key={route.path} /></main>
      </div>
    </SessionContext.Provider>
  );
}
