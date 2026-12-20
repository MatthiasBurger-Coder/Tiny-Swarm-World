"""Read only the reviewed capability asset; no environment/version guessing."""
from pathlib import Path
import json

from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.domain.host_environment import HostEnvironmentKind
from tiny_swarm_world.domain.lifecycle.profile_lifecycle import ProfileCapabilityMatrix
from tiny_swarm_world.infrastructure.adapters.host import HostEnvironmentDetector


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate capability field.')
        result[key] = value
    return result


class IncusProfileCapabilityRepository:
    def __init__(self, root: Path):
        self.path = root / 'modules/tsw_core/infra/config/incus-profile-capabilities.json'

    def load(self) -> ProfileCapabilityMatrix:
        try:
            if self.path.is_symlink() or not self.path.is_file() or self.path.stat().st_size > 65536:
                raise ValueError('Invalid capability asset.')
            raw = self.path.read_bytes()
            json.loads(raw, object_pairs_hook=_unique)
            matrix = ProfileCapabilityMatrix.model_validate_json(raw)
            if (any(entry.host is not None for entry in matrix.admitted_versions)
                    and HostEnvironmentDetector().detect().environment is not HostEnvironmentKind.NATIVE_LINUX):
                return matrix.model_copy(update={
                    'admitted_versions': tuple(entry for entry in matrix.admitted_versions if entry.host is None),
                })
            return matrix
        except (OSError, ValueError):
            raise LifecycleStateError('Scoped profile capability admission is unavailable; no mutation is allowed.') from None
