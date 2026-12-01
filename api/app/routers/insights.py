"""Audit-readiness dashboard, gap analysis and executive report exports."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response

from app.deps import DbSession, Principal, require
from app.security import Permission
from app.services import audit
from app.services.gap import analyze
from app.services.reporting import DISCLAIMER, build_dashboard, export_excel, export_html

router = APIRouter(tags=["insights"])
Reader = Annotated[Principal, Depends(require(Permission.READ))]
Exporter = Annotated[Principal, Depends(require(Permission.EXPORT_REPORTS))]


@router.get("/dashboard")
def dashboard(principal: Reader, db: DbSession) -> dict[str, Any]:
    return build_dashboard(db, principal.tenant_id)


@router.get("/gaps")
def gap_analysis(
    principal: Reader,
    db: DbSession,
    framework: Annotated[list[str] | None, Query(description="Framework codes, e.g. SOC2")] = None,
    only_gaps: bool = False,
) -> dict[str, Any]:
    result = analyze(
        db, principal.tenant_id, date.today(), [f.upper() for f in framework] if framework else None
    )
    wanted = ("partial", "missing") if only_gaps else ("implemented", "partial", "missing", "not_applicable")
    return {
        "as_of": result.as_of.isoformat(),
        "disclaimer": DISCLAIMER,
        "controls": {
            "counts": result.control_counts,
            "readiness_pct": result.control_readiness_pct,
            "items": [
                {
                    "id": str(g.control.id),
                    "code": g.control.code,
                    "title": g.control.title,
                    "declared_status": g.control.status,
                    "gap_status": g.status,
                    "current_evidence": g.current_evidence,
                    "reason": g.reason,
                }
                for g in result.controls.values()
                if g.status in wanted
            ],
        },
        "frameworks": [
            {
                "code": f.code,
                "name": f.name,
                "version": f.version,
                "readiness_pct": f.readiness_pct,
                "counts": f.counts,
                "requirements": [
                    {
                        "id": str(r.requirement_id),
                        "ref": r.ref,
                        "title": r.title,
                        "category": r.category,
                        "status": r.status,
                        "controls": r.controls,
                    }
                    for r in f.requirements
                    if r.status in wanted
                ],
            }
            for f in result.frameworks
        ],
    }


def _log_export(db: DbSession, principal: Principal, fmt: str) -> None:
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="report.exported",
        entity_type="report",
        detail={"format": fmt},
        ip_address=principal.ip_address,
    )
    db.commit()


@router.get("/reports/executive.xlsx", response_class=Response)
def executive_xlsx(principal: Exporter, db: DbSession) -> Response:
    content = export_excel(db, principal.tenant_id)
    _log_export(db, principal, "xlsx")
    return Response(
        content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="executive-report-{date.today()}.xlsx"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/reports/executive.html", response_class=Response)
def executive_html(principal: Exporter, db: DbSession) -> Response:
    content = export_html(db, principal.tenant_id)
    _log_export(db, principal, "html")
    return Response(
        content,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="executive-report-{date.today()}.html"',
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
            "Cache-Control": "no-store",
        },
    )
