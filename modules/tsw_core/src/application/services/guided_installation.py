"""Admission checks for the consent-bound guided installation plan."""

from collections.abc import Mapping
from hmac import compare_digest
from pathlib import Path

from tiny_swarm_world.application.ports.installation import (
    CommittedGuidedInstallation,
    GUIDED_COMMITTED_PREFIX,
    GuidedObservation,
    GuidedPlanRefused,
    HostRuntime,
    InstallationEvidence,
    InstallationPresentation,
    InstallerOptions,
    PhaseRunner,
)


def admit_guided_installation(
    options: InstallerOptions, observation: GuidedObservation | None,
    presentation: InstallationPresentation,
    process: PhaseRunner,
    evidence: InstallationEvidence,
    *,
    env: Mapping[str, str],
    cwd: Path,
    runtime: HostRuntime,
) -> bool:
    if options.guided_plan_nonce is None:
        return False
    if observation is None:
        raise GuidedPlanRefused("Installation observation is unavailable.")
    fingerprint, scoped_recovery = observation
    if isinstance(scoped_recovery, CommittedGuidedInstallation):
        if options.guided_resume:
            if (not options.dry_run or options.expected_guided_plan is not None
                    or options.service_profile != scoped_recovery.service_profile):
                raise GuidedPlanRefused("Committed installation can only complete the matching read-only recovery plan.")
            presentation.message(GUIDED_COMMITTED_PREFIX + fingerprint)
            return True
        scoped_recovery = False
    if scoped_recovery and not options.guided_resume:
        raise GuidedPlanRefused("A scoped lifecycle operation is pending. Use its original recovery entry point.")
    if options.guided_resume and not scoped_recovery:
        raise GuidedPlanRefused(
            "No unsettled scoped installation intent was found. Review protected logs and managed runtime "
            "ownership before an operator-led reconciliation."
        )
    expected = options.expected_guided_plan
    if expected is not None and not compare_digest(expected, fingerprint):
        raise GuidedPlanRefused("Installation observations changed after consent. Review a fresh preview.")
    evidence.validate_guided_directory(env, cwd, runtime)
    if not options.headless and not process.recorder_available():
        raise GuidedPlanRefused("Install the required terminal recorder 'script' and review a fresh preview.")
    if options.dry_run:
        presentation.message("Guided plan fingerprint: " + fingerprint)
    return False
