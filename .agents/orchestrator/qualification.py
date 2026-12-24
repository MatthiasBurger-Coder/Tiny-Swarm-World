"""Cross-platform rehearsal. Only reviewed machine observations satisfy these rows."""

from collections.abc import Mapping

from native_linux import GATE
from targets import Target
from trace_matrix import Check, Criterion, Plan
from verdicts import Observation, Run, Verdict, aggregate


def rehearsal(candidate: str) -> Plan:
    scope = Criterion("AC-16-1", "1", "Recovery on fresh candidate", frozenset(Target))
    commands = {
        Target.LINUX: f"python3 {GATE} quality",
        Target.WINDOWS: "Preflight + Pester 5",
        Target.GUEST: "Test-TswGuestCheckout",
    }
    checks = tuple(
        Check(target.value, scope.key, scope.revision, scope.scenario, target,
              commands[target], "passed", f"{target.value}.json", "orchestrator", "LIVE")
        for target in Target
    )
    return Plan(candidate, (scope,), checks)


def assess(head: str, run: Run, observations: tuple[Observation, ...],
           reviewed: Mapping[str, str]) -> Verdict:
    """Rebuild the required scope independently of the submitted reports."""
    verdict, = aggregate(rehearsal(head), run, observations, reviewed)
    return verdict
