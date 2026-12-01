import { api } from "../api";
import { Alert, PageHead, useAction, useSession } from "../components/ui";

export default function Reports() {
  const { can } = useSession();
  const action = useAction();
  const today = new Date().toISOString().slice(0, 10);
  if (!can("reports:export")) return <><PageHead title="Reports" /><Alert tone="info">Your role cannot export reports.</Alert></>;
  return (
    <>
      <PageHead title="Executive reporting" sub="Board-ready summaries generated from live data. Every export is recorded in the audit log." />
      <div className="grid two">
        <section className="card">
          <h2>Excel workbook</h2>
          <p className="muted">Summary, requirement-level gaps for all four frameworks, control gaps, risk register and vendor inventory, with filters and frozen headers.</p>
          <button className="primary" disabled={action.busy} onClick={() => action.run(() => api.download("/reports/executive.xlsx", `executive-report-${today}.xlsx`))}>Download .xlsx</button>
        </section>
        <section className="card">
          <h2>HTML report</h2>
          <p className="muted">A self-contained, printable page. Use the browser's “Print → Save as PDF” to produce a PDF.</p>
          <button className="primary" disabled={action.busy} onClick={() => action.run(() => api.download("/reports/executive.html", `executive-report-${today}.html`))}>Download .html</button>
        </section>
      </div>
      <Alert>{action.error}</Alert>
      <p className="muted small">Readiness percentages are an internal planning heuristic. They are not an audit opinion, certification or legal advice.</p>
    </>
  );
}
