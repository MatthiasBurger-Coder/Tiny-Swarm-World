"""One scoped review record for the local gate and upstream review selection."""

from dataclasses import dataclass
from enum import StrEnum

from targets import Target


class Role(StrEnum):
    REQUIREMENTS = "requirements"
    TESTER = "tester"
    DEVELOPER = "developer"
    ARCHITECT = "architect"
    USER = "key-user"
    UI = "console-ui"


class Vote(StrEnum):
    AGREE = "AGREE"
    OBJECT = "OBJECT"
    CANNOT_ASSESS = "CANNOT_ASSESS"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class Question:
    candidate: str
    question: str
    contexts: frozenset[Target]
    evidence_revision: str
    high_risk: bool = False
    material: bool = False
    console: bool = False

    @property
    def five(self) -> bool:
        return len(self.contexts) > 1 or self.high_risk or self.material


@dataclass(frozen=True)
class Finding:
    role: Role
    contributor: str
    source: str
    reason: str
    vote: Vote


@dataclass(frozen=True)
class Review:
    scope: Question
    findings: tuple[Finding, ...]
    next_owner: str
    open_questions: tuple[str, ...]
    decision: str

    @property
    def rule(self) -> str:
        return "R4" if self.scope.five else "R5"


def submit(scope: Question, findings: tuple[Finding, ...], next_owner: str,
           *, vetoes: tuple[str, ...] = (), prior: Review | None = None) -> Review:
    """Collect recommendations. Only the originating gate can grant approval."""
    if not scope.contexts or not all(isinstance(item, Target) for item in scope.contexts):
        raise ValueError("review requires known contexts")
    if not all(value.strip() for value in (
        scope.candidate, scope.question, scope.evidence_revision, next_owner
    )):
        raise ValueError("incomplete review scope")
    if prior is not None:
        if (scope.five or scope != prior.scope or prior.open_questions or findings
                or prior.next_owner != next_owner or vetoes):
            raise ValueError("fresh review required")
        findings = prior.findings

    required = [Role.REQUIREMENTS, Role.TESTER, Role.DEVELOPER, Role.ARCHITECT]
    if scope.five:
        required.append(Role.USER)
    if scope.console:
        required.append(Role.UI)

    missing = list(vetoes)
    by_role = {}
    for item in findings:
        if not isinstance(item.role, Role) or item.role in by_role:
            raise ValueError("invalid or duplicate perspective")
        by_role[item.role] = item
        if not all(text.strip() for text in (item.contributor, item.source, item.reason)):
            missing.append(f"{item.role}: incomplete contribution")
        if item.vote is not Vote.AGREE:
            missing.append(f"{item.role}: {item.vote} {item.reason}")
    for role in required:
        if role not in by_role:
            missing.append(f"{role}: UNAVAILABLE")
    if missing:
        missing.insert(0, scope.question)
    return Review(scope, findings, next_owner, tuple(missing),
                  "BLOCKED" if missing else "RETURN_TO_GATE")
