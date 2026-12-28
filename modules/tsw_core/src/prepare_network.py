"""Thin exact-plan consent boundary; services and login remain separate."""
from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager, suppress
from itertools import cycle
from time import monotonic

from tiny_swarm_world.application.ports.network_preparation import NetworkPreparationFailure
from tiny_swarm_world.infrastructure.composition_native_preparation import (
    build_network_preparation_service,
    report_pending,
    request_network_consent,
)


@asynccontextmanager
async def _terminal_progress(label: str, *, enabled: bool = True) -> AsyncIterator[None]:
    stream = sys.stderr
    if not enabled or not stream.isatty():
        yield
        return

    started = monotonic()
    width = 0

    async def animate() -> None:
        nonlocal width
        for frame in cycle("|/-\\"):
            seconds = int(monotonic() - started)
            line = f"{frame} {label} ({seconds}s elapsed)"
            width = max(width, len(line))
            stream.write("\r" + line.ljust(width))
            stream.flush()
            await asyncio.sleep(0.25)

    progress = asyncio.create_task(animate())
    try:
        yield
    finally:
        progress.cancel()
        with suppress(asyncio.CancelledError):
            await progress
        if width:
            stream.write("\r" + " " * width + "\r")
            stream.flush()


async def prepare(*, read_only: bool, service_profile: str) -> int:
    service = build_network_preparation_service(service_profile=service_profile)
    async with _terminal_progress("Inspecting network prerequisites"):
        plan = await service.plan()
    for blocker in plan.blockers:
        print(f"BLOCKED: {blocker}")
    if plan.blockers:
        return 2
    for action in plan.actions:
        print(f"Network plan: {action.id}; {action.description}; timeout={action.timeout_seconds:g}s; retries=0.")
    if plan.is_wsl and not plan.bridge_ready:
        if read_only:
            return report_pending("The Windows session must start the stdio bridge before network preparation.")
        print("BLOCKED: Start the Windows session's stdio bridge first.")
        return 2
    if plan.verified:
        print("READY: Linux network prerequisites and applicable Windows stdio bridge observed. Endpoints and login UNVERIFIED; services_verified=false.")
        return 0
    if read_only:
        if plan.actions:
            return report_pending("Network actions are pending. No changes were made.")
        return 2
    approved = await request_network_consent()
    async with _terminal_progress("Applying and verifying network prerequisites", enabled=approved):
        result = await service.apply(plan, approved=approved)
    print(f"{result.status}: {result.message} Endpoints and login UNVERIFIED; services_verified=false.")
    if result.evidence_path:
        print(f"Network evidence: {result.evidence_path}")
    return result.exit_code


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare scoped host network prerequisites without deployment.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preflight", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    parser.add_argument("--service-profile", choices=("default", "service-access"), default="service-access")
    args = parser.parse_args(argv)
    try:
        return asyncio.run(prepare(read_only=args.preflight or args.dry_run, service_profile=args.service_profile))
    except KeyboardInterrupt:
        print("PARTIAL: Network preparation interrupted; inspect ./modules/tsw_native_linux/boostrap/prepare_linux.sh --dry-run.")
        return 130
    except NetworkPreparationFailure as error:
        print(f"BLOCKED: {error.code}")
        return error.exit_code or 2
    except (OSError, RuntimeError, ValueError, TimeoutError):
        print("BLOCKED: Network inventory/evidence unavailable; inspect ./modules/tsw_native_linux/boostrap/prepare_linux.sh --dry-run.")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
