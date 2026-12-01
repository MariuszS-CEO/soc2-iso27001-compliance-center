import { api, Dashboard as D } from "../api";
import { Badge, Heatmap, Loading, PageHead, Stat, StackedBar, useLoad } from "../components/ui";

export default function Dashboard() {
  const { data: d, error, loading } = useLoad(() => api.get<D>("/dashboard"));
  if (!d) return <Loading error={error} loading={loading} />;
  const ev = d.evidence;
  return (
    <>
      <PageHead title="Audit readiness" sub={`${d.tenant} · as of ${d.as_of}`} />
      <div className="grid stats">
        <Stat label="Control readiness" value={`${d.overall_readiness_pct}%`} hint={`${d.controls.by_gap.implemented} of ${d.controls.total} controls fully implemented`} tone="accent" />
        <Stat label="Controls missing" value={d.controls.by_gap.missing} hint={`${d.controls.by_gap.partial} partial · ${d.controls.review_overdue} reviews overdue`} />
        <Stat label="Evidence" value={`${ev.accepted_current} current`} hint={`${ev.pending_review} pending · ${ev.expired} expired · ${ev.expiring_30d} expiring in 30d`} />
        <Stat label="Open risks" value={d.risks.open} hint={`${d.risks.by_severity.critical ?? 0} critical · ${d.risks.by_severity.high ?? 0} high`} />
      </div>

      <div className="grid two">
        <section className="card">
          <h2>Framework readiness</h2>
          {d.frameworks.map((f) => (
            <div key={f.code} className="fw-row">
              <div className="fw-head">
                <a href={`#/gaps`}><strong>{f.name}</strong></a> <span className="muted small">{f.version}</span>
                <span className="fw-pct">{f.readiness_pct}%</span>
              </div>
              <StackedBar counts={f.counts} />
              <div className="muted small">{f.counts.implemented} implemented · {f.counts.partial} partial · {f.counts.missing} missing · {f.counts.not_applicable} n/a of {f.requirements}</div>
            </div>
          ))}
          <p className="muted small">{d.disclaimer}</p>
        </section>
        <section className="card">
          <h2>Needs attention</h2>
          {d.attention.length ? <ul className="attention">{d.attention.map((a) => <li key={a}>{a}</li>)}</ul> : <p className="muted">Nothing outstanding.</p>}
          <h2>Third parties</h2>
          <p>{d.vendors.active} active vendors · {d.vendors.review_overdue} reviews overdue · {d.vendors.personal_data_without_dpa} with personal data and no DPA recorded</p>
          <h2>Policies</h2>
          <p>{d.policies.by_status.approved ?? 0} approved · {d.policies.by_status.in_review ?? 0} in review · {d.policies.by_status.draft ?? 0} draft · {d.policies.review_overdue} review overdue</p>
        </section>
      </div>

      <div className="grid two">
        <section className="card"><h2>Risk heatmap (open risks)</h2><Heatmap matrix={d.risks.heatmap} /></section>
        <section className="card">
          <h2>Top risks</h2>
          <table>
            <thead><tr><th>Ref</th><th>Risk</th><th>Score</th><th>Treatment</th><th>Owner</th></tr></thead>
            <tbody>{d.risks.top.map((r) => (
              <tr key={r.id}><td>{r.ref}</td><td>{r.title}</td><td><Badge value={r.severity} /> {r.score}</td><td>{r.treatment}</td><td>{r.owner ?? "—"}</td></tr>
            ))}</tbody>
          </table>
        </section>
      </div>
    </>
  );
}
