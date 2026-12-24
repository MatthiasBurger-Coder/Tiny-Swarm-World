"""Route one failed mandatory observation without retaining delivery approval."""

import re
from dataclasses import dataclass, replace
from enum import StrEnum

from review import Review
from trace_matrix import Plan


class Fault(StrEnum):
    PRODUCT = "product"
    INSTALLATION = "installation"
    INFRASTRUCTURE = "infrastructure"
    CONSENT = "consent"
    STALE = "stale"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Finding:
    fault: Fault
    symptom: str
    evidence: str
    cause: str
    confidence: str
    defect: str = ""
    regression: str = ""


@dataclass(frozen=True)
class Route:
    error_type: str
    owner: str
    action: str


_ROUTES = {
    Fault.PRODUCT: Route("TEST_FAILURE", "Senior Tester and product owner", "Diagnose under #576"),
    Fault.INSTALLATION: Route("TEST_FAILURE", "Installation owner", "Review recovery under #574"),
    Fault.INFRASTRUCTURE: Route("BUILD_FAILURE", "Senior DevOps", "Restore verified prerequisites"),
    Fault.CONSENT: Route("LIVE_CONSENT_MISSING", "Operator", "Obtain explicit scoped consent"),
    Fault.STALE: Route("TEST_FAILURE", "Senior Tester", "Collect fresh evidence"),
    Fault.UNKNOWN: Route("UNKNOWN_FAILURE", "Root Architect", "Escalate unresolved cause"),
}


@dataclass(frozen=True)
class Recovery:
    candidate: str
    row_id: str
    finding: Finding
    route: Route
    command: str
    required: tuple[tuple[str, ...], ...]
    attempts: tuple[str, ...] = ()

    def retry(self, run_id: str, *, authorized: bool, reconciled: bool) -> "Recovery":
        if (self.finding.fault in (Fault.CONSENT, Fault.UNKNOWN, Fault.PRODUCT, Fault.INSTALLATION)
                or self.finding.confidence != "confirmed"
                or authorized is not True or reconciled is not True):
            raise ValueError("owner decision required")
        if len(self.attempts) >= 3:
            raise ValueError("retry limit reached: escalate to Root Architect")
        if not re.fullmatch("[a-f0-9]{32}", run_id) or run_id in self.attempts:
            raise ValueError("new run ID required")
        return replace(self, attempts=self.attempts + (run_id,))


def _obligations(plan: Plan) -> tuple[tuple[str, ...], ...]:
    return tuple(sorted((row.row_id, row.criterion, row.scenario, row.target, row.source)
                        for row in plan.checks))


def triage(plan: Plan, row_id: str, finding: Finding) -> Recovery:
    if plan.uncovered():
        raise ValueError("incomplete plan")
    check = next((item for item in plan.checks if item.row_id == row_id), None)
    if not check or not all(text.strip() for text in (finding.symptom, finding.evidence, finding.cause)):
        raise ValueError("missing failed row or diagnosis evidence")
    if finding.confidence not in {"confirmed", "hypothesis", "inconclusive"}:
        raise ValueError("unknown confidence")
    if finding.fault is Fault.PRODUCT and not (finding.defect.strip() and finding.regression.strip()):
        raise ValueError("linked defect and regression required")
    if not isinstance(finding.fault, Fault):
        raise ValueError("unclassified fault")
    route = _ROUTES[finding.fault]
    if finding.confidence == "inconclusive":
        route = _ROUTES[Fault.UNKNOWN]
    return Recovery(plan.candidate, row_id, finding, route, check.command,
                    _obligations(plan))


@dataclass(frozen=True)
class Replan:
    previous: str
    plan: Plan
    pending: tuple[str, ...]


def replan(failure: Recovery, updated: Plan, review: Review) -> Replan:
    """Require the new impact assessment. No earlier observation is carried over."""
    if (not re.fullmatch("[a-f0-9]{40}", updated.candidate)
            or updated.candidate == failure.candidate or updated.uncovered()):
        raise ValueError("complete replacement candidate required")
    if not set(failure.required) <= set(_obligations(updated)):
        raise ValueError("mandatory criterion removed")
    if (review.scope.candidate != updated.candidate or review.open_questions
            or review.decision != "RETURN_TO_GATE"
            or not {row.target for row in updated.checks} <= review.scope.contexts):
        raise ValueError("review replacement scope first")
    return Replan(failure.candidate, updated, tuple(row.row_id for row in updated.checks))
