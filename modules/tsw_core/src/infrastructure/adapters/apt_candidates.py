"""Read exact Ubuntu package candidates after an authorized refresh."""
import re
from collections.abc import Callable

from tiny_swarm_world.application.ports.native_preparation import PackageCandidateConsent, PreparationTargetSnapshot

from tiny_swarm_world.infrastructure.process import ProcessRunner


def candidates_for(runner: ProcessRunner, packages: tuple[str, ...]) -> tuple[str, ...]:
    candidates: list[str] = []
    for package in packages:
        result = runner.run_text(("apt-cache", "policy", "--", package), timeout=10.0)
        versions = [line.strip().partition(":")[2].strip()
                    for line in result.stdout.splitlines() if line.strip().startswith("Candidate:")]
        if result.returncode or len(versions) != 1 or not re.fullmatch(r"[A-Za-z0-9.+:~_-]+", versions[0]):
            raise RuntimeError("Package candidate unavailable after index refresh; retry ./modules/tsw_native_linux/boostrap/prepare_linux.sh --dry-run.")
        candidates.append(f"{package}={versions[0]}")
    return tuple(candidates)


def approved_candidates(runner: ProcessRunner, packages: tuple[str, ...], snapshot: object,
                        consent: PackageCandidateConsent, target: PreparationTargetSnapshot | None,
                        missing: Callable[[tuple[str, ...]], tuple[str, ...]]) -> tuple[str, ...]:
    candidates = candidates_for(runner, packages)
    if not consent(candidates):
        raise RuntimeError("Package consent declined after APT index refresh; no packages installed.")
    if target and target() != snapshot:
        raise RuntimeError("Host target changed after consent; review ./modules/tsw_native_linux/boostrap/prepare_linux.sh --dry-run.")
    if missing(packages) != packages or candidates_for(runner, packages) != candidates:
        raise RuntimeError("Package plan or candidates changed after consent; review again.")
    return candidates
