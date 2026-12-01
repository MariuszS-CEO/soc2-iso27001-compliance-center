"""Compliance gap analysis.

Control-level status is derived from the owner-declared implementation status and whether the
control has *current* evidence (accepted and not past its validity date):

* ``not_applicable`` - declared not applicable (a justification is expected).
* ``implemented``    - declared implemented AND at least one current evidence item.
* ``partial``        - in progress, or declared implemented without current evidence, or
                       not started but with current evidence already collected.
* ``missing``        - not started and no current evidence.

Requirement-level status rolls up the mapped controls (unmapped requirements are ``missing``).
Readiness percentages are a planning heuristic, not an audit opinion.
"""

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Control, ControlMapping, Evidence, EvidenceControl, Framework, Requirement

GAP_ORDER = ("implemented", "partial", "missing", "not_applicable")


def evidence_is_expired(evidence: Evidence, today: date) -> bool:
    return evidence.valid_until is not None and evidence.valid_until < today


def evidence_is_current(evidence: Evidence, today: date) -> bool:
    return evidence.status == "accepted" and not evidence_is_expired(evidence, today)


def control_gap_status(declared: str, current_evidence: int) -> str:
    if declared == "not_applicable":
        return "not_applicable"
    if declared == "implemented":
        return "implemented" if current_evidence > 0 else "partial"
    if declared == "in_progress" or current_evidence > 0:
        return "partial"
    return "missing"


def rollup(statuses: list[str]) -> str:
    if not statuses:
        return "missing"
    applicable = [s for s in statuses if s != "not_applicable"]
    if not applicable:
        return "not_applicable"
    if all(s == "implemented" for s in applicable):
        return "implemented"
    if any(s in ("implemented", "partial") for s in applicable):
        return "partial"
    return "missing"


def readiness(counts: Counter[str]) -> float:
    applicable = sum(counts[s] for s in ("implemented", "partial", "missing"))
    if applicable == 0:
        return 100.0
    return round(100 * (counts["implemented"] + 0.5 * counts["partial"]) / applicable, 1)


@dataclass
class ControlGap:
    control: Control
    status: str
    current_evidence: int
    total_evidence: int
    reason: str


@dataclass
class RequirementGap:
    framework: str
    requirement_id: uuid.UUID
    ref: str
    title: str
    category: str
    status: str
    controls: list[str]


@dataclass
class FrameworkSummary:
    code: str
    name: str
    version: str
    counts: dict[str, int]
    readiness_pct: float
    requirements: list[RequirementGap] = field(default_factory=list)


@dataclass
class GapAnalysis:
    as_of: date
    controls: dict[uuid.UUID, ControlGap]
    frameworks: list[FrameworkSummary]

    @property
    def control_counts(self) -> dict[str, int]:
        c = Counter(g.status for g in self.controls.values())
        return {k: c[k] for k in GAP_ORDER}

    @property
    def control_readiness_pct(self) -> float:
        return readiness(Counter(g.status for g in self.controls.values()))


def _reason(declared: str, gap: str, current: int, total: int) -> str:
    if gap == "not_applicable":
        return "Declared not applicable"
    if gap == "implemented":
        return f"Implemented with {current} current evidence item(s)"
    if declared == "implemented":
        return "Declared implemented but no accepted, unexpired evidence" + (
            f" ({total} item(s) pending, rejected or expired)" if total else ""
        )
    if declared == "in_progress":
        return "Implementation in progress"
    if gap == "partial":
        return "Evidence collected but control not yet declared implemented"
    return "Not started and no evidence"


def analyze(
    db: Session, tenant_id: uuid.UUID, today: date | None = None, framework_codes: list[str] | None = None
) -> GapAnalysis:
    today = today or date.today()
    controls = db.scalars(select(Control).where(Control.tenant_id == tenant_id).order_by(Control.code)).all()

    current: Counter[uuid.UUID] = Counter()
    total: Counter[uuid.UUID] = Counter()
    rows = db.execute(
        select(EvidenceControl.control_id, Evidence)
        .join(Evidence, Evidence.id == EvidenceControl.evidence_id)
        .where(EvidenceControl.tenant_id == tenant_id)
    ).all()
    for control_id, ev in rows:
        total[control_id] += 1
        if evidence_is_current(ev, today):
            current[control_id] += 1

    gaps: dict[uuid.UUID, ControlGap] = {}
    for c in controls:
        status = control_gap_status(c.status, current[c.id])
        gaps[c.id] = ControlGap(
            c, status, current[c.id], total[c.id], _reason(c.status, status, current[c.id], total[c.id])
        )

    by_requirement: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for req_id, ctrl_id in db.execute(
        select(ControlMapping.requirement_id, ControlMapping.control_id).where(
            ControlMapping.tenant_id == tenant_id
        )
    ).all():
        by_requirement[req_id].append(ctrl_id)

    fw_query = select(Framework).order_by(Framework.code)
    if framework_codes:
        fw_query = fw_query.where(Framework.code.in_(framework_codes))
    summaries: list[FrameworkSummary] = []
    for fw in db.scalars(fw_query).all():
        reqs = db.scalars(
            select(Requirement).where(Requirement.framework_id == fw.id).order_by(Requirement.sort_order)
        ).all()
        req_gaps = []
        for r in reqs:
            mapped = [gaps[cid] for cid in by_requirement.get(r.id, []) if cid in gaps]
            req_gaps.append(
                RequirementGap(
                    fw.code,
                    r.id,
                    r.ref,
                    r.title,
                    r.category,
                    rollup([g.status for g in mapped]),
                    sorted(g.control.code for g in mapped),
                )
            )
        counts = Counter(g.status for g in req_gaps)
        summaries.append(
            FrameworkSummary(
                fw.code,
                fw.name,
                fw.version,
                {k: counts[k] for k in GAP_ORDER},
                readiness(counts),
                req_gaps,
            )
        )
    return GapAnalysis(today, gaps, summaries)
