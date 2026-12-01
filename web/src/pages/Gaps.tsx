import { useState } from "react";
import { api, GapReport } from "../api";
import { Badge, Loading, PageHead, StackedBar, useLoad } from "../components/ui";

export default function Gaps() {
  const [onlyGaps, setOnlyGaps] = useState(true);
  const [active, setActive] = useState("SOC2");
  const { data, error, loading } = useLoad(() => api.get<GapReport>("/gaps", { only_gaps: onlyGaps }), [onlyGaps]);
  if (!data) return <Loading error={error} loading={loading} />;
  const fw = data.frameworks.find((f) => f.code === active) ?? data.frameworks[0];
  return (
    <>
      <PageHead title="Gap analysis" sub="Requirement status rolls up from mapped controls and their current evidence." />
      <div className="tabs" role="tablist">
        {data.frameworks.map((f) => (
          <button key={f.code} role="tab" aria-selected={f.code === fw.code} className={f.code === fw.code ? "tab active" : "tab"} onClick={() => setActive(f.code)}>
            {f.name} <span className="muted">{f.readiness_pct}%</span>
          </button>
        ))}
      </div>
      <section className="card">
        <div className="row spread">
          <div><strong>{fw.name}</strong> <span className="muted">{fw.version}</span></div>
          <label className="small"><input type="checkbox" checked={onlyGaps} onChange={(e) => setOnlyGaps(e.target.checked)} /> Only show gaps</label>
        </div>
        <StackedBar counts={fw.counts} />
        <p className="muted small">{fw.counts.implemented} implemented · {fw.counts.partial} partial · {fw.counts.missing} missing · {fw.counts.not_applicable} not applicable</p>
        <table>
          <thead><tr><th>Requirement</th><th>Title</th><th>Category</th><th>Status</th><th>Mapped controls</th></tr></thead>
          <tbody>{fw.requirements.map((r) => (
            <tr key={r.id}><td className="mono">{r.ref}</td><td>{r.title}</td><td className="small">{r.category}</td><td><Badge value={r.status} /></td>
              <td>{r.controls.length ? r.controls.map((c) => <span key={c} className="chip mono">{c}</span>) : <span className="warn">unmapped</span>}</td></tr>
          ))}</tbody>
        </table>
      </section>
      <section className="card">
        <h2>Control gaps</h2>
        <table>
          <thead><tr><th>Control</th><th>Declared</th><th>Gap</th><th>Why</th></tr></thead>
          <tbody>{data.controls.items.map((c) => (
            <tr key={c.id}><td><span className="mono">{c.code}</span> {c.title}</td><td><Badge value={c.declared_status} /></td><td><Badge value={c.gap_status} /></td><td className="small">{c.reason}</td></tr>
          ))}</tbody>
        </table>
        <p className="muted small">{data.disclaimer}</p>
      </section>
    </>
  );
}
