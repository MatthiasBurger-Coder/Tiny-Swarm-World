# QUALITY.md

## Purpose

This file defines the local quality contract for Tiny Swarm World. It is the
authoritative source for verification commands used by workflow, agent, commit,
and push procedures.

The canonical state and applicability policy is
[`documentation/handbook/05-development/process/verification-state-policy.md`](documentation/handbook/05-development/process/verification-state-policy.md).
It defines how local, live, browser, installation, and external quality-gate
results are classified. A quality command passing locally does not imply live
or external success.

Root `AGENTS.md` remains authoritative for architecture, safety, operating
model, and live-infrastructure restrictions.

## Runtime

- Run commands from the repository root.
- Use native Linux.
- Prefer `python3`.
- `modules/tsw_core/tools/linux/quality_gate.py` configures `PYTHONPATH=.` for its own checks.
- Install the project with `python3 -m pip install --no-deps -e .` before development checks.
  Packaging maps `tiny_swarm_world` to `modules/tsw_core/src` and `tsw_core` to
  `modules/tsw_core`; no source-directory aliases are required.
- Type checking builds an offline wheel with the installed build tools, verifies
  that every production Python file is included byte-for-byte, and checks its
  declared package namespaces plus both test trees in a fresh mypy cache.
  Install `requirements-dev.txt` before running the gate.
- Test discovery uses `modules` with the repository as its top-level directory,
  covering both module test trees.

## Build Tool Authority

Tiny Swarm World is a Python automation project. The repository no longer
contains a Java/Maven application, and `src/main/java` plus `pom.xml` must not
be reintroduced as default build surfaces.

Do not use Gradle, Maven, JUnit, ArchUnit, or Java dependency-verification
commands as the default workflow gate unless a task explicitly changes the
project scope.

## Full Local Quality Gate

Run this when creating a pull request or when the user explicitly requests
verification, for changes affecting Python source, tests, architecture rules,
quality policy, command construction, YAML handling, path handling, repositories,
or adapters. Do not start tests or quality gates automatically during ongoing
development; providing test-host credentials alone does not authorize a run.

```bash
python3 modules/tsw_core/tools/linux/quality_gate.py quality
```

This executes, in order:

- `verification-policy`
- `complexity`
- `lint`
- `arch-lint`
- `arch-tests`
- `typecheck`
- `test`

## Targeted Gates

When verification is authorized, use the nearest meaningful gate first:

```bash
python3 modules/tsw_core/tools/linux/quality_gate.py lint
python3 modules/tsw_core/tools/linux/quality_gate.py complexity
python3 modules/tsw_core/tools/linux/quality_gate.py arch-lint
python3 modules/tsw_core/tools/linux/quality_gate.py arch-tests
python3 modules/tsw_core/tools/linux/quality_gate.py typecheck
python3 modules/tsw_core/tools/linux/quality_gate.py test
```

For a focused unit test, run it with `PYTHONPATH=.`, for example:

```bash
PYTHONPATH=. python3 -m unittest modules.tsw_core.tests.infrastructure.test_composition
```

## Documentation And Governance Checks

For documentation-only or agent/workflow metadata changes, run:

```bash
git diff --check
```

For commit or push readiness, also run the full local quality gate when
practical. If the full gate is skipped for a documentation-only or
governance-only change, record the reason and do not claim it passed.

## Architecture Checks

The repository architecture checks are Python-based:

- `python3 modules/tsw_core/tools/linux/quality_gate.py arch-lint`
- `python3 modules/tsw_core/tools/linux/quality_gate.py arch-tests`

`arch-lint` requires `.importlinter` and the `lint-imports` executable.
`arch-tests` requires `modules.tsw_core.tests.architecture.test_hexagonal_imports` and
`modules.tsw_core.tests.architecture.test_architecture_regressions`.

## External Systems

The default quality gate must not create VMs, change networking, deploy Docker
stacks, or bootstrap local services. Mock command execution, network calls, VM
operations, and Docker operations unless the user explicitly requests a live
integration run.

Live and external checks are opt-in and use the states in the canonical
verification-state policy. Missing consent, unavailable prerequisites, skipped
browser checks, missing evidence, and inaccessible SonarQube results are
non-success states; they must not be reported as verified or green.

## D8 transitions

Apply the [stage decisions](documentation/handbook/05-development/process/verification-state-policy.md#stage-decisions)
before commit, checkpoint, candidate qualification and merge. Require
evidence for every gate due at that transition. A checkpoint does not
require later PR results. Keep Q11 advisory unless explicitly promoted
to a mandatory reporting requirement.

## Failure Policy

- Failed or missing required checks block their assigned transition and
  subsequent transitions. Document permitted exclusions before evaluation.
- Do not lower thresholds, remove architecture rules, or weaken tests to make a
  gate pass.
- Report exact commands, results, and remaining blockers.
