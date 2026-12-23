"""Read the original creation decision under the TSW installation lease."""
from pathlib import Path

from tiny_swarm_world.application.services.profile_completion import require_commit_candidate
from tiny_swarm_world.domain.lifecycle.profile_lifecycle import installation_manifest_sha256
from tiny_swarm_world.infrastructure.adapters.lifecycle.installation_operation_lock import JsonInstallationOperationLock
from tiny_swarm_world.infrastructure.adapters.lifecycle.manifest import JsonManifestRepository
from tiny_swarm_world.infrastructure.adapters.lifecycle.profile_change import JsonProfileChangeJournal
from tiny_swarm_world.infrastructure.adapters.lifecycle.profile_journal import JsonProfileLifecycleJournal


def inspect_creation(root: Path, revision: str):
    """Caller holds the installation lease. Never infer completion from an exit code."""
    checkpoint = JsonProfileLifecycleJournal(root).load()
    snapshot = JsonManifestRepository(root / ".tiny-swarm-world/installation/manifest.json").load()
    manifest = snapshot.manifest
    if JsonProfileChangeJournal(root).load() is not None:
        raise ValueError("Profile changes require separate review")
    if checkpoint is None:
        if manifest is not None or any(note.startswith("interrupted_write") for note in snapshot.diagnostics):
            raise ValueError("No matching creation intent")
        return "absent", None
    if checkpoint.intent.profile.controller_revision != revision or checkpoint.stage == "cleaned":
        raise ValueError("Original creation intent unavailable")
    if manifest is not None:
        require_commit_candidate(checkpoint, manifest)
        if checkpoint.installation_manifest_sha256 != installation_manifest_sha256(manifest):
            raise ValueError("Manifest commitment changed")
        if checkpoint.installation_committed:
            return "committed", checkpoint
        return "complete-marker", checkpoint
    if checkpoint.installation_committed or checkpoint.intent.initial_manifest is None:
        raise ValueError("Missing installation state")
    return "recover", checkpoint


def decision(revision: str):
    root = Path.cwd()
    with JsonInstallationOperationLock(root).exclusive("profile-recovery"):
        return inspect_creation(root, revision)
