"""Audit-readiness dashboard metrics and executive report exports (Excel and HTML)."""

import html
import io
import uuid
from collections import Counter
from datetime import date, timedelta
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Control, Evidence, Policy, Risk, Tenant, User, Vendor
from app.services.gap import GapAnalysis, analyze, evidence_is_expired

DISCLAIMER = (
    "Readiness figures are an internal planning heuristic computed from self-reported control status "
    "and reviewed evidence. They are not an audit opinion, certification or legal advice."
)


def risk_severity(score: int) -> str:
    if score >= 20:
        return "critical"
    if score >= 12:
        return "high"
    if score >= 6:
        return "medium"
    return "low"


def control_review_overdue(c: Control, today: date) -> bool:
    if c.status == "not_applicable":
        return False
    if c.last_reviewed_at is None:
        return c.status == "implemented"
    return c.last_reviewed_at + timedelta(days=c.review_frequency_days) < today


def policy_review_overdue(p: Policy, today: date) -> bool:
    return p.status != "retired" and p.next_review_date is not None and p.next_review_date < today


def vendor_review_overdue(v: Vendor, today: date) -> bool:
    return v.status != "offboarded" and v.next_review_date is not None and v.next_review_date < today


def vendor_dpa_missing(v: Vendor) -> bool:
    return v.status != "offboarded" and v.processes_personal_data and not v.dpa_signed


def build_dashboard(
    db: Session, tenant_id: uuid.UUID, today: date | None = None, gap: GapAnalysis | None = None
) -> dict[str, Any]:
    today = today or date.today()
    gap = gap or analyze(db, tenant_id, today)
    tenant = db.get(Tenant, tenant_id)
    controls = [g.control for g in gap.controls.values()]
    evidence = db.scalars(select(Evidence).where(Evidence.tenant_id == tenant_id)).all()
    policies = db.scalars(select(Policy).where(Policy.tenant_id == tenant_id)).all()
    risks = db.scalars(select(Risk).where(Risk.tenant_id == tenant_id)).all()
    vendors = db.scalars(select(Vendor).where(Vendor.tenant_id == tenant_id)).all()
    users = {u.id: u.full_name for u in db.scalars(select(User).where(User.tenant_id == tenant_id))}

    expired = [e for e in evidence if e.status == "accepted" and evidence_is_expired(e, today)]
    soon = today + timedelta(days=30)
    expiring = [
        e for e in evidence if e.status == "accepted" and e.valid_until and today <= e.valid_until <= soon
    ]
    open_risks = [r for r in risks if r.status != "closed"]
    heatmap = [[0] * 5 for _ in range(5)]
    for r in open_risks:
        heatmap[r.likelihood - 1][r.impact - 1] += 1
    top_risks = sorted(open_risks, key=lambda r: (-r.inherent_score, r.ref))[:5]
    active_vendors = [v for v in vendors if v.status != "offboarded"]

    data: dict[str, Any] = {
        "as_of": today.isoformat(),
        "tenant": tenant.name if tenant else "",
        "disclaimer": DISCLAIMER,
        "overall_readiness_pct": gap.control_readiness_pct,
        "frameworks": [
            {
                "code": f.code,
                "name": f.name,
                "version": f.version,
                "readiness_pct": f.readiness_pct,
                "counts": f.counts,
                "requirements": sum(f.counts.values()),
            }
            for f in gap.frameworks
        ],
        "controls": {
            "total": len(controls),
            "by_status": dict(Counter(c.status for c in controls)),
            "by_gap": gap.control_counts,
            "review_overdue": sum(control_review_overdue(c, today) for c in controls),
            "unowned": sum(1 for c in controls if c.owner_id is None and c.status != "not_applicable"),
        },
        "evidence": {
            "total": len(evidence),
            "accepted_current": sum(1 for e in evidence if e.status == "accepted") - len(expired),
            "pending_review": sum(1 for e in evidence if e.status == "pending_review"),
            "rejected": sum(1 for e in evidence if e.status == "rejected"),
            "expired": len(expired),
            "expiring_30d": len(expiring),
        },
        "policies": {
            "total": len(policies),
            "by_status": dict(Counter(p.status for p in policies)),
            "review_overdue": sum(policy_review_overdue(p, today) for p in policies),
        },
        "risks": {
            "open": len(open_risks),
            "by_severity": dict(Counter(risk_severity(r.inherent_score) for r in open_risks)),
            "heatmap": heatmap,
            "top": [
                {
                    "id": str(r.id),
                    "ref": r.ref,
                    "title": r.title,
                    "score": r.inherent_score,
                    "severity": risk_severity(r.inherent_score),
                    "treatment": r.treatment,
                    "owner": users.get(r.owner_id) if r.owner_id else None,
                }
                for r in top_risks
            ],
        },
        "vendors": {
            "active": len(active_vendors),
            "by_criticality": dict(Counter(v.criticality for v in active_vendors)),
            "review_overdue": sum(vendor_review_overdue(v, today) for v in vendors),
            "personal_data_without_dpa": sum(vendor_dpa_missing(v) for v in vendors),
        },
    }
    attention = []
    if data["evidence"]["expired"]:
        attention.append(f"{data['evidence']['expired']} accepted evidence item(s) have expired")
    if data["evidence"]["pending_review"]:
        attention.append(f"{data['evidence']['pending_review']} evidence item(s) await review")
    if data["controls"]["by_gap"]["missing"]:
        attention.append(
            f"{data['controls']['by_gap']['missing']} control(s) have no implementation or evidence"
        )
    if data["policies"]["review_overdue"]:
        attention.append(f"{data['policies']['review_overdue']} policy review(s) are overdue")
    high = sum(1 for r in open_risks if r.inherent_score >= 12 and r.status == "open")
    if high:
        attention.append(f"{high} high/critical risk(s) are open without an active treatment")
    if data["vendors"]["personal_data_without_dpa"]:
        attention.append(
            f"{data['vendors']['personal_data_without_dpa']} vendor(s) process personal data with no DPA recorded"
        )
    if data["vendors"]["review_overdue"]:
        attention.append(f"{data['vendors']['review_overdue']} vendor review(s) are overdue")
    data["attention"] = attention
    return data


# --- Excel ------------------------------------------------------------------------------------
_HEADER_FILL = PatternFill("solid", fgColor="1F2A44")
_STATUS_FILL = {
    "implemented": "D1FADF",
    "partial": "FEF0C7",
    "missing": "FEE4E2",
    "not_applicable": "EAECF0",
    "critical": "FEE4E2",
    "high": "FEF0C7",
}


def _sheet(
    wb: Workbook,
    title: str,
    headers: list[str],
    rows: list[list[Any]],
    status_col: int | None = None,
    widths: list[int] | None = None,
) -> None:
    ws = wb.create_sheet(title)
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(vertical="center")
    for row in rows:
        ws.append(row)
        if status_col is not None:
            color = _STATUS_FILL.get(str(row[status_col]))
            if color:
                ws.cell(ws.max_row, status_col + 1).fill = PatternFill("solid", fgColor=color)
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = ws.dimensions
    for i, width in enumerate(widths or [18] * len(headers), start=1):
        ws.column_dimensions[get_column_letter(i)].width = width


def export_excel(db: Session, tenant_id: uuid.UUID, today: date | None = None) -> bytes:
    today = today or date.today()
    gap = analyze(db, tenant_id, today)
    dash = build_dashboard(db, tenant_id, today, gap)
    users = {u.id: u.full_name for u in db.scalars(select(User).where(User.tenant_id == tenant_id))}

    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Summary"
    ws["A1"] = f"Executive Compliance Report - {dash['tenant']}"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = f"As of {dash['as_of']}"
    ws["A3"] = DISCLAIMER
    ws["A3"].alignment = Alignment(wrap_text=True)
    ws.merge_cells("A3:F3")
    ws.row_dimensions[3].height = 45
    ws.append([])
    ws.append(["Framework", "Readiness %", "Implemented", "Partial", "Missing", "Not applicable"])
    for cell in ws[5]:
        cell.font = Font(bold=True)
    for f in dash["frameworks"]:
        c = f["counts"]
        ws.append(
            [
                f"{f['name']} ({f['version']})",
                f["readiness_pct"],
                c["implemented"],
                c["partial"],
                c["missing"],
                c["not_applicable"],
            ]
        )
    ws.append([])
    ws.append(["Key metrics"])
    ws.cell(ws.max_row, 1).font = Font(bold=True)
    for label, value in [
        ("Control readiness %", dash["overall_readiness_pct"]),
        ("Controls", dash["controls"]["total"]),
        ("Controls with review overdue", dash["controls"]["review_overdue"]),
        ("Evidence pending review", dash["evidence"]["pending_review"]),
        ("Evidence expired", dash["evidence"]["expired"]),
        ("Evidence expiring in 30 days", dash["evidence"]["expiring_30d"]),
        ("Open risks", dash["risks"]["open"]),
        ("Policy reviews overdue", dash["policies"]["review_overdue"]),
        ("Active vendors", dash["vendors"]["active"]),
        ("Vendors with personal data and no DPA recorded", dash["vendors"]["personal_data_without_dpa"]),
    ]:
        ws.append([label, value])
    ws.append([])
    ws.append(["Needs attention"])
    ws.cell(ws.max_row, 1).font = Font(bold=True)
    for item in dash["attention"]:
        ws.append([item])
    ws.column_dimensions["A"].width = 52
    for col in "BCDEF":
        ws.column_dimensions[col].width = 15

    _sheet(
        wb,
        "Requirement Gaps",
        ["Framework", "Requirement", "Title", "Category", "Status", "Mapped controls"],
        [
            [r.framework, r.ref, r.title, r.category, r.status, ", ".join(r.controls)]
            for f in gap.frameworks
            for r in f.requirements
        ],
        4,
        [12, 12, 60, 28, 16, 30],
    )
    _sheet(
        wb,
        "Control Gaps",
        ["Code", "Title", "Domain", "Declared status", "Gap status", "Current evidence", "Owner", "Reason"],
        [
            [
                g.control.code,
                g.control.title,
                g.control.domain,
                g.control.status,
                g.status,
                g.current_evidence,
                users.get(g.control.owner_id, "") if g.control.owner_id else "",
                g.reason,
            ]
            for g in gap.controls.values()
        ],
        4,
        [10, 48, 20, 16, 14, 10, 22, 60],
    )
    risks = db.scalars(select(Risk).where(Risk.tenant_id == tenant_id).order_by(Risk.ref)).all()
    _sheet(
        wb,
        "Risk Register",
        [
            "Ref",
            "Title",
            "Category",
            "L",
            "I",
            "Score",
            "Severity",
            "Treatment",
            "Status",
            "Residual",
            "Owner",
            "Due",
        ],
        [
            [
                r.ref,
                r.title,
                r.category,
                r.likelihood,
                r.impact,
                r.inherent_score,
                risk_severity(r.inherent_score),
                r.treatment,
                r.status,
                r.residual_score,
                users.get(r.owner_id, "") if r.owner_id else "",
                r.due_date.isoformat() if r.due_date else "",
            ]
            for r in risks
        ],
        6,
        [8, 48, 16, 5, 5, 8, 10, 11, 13, 9, 22, 12],
    )
    vendors = db.scalars(select(Vendor).where(Vendor.tenant_id == tenant_id).order_by(Vendor.name)).all()
    _sheet(
        wb,
        "Vendors",
        [
            "Vendor",
            "Service",
            "Criticality",
            "Risk",
            "Data class",
            "Personal data",
            "DPA recorded",
            "Assurance",
            "Next review",
            "Review overdue",
        ],
        [
            [
                v.name,
                v.service,
                v.criticality,
                v.risk_rating,
                v.data_classification,
                "yes" if v.processes_personal_data else "no",
                "yes" if v.dpa_signed else "no",
                v.assurance_reports,
                v.next_review_date.isoformat() if v.next_review_date else "",
                "yes" if vendor_review_overdue(v, today) else "no",
            ]
            for v in vendors
        ],
        2,
        [28, 36, 11, 9, 13, 12, 12, 26, 12, 14],
    )

    props = wb.properties
    props.creator = "Compliance Center"
    props.lastModifiedBy = "Compliance Center"
    props.title = f"Executive Compliance Report - {dash['tenant']}"
    props.subject = "Compliance readiness summary"
    props.description = DISCLAIMER
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# --- HTML -------------------------------------------------------------------------------------
def export_html(db: Session, tenant_id: uuid.UUID, today: date | None = None) -> str:
    today = today or date.today()
    gap = analyze(db, tenant_id, today)
    d = build_dashboard(db, tenant_id, today, gap)
    e = html.escape

    fw_rows = "".join(
        f"<tr><td>{e(f['name'])} <small>{e(f['version'])}</small></td><td class='num'>{f['readiness_pct']}%</td>"
        f"<td class='num'>{f['counts']['implemented']}</td><td class='num'>{f['counts']['partial']}</td>"
        f"<td class='num'>{f['counts']['missing']}</td><td class='num'>{f['counts']['not_applicable']}</td></tr>"
        for f in d["frameworks"]
    )
    risk_rows = "".join(
        f"<tr><td>{e(r['ref'])}</td><td>{e(r['title'])}</td><td class='num'>{r['score']}</td>"
        f"<td><span class='pill {e(r['severity'])}'>{e(r['severity'])}</span></td><td>{e(r['treatment'])}</td>"
        f"<td>{e(r['owner'] or '-')}</td></tr>"
        for r in d["risks"]["top"]
    )
    gap_rows = "".join(
        f"<tr><td>{e(g.control.code)}</td><td>{e(g.control.title)}</td>"
        f"<td><span class='pill {e(g.status)}'>{e(g.status.replace('_', ' '))}</span></td><td>{e(g.reason)}</td></tr>"
        for g in gap.controls.values()
        if g.status in ("missing", "partial")
    )
    attention = "".join(f"<li>{e(a)}</li>" for a in d["attention"]) or "<li>No open items</li>"
    ev, ctl, ven = d["evidence"], d["controls"], d["vendors"]
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Executive Compliance Report - {e(d["tenant"])}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body{{font:14px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#101828;max-width:1040px;margin:32px auto;padding:0 24px}}
h1{{margin:0 0 4px}} h2{{margin-top:32px;border-bottom:1px solid #eaecf0;padding-bottom:6px}}
.muted{{color:#475467}} .note{{background:#f2f4f7;padding:10px 14px;border-radius:8px;font-size:13px}}
.kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:20px 0}}
.kpi{{border:1px solid #eaecf0;border-radius:10px;padding:12px}} .kpi b{{display:block;font-size:24px}}
table{{width:100%;border-collapse:collapse;margin-top:8px}} th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid #eaecf0;vertical-align:top}}
th{{background:#f9fafb;font-size:12px;text-transform:uppercase;color:#475467}} .num{{text-align:right}}
.pill{{padding:2px 8px;border-radius:999px;font-size:12px;background:#eaecf0}}
.implemented{{background:#d1fadf}} .partial,.high{{background:#fef0c7}} .missing,.critical{{background:#fee4e2}}
@media print{{body{{margin:0}} .kpis{{grid-template-columns:repeat(4,1fr)}}}}
</style></head><body>
<h1>Executive Compliance Report</h1>
<div class="muted">{e(d["tenant"])} &middot; as of {e(d["as_of"])}</div>
<p class="note">{e(DISCLAIMER)}</p>
<div class="kpis">
<div class="kpi"><span class="muted">Control readiness</span><b>{d["overall_readiness_pct"]}%</b></div>
<div class="kpi"><span class="muted">Controls missing</span><b>{ctl["by_gap"]["missing"]}</b></div>
<div class="kpi"><span class="muted">Evidence expired / pending</span><b>{ev["expired"]} / {ev["pending_review"]}</b></div>
<div class="kpi"><span class="muted">Open risks</span><b>{d["risks"]["open"]}</b></div>
</div>
<h2>Needs attention</h2><ul>{attention}</ul>
<h2>Framework readiness</h2>
<table><tr><th>Framework</th><th class="num">Readiness</th><th class="num">Implemented</th><th class="num">Partial</th><th class="num">Missing</th><th class="num">N/A</th></tr>{fw_rows}</table>
<h2>Top risks</h2>
<table><tr><th>Ref</th><th>Risk</th><th class="num">Score</th><th>Severity</th><th>Treatment</th><th>Owner</th></tr>{risk_rows}</table>
<h2>Control gaps</h2>
<table><tr><th>Code</th><th>Control</th><th>Status</th><th>Reason</th></tr>{gap_rows}</table>
<h2>Third parties</h2>
<p>{ven["active"]} active vendors; {ven["review_overdue"]} review(s) overdue; {ven["personal_data_without_dpa"]} processing personal data with no DPA recorded.</p>
</body></html>
"""
