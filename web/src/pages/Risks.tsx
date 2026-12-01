import { FormEvent, useState } from "react";
import { api, Control, Risk } from "../api";
import { Alert, Badge, Drawer, Field, fmtDate, Heatmap, Loading, PageHead, useAction, useLoad, UserSelect, useSession } from "../components/ui";

const TREATMENTS = ["mitigate", "accept", "transfer", "avoid"];
const STATUSES = ["open", "in_treatment", "accepted", "closed"];
const SCALE = [1, 2, 3, 4, 5];

export default function Risks() {
  const { can, userName } = useSession();
  const list = useLoad(() => api.get<Risk[]>("/risks"));
  const controls = useLoad(() => api.get<Control[]>("/controls"));
  const [edit, setEdit] = useState<Risk | "new" | null>(null);
  const matrix = SCALE.map((l) => SCALE.map((i) => (list.data ?? []).filter((r) => r.status !== "closed" && r.likelihood === l && r.impact === i).length));
  const codes = Object.fromEntries((controls.data ?? []).map((c) => [c.id, c.code]));
  return (
    <>
      <PageHead title="Risk register" sub="Inherent score = likelihood × impact (1–5). Residual score reflects treatment."
        actions={can("risks:manage") && <button className="primary" onClick={() => setEdit("new")}>New risk</button>} />
      <Loading error={list.error} loading={list.loading && !list.data} />
      {list.data && (
        <div className="grid risk-layout">
          <section className="card"><h2>Heatmap</h2><Heatmap matrix={matrix} /></section>
          <section className="card flush">
            <table className={can("risks:manage") ? "clickable" : ""}>
              <thead><tr><th>Ref</th><th>Risk</th><th>Score</th><th>Residual</th><th>Treatment</th><th>Status</th><th>Owner</th><th>Due</th><th>Controls</th></tr></thead>
              <tbody>{list.data.map((r) => (
                <tr key={r.id} onClick={() => can("risks:manage") && setEdit(r)}>
                  <td className="mono">{r.ref}</td><td>{r.title}<div className="muted small">{r.category}</div></td>
                  <td><Badge value={r.severity} /> {r.inherent_score}</td><td>{r.residual_score ?? "—"}</td>
                  <td>{r.treatment}</td><td><Badge value={r.status} /></td><td>{userName(r.owner_id)}</td><td>{fmtDate(r.due_date)}</td>
                  <td>{r.control_ids.map((id) => <span key={id} className="chip mono">{codes[id] ?? "…"}</span>)}</td>
                </tr>
              ))}</tbody>
            </table>
          </section>
        </div>
      )}
      {edit && <RiskDrawer risk={edit === "new" ? null : edit} controls={controls.data ?? []} onClose={() => setEdit(null)} onDone={() => { setEdit(null); list.reload(); }} />}
    </>
  );
}

function RiskDrawer({ risk, controls, onClose, onDone }: { risk: Risk | null; controls: Control[]; onClose: () => void; onDone: () => void }) {
  const [owner, setOwner] = useState<string | null>(risk?.owner_id ?? null);
  const [linked, setLinked] = useState<string[]>(risk?.control_ids ?? []);
  const action = useAction();
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    const num = (k: string) => (f[k] ? Number(f[k]) : null);
    const body = {
      title: f.title, category: f.category, description: f.description, likelihood: num("likelihood"), impact: num("impact"),
      residual_likelihood: num("residual_likelihood"), residual_impact: num("residual_impact"), treatment: f.treatment,
      treatment_plan: f.treatment_plan, status: f.status, due_date: f.due_date || null, owner_id: owner, control_ids: linked,
    };
    action.run(() => (risk ? api.patch(`/risks/${risk.id}`, body) : api.post("/risks", { ...body, ref: f.ref })), onDone);
  };
  const scale = (name: string, value: number | null | undefined, optional = false) => (
    <select name={name} defaultValue={value ?? ""} required={!optional}>
      {optional && <option value="">—</option>}
      {SCALE.map((n) => <option key={n} value={n}>{n}</option>)}
    </select>
  );
  return (
    <Drawer title={risk ? `${risk.ref} ${risk.title}` : "New risk"} onClose={onClose}>
      <form className="form-grid" onSubmit={submit}>
        {!risk && <Field label="Reference"><input name="ref" required placeholder="R-012" /></Field>}
        <Field label="Title" wide><input name="title" defaultValue={risk?.title} required /></Field>
        <Field label="Category"><input name="category" defaultValue={risk?.category ?? "Security"} /></Field>
        <Field label="Owner"><UserSelect value={owner} onChange={setOwner} /></Field>
        <Field label="Likelihood">{scale("likelihood", risk?.likelihood)}</Field>
        <Field label="Impact">{scale("impact", risk?.impact)}</Field>
        <Field label="Residual likelihood">{scale("residual_likelihood", risk?.residual_likelihood, true)}</Field>
        <Field label="Residual impact">{scale("residual_impact", risk?.residual_impact, true)}</Field>
        <Field label="Treatment"><select name="treatment" defaultValue={risk?.treatment ?? "mitigate"}>{TREATMENTS.map((t) => <option key={t}>{t}</option>)}</select></Field>
        <Field label="Status"><select name="status" defaultValue={risk?.status ?? "open"}>{STATUSES.map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}</select></Field>
        <Field label="Due date"><input type="date" name="due_date" defaultValue={risk?.due_date ?? ""} /></Field>
        <Field label="Treatment plan / acceptance rationale" wide><textarea name="treatment_plan" rows={3} defaultValue={risk?.treatment_plan} /></Field>
        <Field label="Description" wide><textarea name="description" rows={2} defaultValue={risk?.description} /></Field>
        <Field label={`Mitigating controls (${linked.length})`} wide>
          <select multiple size={6} value={linked} onChange={(e) => setLinked(Array.from(e.target.selectedOptions, (o) => o.value))}>
            {controls.map((c) => <option key={c.id} value={c.id}>{c.code} · {c.title}</option>)}
          </select>
        </Field>
        <Alert>{action.error}</Alert>
        <div className="wide actions">
          <button className="primary" disabled={action.busy}>{risk ? "Save" : "Create risk"}</button>
          {risk && <button type="button" className="ghost bad" onClick={() => window.confirm("Delete this risk?") && action.run(() => api.del(`/risks/${risk.id}`), onDone)}>Delete</button>}
        </div>
      </form>
    </Drawer>
  );
}
