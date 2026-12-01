import { FormEvent } from "react";
import { api, AuditEvent, Role, User } from "../api";
import { Alert, Badge, Field, fmtDate, Loading, PageHead, useAction, useLoad, useSession } from "../components/ui";

const ROLES: Role[] = ["owner", "admin", "compliance_manager", "contributor", "auditor_readonly"];

export default function Users() {
  const { can, me, userName } = useSession();
  const users = useLoad(() => api.get<User[]>("/users"));
  const events = useLoad(() => (can("audit_log:view") ? api.get<{ items: AuditEvent[] }>("/audit-events", { limit: 100 }) : Promise.resolve({ items: [] })));
  const action = useAction();
  const manage = can("users:manage");

  const create = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const f = Object.fromEntries(new FormData(form));
    action.run(() => api.post("/users", f), () => { form.reset(); users.reload(); });
  };
  const update = (u: User, patch: Partial<User>) => action.run(() => api.patch(`/users/${u.id}`, patch), users.reload);

  return (
    <>
      <PageHead title="Users & audit log" sub="Roles are enforced by the API on every request." />
      <Alert>{action.error}</Alert>
      <Loading error={users.error} loading={users.loading && !users.data} />
      {users.data && (
        <section className="card flush">
          <table>
            <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Last sign-in</th></tr></thead>
            <tbody>{users.data.map((u) => (
              <tr key={u.id}>
                <td>{u.full_name}</td><td>{u.email}</td>
                <td>{manage && u.id !== me.user.id ? (
                  <select value={u.role} onChange={(e) => update(u, { role: e.target.value as Role })}>{ROLES.map((r) => <option key={r} value={r}>{r.replace("_", " ")}</option>)}</select>
                ) : u.role.replace("_", " ")}</td>
                <td>{manage && u.id !== me.user.id ? (
                  <button className="ghost small" onClick={() => update(u, { is_active: !u.is_active })}>{u.is_active ? "Deactivate" : "Activate"}</button>
                ) : <Badge value={u.is_active ? "active" : "retired"} />}</td>
                <td>{fmtDate(u.last_login_at)}</td>
              </tr>
            ))}</tbody>
          </table>
        </section>
      )}
      {manage && (
        <section className="card">
          <h2>Invite user</h2>
          <form className="form-grid" onSubmit={create}>
            <Field label="Full name"><input name="full_name" required /></Field>
            <Field label="Email"><input name="email" type="email" required /></Field>
            <Field label="Role"><select name="role" defaultValue="contributor">{ROLES.map((r) => <option key={r} value={r}>{r.replace("_", " ")}</option>)}</select></Field>
            <Field label="Initial password (12+ chars, mixed)"><input name="password" type="password" minLength={12} required autoComplete="new-password" /></Field>
            <div className="wide"><button className="primary" disabled={action.busy}>Create user</button></div>
          </form>
        </section>
      )}
      {can("audit_log:view") && (
        <section className="card">
          <h2>Audit log</h2>
          {events.data && (
            <table>
              <thead><tr><th>When</th><th>Actor</th><th>Action</th><th>Entity</th></tr></thead>
              <tbody>{events.data.items.map((e) => (
                <tr key={e.id}><td className="nowrap">{new Date(e.created_at).toLocaleString()}</td><td>{userName(e.actor_id)}</td><td className="mono">{e.action}</td><td className="small">{e.entity_type}</td></tr>
              ))}</tbody>
            </table>
          )}
        </section>
      )}
    </>
  );
}
