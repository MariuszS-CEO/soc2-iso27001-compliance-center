import { FormEvent, useState } from "react";
import { api, Policy, PolicyVersion } from "../api";
import { Alert, Badge, Drawer, Field, fmtDate, Loading, PageHead, useAction, useLoad, UserSelect, useSession } from "../components/ui";

export default function Policies() {
  const { can, userName } = useSession();
  const list = useLoad(() => api.get<Policy[]>("/policies"));
  const [open, setOpen] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  return (
    <>
      <PageHead title="Policies" sub="Draft → in review → approved. Approved text is kept as an immutable version."
        actions={can("policies:manage") && <button className="primary" onClick={() => setCreating(true)}>New policy</button>} />
      <Loading error={list.error} loading={list.loading && !list.data} />
      {list.data && (
        <div className="card flush">
          <table className="clickable">
            <thead><tr><th>Code</th><th>Policy</th><th>Status</th><th>Version</th><th>Owner</th><th>Approved</th><th>Next review</th></tr></thead>
            <tbody>{list.data.map((p) => (
              <tr key={p.id} onClick={() => setOpen(p.id)}>
                <td className="mono">{p.code}</td>
                <td>{p.title}{p.is_sample && <span className="chip">sample</span>}</td>
                <td><Badge value={p.status} /></td><td>v{p.version}</td><td>{userName(p.owner_id)}</td>
                <td>{fmtDate(p.approved_at)}</td>
                <td className={p.review_overdue ? "warn" : ""}>{fmtDate(p.next_review_date)}{p.review_overdue && " (overdue)"}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {open && <PolicyDrawer id={open} onClose={() => setOpen(null)} onChanged={list.reload} />}
      {creating && <CreatePolicy onClose={() => setCreating(false)} onDone={(id) => { setCreating(false); list.reload(); setOpen(id); }} />}
    </>
  );
}

function CreatePolicy({ onClose, onDone }: { onClose: () => void; onDone: (id: string) => void }) {
  const action = useAction();
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    action.run(async () => { const p = await api.post<Policy>("/policies", { code: f.code, title: f.title, body: f.body }); onDone(p.id); });
  };
  return (
    <Drawer title="New policy" onClose={onClose}>
      <form className="form-grid" onSubmit={submit}>
        <Field label="Code"><input name="code" required pattern="[A-Za-z0-9][A-Za-z0-9._\-]*" placeholder="ISP-001" /></Field>
        <Field label="Title"><input name="title" required /></Field>
        <Field label="Body (Markdown)" wide><textarea name="body" rows={12} /></Field>
        <Alert>{action.error}</Alert>
        <div className="wide"><button className="primary" disabled={action.busy}>Create draft</button></div>
      </form>
    </Drawer>
  );
}

function PolicyDrawer({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const { can, me, userName } = useSession();
  const p = useLoad(() => api.get<Policy>(`/policies/${id}`), [id]);
  const versions = useLoad(() => api.get<PolicyVersion[]>(`/policies/${id}/versions`), [id]);
  const [body, setBody] = useState<string | null>(null);
  const [owner, setOwner] = useState<string | null | undefined>(undefined);
  const action = useAction();
  if (!p.data) return <Drawer title="Policy" onClose={onClose}><Loading error={p.error} loading={p.loading} /></Drawer>;
  const policy = p.data;
  const refresh = () => { setBody(null); setOwner(undefined); p.reload(); versions.reload(); onChanged(); };
  const manage = can("policies:manage") && policy.status !== "retired";
  const step = (path: string) => action.run(() => api.post(`/policies/${id}/${path}`), refresh);

  return (
    <Drawer title={<><span className="mono">{policy.code}</span> {policy.title}</>} onClose={onClose}>
      <div className="row"><Badge value={policy.status} /><span className="muted small">v{policy.version} · last edited by {userName(policy.last_edited_by)}{policy.approved_by && ` · approved by ${userName(policy.approved_by)}`}</span></div>
      {manage && (
        <div className="form-grid">
          <Field label="Owner"><UserSelect value={owner === undefined ? policy.owner_id : owner} onChange={setOwner} /></Field>
          <Field label="Body (Markdown)" wide><textarea rows={14} className="mono" value={body ?? policy.body ?? ""} onChange={(e) => setBody(e.target.value)} /></Field>
          {policy.status === "approved" && body !== null && <Alert tone="info">Saving will start draft v{policy.version + 1}; v{policy.version} stays on record.</Alert>}
        </div>
      )}
      {!manage && <pre className="policy-body">{policy.body}</pre>}
      <Alert>{action.error}</Alert>
      <div className="actions">
        {manage && (body !== null || owner !== undefined) && (
          <button className="primary" disabled={action.busy} onClick={() => action.run(() => api.patch(`/policies/${id}`, {
            ...(body !== null ? { body } : {}), ...(owner !== undefined ? { owner_id: owner } : {}) }), refresh)}>Save</button>
        )}
        {manage && policy.status === "draft" && <button onClick={() => step("submit")}>Submit for review</button>}
        {can("policies:approve") && policy.status === "in_review" && (
          <button className="primary" disabled={policy.last_edited_by === me.user.id} title={policy.last_edited_by === me.user.id ? "The last editor cannot approve" : ""} onClick={() => step("approve")}>Approve</button>
        )}
        {manage && <button className="ghost bad" onClick={() => window.confirm("Retire this policy?") && step("retire")}>Retire</button>}
      </div>
      <h3>Approved versions</h3>
      {versions.data?.length ? (
        <table><tbody>{versions.data.map((v) => <tr key={v.version}><td>v{v.version}</td><td>{fmtDate(v.approved_at)}</td><td>{userName(v.approved_by)}</td></tr>)}</tbody></table>
      ) : <p className="muted">Not approved yet.</p>}
    </Drawer>
  );
}
