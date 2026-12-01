import { FormEvent, useState } from "react";
import { api, Vendor } from "../api";
import { Alert, Badge, Drawer, Field, fmtDate, Loading, PageHead, useAction, useLoad, UserSelect, useSession } from "../components/ui";

const LEVELS = ["low", "medium", "high", "critical"];
const CLASSES = ["public", "internal", "confidential", "restricted"];

export default function Vendors() {
  const { can, userName } = useSession();
  const list = useLoad(() => api.get<Vendor[]>("/vendors"));
  const [edit, setEdit] = useState<Vendor | "new" | null>(null);
  return (
    <>
      <PageHead title="Vendors" sub="Third-party inventory. Contract flags record what you have on file; they are not legal advice."
        actions={can("vendors:manage") && <button className="primary" onClick={() => setEdit("new")}>Add vendor</button>} />
      <Loading error={list.error} loading={list.loading && !list.data} />
      {list.data && (
        <div className="card flush">
          <table className={can("vendors:manage") ? "clickable" : ""}>
            <thead><tr><th>Vendor</th><th>Criticality</th><th>Risk</th><th>Data</th><th>Personal data</th><th>DPA</th><th>Assurance</th><th>Next review</th><th>Owner</th><th>Status</th></tr></thead>
            <tbody>{list.data.map((v) => (
              <tr key={v.id} onClick={() => can("vendors:manage") && setEdit(v)}>
                <td>{v.name}<div className="muted small">{v.service}</div></td>
                <td><Badge value={v.criticality} /></td><td><Badge value={v.risk_rating} /></td><td>{v.data_classification}</td>
                <td>{v.processes_personal_data ? "Yes" : "No"}</td>
                <td>{v.dpa_missing ? <Badge value="missing" /> : v.dpa_signed ? "On file" : "—"}</td>
                <td className="small">{v.assurance_reports || "—"}</td>
                <td className={v.review_overdue ? "warn" : ""}>{fmtDate(v.next_review_date)}{v.review_overdue && " (overdue)"}</td>
                <td>{userName(v.owner_id)}</td><td><Badge value={v.status} /></td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {edit && <VendorDrawer vendor={edit === "new" ? null : edit} onClose={() => setEdit(null)} onDone={() => { setEdit(null); list.reload(); }} />}
    </>
  );
}

function VendorDrawer({ vendor, onClose, onDone }: { vendor: Vendor | null; onClose: () => void; onDone: () => void }) {
  const [owner, setOwner] = useState<string | null>(vendor?.owner_id ?? null);
  const action = useAction();
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const f = Object.fromEntries(fd) as Record<string, string>;
    const body = {
      name: f.name, service: f.service, website: f.website || null, criticality: f.criticality, risk_rating: f.risk_rating,
      data_classification: f.data_classification, processes_personal_data: fd.has("processes_personal_data"),
      dpa_signed: fd.has("dpa_signed"), baa_signed: fd.has("baa_signed"), assurance_reports: f.assurance_reports, status: f.status,
      last_review_date: f.last_review_date || null, next_review_date: f.next_review_date || null, notes: f.notes, owner_id: owner,
    };
    action.run(() => (vendor ? api.patch(`/vendors/${vendor.id}`, body) : api.post("/vendors", body)), onDone);
  };
  const select = (name: string, options: string[], value: string) => (
    <select name={name} defaultValue={value}>{options.map((o) => <option key={o}>{o}</option>)}</select>
  );
  return (
    <Drawer title={vendor ? vendor.name : "Add vendor"} onClose={onClose}>
      <form className="form-grid" onSubmit={submit}>
        <Field label="Name"><input name="name" defaultValue={vendor?.name} required /></Field>
        <Field label="Website"><input name="website" type="url" defaultValue={vendor?.website ?? ""} /></Field>
        <Field label="Service provided" wide><input name="service" defaultValue={vendor?.service} /></Field>
        <Field label="Criticality">{select("criticality", LEVELS, vendor?.criticality ?? "medium")}</Field>
        <Field label="Risk rating">{select("risk_rating", LEVELS, vendor?.risk_rating ?? "medium")}</Field>
        <Field label="Data classification">{select("data_classification", CLASSES, vendor?.data_classification ?? "internal")}</Field>
        <Field label="Status">{select("status", ["active", "onboarding", "offboarded"], vendor?.status ?? "active")}</Field>
        <Field label="Owner"><UserSelect value={owner} onChange={setOwner} /></Field>
        <Field label="Assurance reports"><input name="assurance_reports" defaultValue={vendor?.assurance_reports} placeholder="SOC 2 Type II, ISO 27001" /></Field>
        <Field label="Last review"><input type="date" name="last_review_date" defaultValue={vendor?.last_review_date ?? ""} /></Field>
        <Field label="Next review"><input type="date" name="next_review_date" defaultValue={vendor?.next_review_date ?? ""} /></Field>
        <div className="wide checks">
          <label><input type="checkbox" name="processes_personal_data" defaultChecked={vendor?.processes_personal_data} /> Processes personal data</label>
          <label><input type="checkbox" name="dpa_signed" defaultChecked={vendor?.dpa_signed} /> DPA on file</label>
          <label><input type="checkbox" name="baa_signed" defaultChecked={vendor?.baa_signed} /> BAA on file</label>
        </div>
        <Field label="Notes" wide><textarea name="notes" rows={3} defaultValue={vendor?.notes} /></Field>
        <Alert>{action.error}</Alert>
        <div className="wide actions">
          <button className="primary" disabled={action.busy}>{vendor ? "Save" : "Add vendor"}</button>
          {vendor && <button type="button" className="ghost bad" onClick={() => window.confirm("Delete this vendor?") && action.run(() => api.del(`/vendors/${vendor.id}`), onDone)}>Delete</button>}
        </div>
      </form>
    </Drawer>
  );
}
