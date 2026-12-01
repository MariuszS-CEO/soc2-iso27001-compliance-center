import { useState } from "react";
import { api, Control, ControlDetail, ControlStatus, Framework } from "../api";
import { Alert, Badge, Drawer, Field, fmtDate, Loading, PageHead, useAction, useLoad, UserSelect, useSession } from "../components/ui";

const STATUSES: ControlStatus[] = ["not_started", "in_progress", "implemented", "not_applicable"];

export default function Controls() {
  const { can } = useSession();
  const [framework, setFramework] = useState("");
  const [gap, setGap] = useState("");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const frameworks = useLoad(() => api.get<Framework[]>("/frameworks"));
  const list = useLoad(() => api.get<Control[]>("/controls", { framework, gap_status: gap, q }), [framework, gap, q]);
  const action = useAction();

  return (
    <>
      <PageHead
        title="Controls"
        sub="Common control set with a crosswalk to every framework requirement it satisfies."
        actions={can("controls:manage") && list.data?.length === 0 && (
          <button className="primary" onClick={() => action.run(() => api.post("/controls/install-library"), list.reload)}>Install starter library</button>
        )}
      />
      <div className="filters">
        <input placeholder="Search code or title" value={q} onChange={(e) => setQ(e.target.value)} />
        <select value={framework} onChange={(e) => setFramework(e.target.value)}>
          <option value="">All frameworks</option>
          {frameworks.data?.map((f) => <option key={f.code} value={f.code}>{f.name}</option>)}
        </select>
        <select value={gap} onChange={(e) => setGap(e.target.value)}>
          <option value="">Any gap status</option>
          {["implemented", "partial", "missing", "not_applicable"].map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}
        </select>
      </div>
      <Alert>{action.error}</Alert>
      <Loading error={list.error} loading={list.loading && !list.data} />
      {list.data && (
        <div className="card flush">
          <table className="clickable">
            <thead><tr><th>Code</th><th>Control</th><th>Owner</th><th>Declared</th><th>Gap</th><th>Frameworks</th><th>Evidence</th></tr></thead>
            <tbody>{list.data.map((c) => (
              <tr key={c.id} onClick={() => setOpen(c.id)}>
                <td className="mono">{c.code}</td>
                <td>{c.title}<div className="muted small">{c.domain}{c.review_overdue && <> · <span className="warn">review overdue</span></>}</div></td>
                <td>{c.owner_name ?? <span className="muted">Unassigned</span>}</td>
                <td><Badge value={c.status} /></td>
                <td><Badge value={c.gap_status} /></td>
                <td>{c.frameworks.map((f) => <span key={f} className="chip">{f}</span>)}</td>
                <td>{c.evidence_count}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {open && <ControlDrawer id={open} onClose={() => setOpen(null)} onSaved={list.reload} />}
    </>
  );
}

function ControlDrawer({ id, onClose, onSaved }: { id: string; onClose: () => void; onSaved: () => void }) {
  const { me, can } = useSession();
  const { data: c, error, loading, reload } = useLoad(() => api.get<ControlDetail>(`/controls/${id}`), [id]);
  const [draft, setDraft] = useState<Partial<ControlDetail>>({});
  const action = useAction();
  if (!c) return <Drawer title="Control" onClose={onClose}><Loading error={error} loading={loading} /></Drawer>;

  const manager = can("controls:manage");
  const editable = manager || (can("controls:update_owned") && c.owner_id === me.user.id);
  const v = { ...c, ...draft };
  const set = (patch: Partial<ControlDetail>) => setDraft({ ...draft, ...patch });
  const save = () => action.run(() => api.patch(`/controls/${id}`, draft), () => { setDraft({}); reload(); onSaved(); });
  const grouped = c.mappings.reduce<Record<string, typeof c.mappings>>((acc, m) => ({ ...acc, [m.framework]: [...(acc[m.framework] ?? []), m] }), {});

  return (
    <Drawer title={<><span className="mono">{c.code}</span> {c.title}</>} onClose={onClose}>
      <p>{c.description}</p>
      <div className="row"><Badge value={c.gap_status} /><span className="muted small">Last reviewed {fmtDate(c.last_reviewed_at)} · every {c.review_frequency_days} days</span></div>
      {editable && (
        <div className="form-grid">
          <Field label="Declared status">
            <select value={v.status} onChange={(e) => set({ status: e.target.value as ControlStatus })}>
              {STATUSES.map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}
            </select>
          </Field>
          {manager && <Field label="Owner"><UserSelect value={v.owner_id} onChange={(owner_id) => set({ owner_id })} /></Field>}
          <Field label="Last reviewed"><input type="date" value={v.last_reviewed_at ?? ""} onChange={(e) => set({ last_reviewed_at: e.target.value || null })} /></Field>
          <Field label="Implementation notes" wide><textarea rows={3} value={v.implementation_notes} onChange={(e) => set({ implementation_notes: e.target.value })} /></Field>
          {v.status === "not_applicable" && (
            <Field label="Not-applicable justification" wide><textarea rows={2} value={v.na_justification} onChange={(e) => set({ na_justification: e.target.value })} /></Field>
          )}
          <Alert>{action.error}</Alert>
          <div className="wide"><button className="primary" disabled={action.busy || !Object.keys(draft).length} onClick={save}>Save changes</button></div>
        </div>
      )}
      {!editable && c.implementation_notes && <><h3>Implementation notes</h3><p>{c.implementation_notes}</p></>}
      <h3>Framework mappings ({c.mappings.length})</h3>
      {Object.entries(grouped).map(([fw, items]) => (
        <div key={fw} className="mapping"><strong>{fw}</strong>{items.map((m) => <div key={m.requirement_id} className="small"><span className="mono">{m.ref}</span> {m.title}</div>)}</div>
      ))}
      <h3>Evidence ({c.evidence.length})</h3>
      {c.evidence.length ? (
        <table><tbody>{c.evidence.map((e) => (
          <tr key={e.id}><td>{e.title}</td><td><Badge value={e.is_expired ? "missing" : e.status} tone={e.is_expired ? "red" : undefined} /></td><td className="small">{e.is_expired ? "expired " : "valid until "}{fmtDate(e.valid_until)}</td></tr>
        ))}</tbody></table>
      ) : <p className="muted">No evidence linked yet. Add it from the Evidence page.</p>}
    </Drawer>
  );
}
