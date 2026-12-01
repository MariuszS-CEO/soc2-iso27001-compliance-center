import { FormEvent, useState } from "react";
import { api, Control, Evidence } from "../api";
import { Alert, Badge, Drawer, Field, fmtDate, Loading, PageHead, useAction, useLoad, useSession } from "../components/ui";

const KINDS = ["document", "screenshot", "config_export", "report", "log_extract", "link"];

export default function EvidencePage() {
  const { can, me, userName } = useSession();
  const [status, setStatus] = useState("");
  const [uploading, setUploading] = useState(false);
  const list = useLoad(() => api.get<Evidence[]>("/evidence", { status }), [status]);
  const controls = useLoad(() => api.get<Control[]>("/controls"));
  const codes = Object.fromEntries((controls.data ?? []).map((c) => [c.id, c.code]));
  const action = useAction();

  const review = (e: Evidence, decision: "accepted" | "rejected") => {
    const comment = decision === "rejected" ? window.prompt("Reason for rejection") : "";
    if (comment === null) return;
    action.run(() => api.post(`/evidence/${e.id}/review`, { decision, comment }), list.reload);
  };

  return (
    <>
      <PageHead
        title="Evidence"
        sub="Artifacts that prove controls operate. Only accepted, unexpired evidence counts toward readiness."
        actions={can("evidence:submit") && <button className="primary" onClick={() => setUploading(true)}>Add evidence</button>}
      />
      <div className="filters">
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All statuses</option>
          <option value="pending_review">Pending review</option><option value="accepted">Accepted</option><option value="rejected">Rejected</option>
        </select>
      </div>
      <Alert>{action.error}</Alert>
      <Loading error={list.error} loading={list.loading && !list.data} />
      {list.data && (
        <div className="card flush">
          <table>
            <thead><tr><th>Evidence</th><th>Controls</th><th>Status</th><th>Collected</th><th>Valid until</th><th>Submitted by</th><th /></tr></thead>
            <tbody>{list.data.map((e) => (
              <tr key={e.id}>
                <td>{e.title}<div className="muted small">{e.kind.replace("_", " ")}{e.file_name && ` · ${e.file_name}`}{e.review_comment && e.status === "rejected" && ` · ${e.review_comment}`}</div></td>
                <td>{e.control_ids.map((id) => <span key={id} className="chip mono">{codes[id] ?? "…"}</span>)}</td>
                <td><Badge value={e.status} />{e.is_expired && <> <Badge value="expired" tone="red" /></>}</td>
                <td>{fmtDate(e.collected_on)}</td>
                <td>{fmtDate(e.valid_until)}</td>
                <td>{userName(e.uploaded_by)}</td>
                <td className="nowrap">
                  {e.file_name && <button className="ghost small" onClick={() => action.run(() => api.download(`/evidence/${e.id}/download`, e.file_name!))}>Download</button>}
                  {e.source_url && <a className="small" href={e.source_url} target="_blank" rel="noopener noreferrer">Link</a>}
                  {can("evidence:review") && e.status === "pending_review" && e.uploaded_by !== me.user.id && (
                    <><button className="ghost small ok" onClick={() => review(e, "accepted")}>Accept</button>
                      <button className="ghost small bad" onClick={() => review(e, "rejected")}>Reject</button></>
                  )}
                </td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {uploading && <UploadDrawer controls={controls.data ?? []} onClose={() => setUploading(false)} onDone={() => { setUploading(false); list.reload(); }} />}
    </>
  );
}

function UploadDrawer({ controls, onClose, onDone }: { controls: Control[]; onClose: () => void; onDone: () => void }) {
  const today = new Date().toISOString().slice(0, 10);
  const [selected, setSelected] = useState<string[]>([]);
  const action = useAction();
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    form.delete("control_ids");
    selected.forEach((id) => form.append("control_ids", id));
    for (const key of ["valid_until", "source_url"]) if (!form.get(key)) form.delete(key);
    const file = form.get("file");
    if (file instanceof File && !file.size) form.delete("file");
    action.run(() => api.post("/evidence", form), onDone);
  };
  return (
    <Drawer title="Add evidence" onClose={onClose}>
      <form className="form-grid" onSubmit={submit}>
        <Field label="Title" wide><input name="title" required maxLength={300} /></Field>
        <Field label="Type"><select name="kind">{KINDS.map((k) => <option key={k} value={k}>{k.replace("_", " ")}</option>)}</select></Field>
        <Field label="Collected on"><input type="date" name="collected_on" defaultValue={today} required /></Field>
        <Field label="Valid until"><input type="date" name="valid_until" /></Field>
        <Field label="Source URL"><input type="url" name="source_url" placeholder="https://" /></Field>
        <Field label="File (PDF, image, CSV, XLSX, DOCX, TXT, MD, JSON, ZIP)" wide><input type="file" name="file" /></Field>
        <Field label="Description" wide><textarea name="description" rows={2} /></Field>
        <Field label={`Linked controls (${selected.length})`} wide>
          <select multiple size={8} value={selected} onChange={(e) => setSelected(Array.from(e.target.selectedOptions, (o) => o.value))}>
            {controls.map((c) => <option key={c.id} value={c.id}>{c.code} · {c.title}</option>)}
          </select>
        </Field>
        <Alert>{action.error}</Alert>
        <div className="wide"><button className="primary" disabled={action.busy}>Submit for review</button></div>
      </form>
    </Drawer>
  );
}
