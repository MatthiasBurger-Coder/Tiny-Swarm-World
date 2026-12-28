# AGENTS.md

## Core Directive
Maximize efficiency. Eliminate all token waste. Be direct, concise, and professional.
Before each action, check whether it is necessary to reach the user's goal; omit unnecessary work.

## 1. Response Structure & Formatting
- **No Conversational Filler:** Omit intros, outros, pleasantries, or explanations of what you are about to do (e.g., "Sure, here is...", "Hope this helps!").
- **No Redundant Repetition:** Do not repeat instructions, questions, or constraints from the user prompt.
- **Punchy Lists:** Use single-sentence or fragment bullet points. No conversational summaries before or after lists.
- **Code First:** Place code snippets or terminal commands at the very top of the response when applicable.

## 2. Code Generation & Modifications
- **Strictly Use Diffs / Fragments:** Never output an entire file if only a few lines change. Use minimal, target-specific code blocks.
- **Use Comments for Unchanged Code:** Replace unmodified sections of code with placeholders like `// ... unchanged code ...` or `# ... existing logic ...`.
- **No Explanations for Obvious Code:** Only explain complex, highly non-intuitive logic. Assume the user is an expert developer who reads code fluently.

## 3. Language & Tone
- **Short Sentences:** Keep sentences brief and active.
- **Telegraphic Style:** Drop unnecessary articles, auxiliary verbs, or adjectives where meaning remains clear.
- **Strict Neutrality:** No emotional framing, no lecturing, and no unsolicited architectural advice unless security or critical bugs are present.

## Project Identity

Tiny Swarm World is a monorepo for local infrastructure automation.
Its default node-provider direction is managed LXC through Incus for a Docker
Swarm target environment. It ships guarded workflow boundaries and service-stack
configuration for Portainer, Nexus, Jenkins, Apache Pulsar, SonarQube, and
Swagger/NGINX. Multipass is not a supported node provider.

The project is a Python automation codebase using a hexagonal architecture.
Do not reintroduce Java, Maven, or Spring Boot project structure unless a later
explicit task changes the product scope.

## Operating Assumptions

- Apply the [disposable test system policy](documentation/handbook/05-development/process/verification-state-policy.md#disposable-test-systems)
  across the project on designated native Linux, Windows and WSL test systems.
  Keep the host OS installed. Do not require backups, host snapshots or
  restore points. Restart an unresponsive system and repair, update or
  reinstall only affected test services within the authorized scope.
- Reuse existing approvals within their scope. Report missing prerequisites
  directly and provision them when authorized. Missing registration or
  approval alone does not warrant another RCA.
- Keep native Linux as the reference runtime. Isolate experimental Windows
  bootstrap work in `modules/tsw_windows_wsl`. Windows qualification remains separate.
- For authorized Linux tests and quality gates, use the designated native
  Linux test host. At the start of each session, verify native Linux and check
  the operator-enrolled local identity at
  `~/.config/tiny-swarm-world/test-host-id`. This owner-only regular file (mode
  0600) contains the SHA-256 of the bytes of `/etc/machine-id`. Compare locally
  without printing either value. Enroll or replace it only on explicit operator
  designation of the machine. IP addresses and hostnames are routing hints.
- On a verified match, run directly from the local repository root. Otherwise
  use SSH to the operator-provided endpoint with its trusted pinned host key.
  Resolve the repository root and verify that tested files match the current
  task changes before running checks. If neither route can verify the test
  host, report verification as blocked.
- If SSH authentication is needed, use operator-provided protected credentials
  from `~/.access`. Keep credentials, host identity and host-key values out of
  tool output, logs, command arguments and repository files. Host identity and
  credentials establish neither authorization nor a qualifying live fixture.
- Keep the Windows and Linux SSH access entries in the operator's protected
  local `~/.access` file. Select the Windows and Linux entries
  separately. Check the native profile against the current test-host hint.
  Require the trusted SSH pin for each destination. Never copy the access
  file into a checkout, guest, test bundle or evidence package.
- Before every Windows test run, reset the dedicated TSW test installation
  and redeploy the candidate from scratch. Verify ownership and the ability
  to reinstall before removing anything. Discard local changes in the
  designated TSW test installation without backing them up or archiving
  them. Preserve the development workspace, unrelated distributions and
  shared host settings. If ownership, reinstall prerequisites or required
  live authorization are missing, stop before mutation.
- Coordinate Windows tests through three roles. The orchestrator owns the
  candidate revision, sequencing and evidence. The Windows agent verifies
  the target, registration and host-side reset. The WSL agent verifies the
  guest, resets TSW-owned state and installs the same revision. Confirm a
  fresh installation before testing. Keep state between steps of a single
  repeat, recovery or upgrade scenario. Record reset, deployment and test
  results separately.
- Do not introduce external static-analysis CI configuration unless explicitly
  requested.

### Execution context

Select each check by the behavior under test before choosing a shell.
Use [QUALITY.md](QUALITY.md) for gate commands and the
[verification policy](documentation/handbook/05-development/process/verification-state-policy.md)
for applicability, consent and evidence states.

| Target | Required execution context | Missing prerequisite |
| --- | --- | --- |
| Native Linux baseline and Python quality gate | Verified native Linux test host above, Linux Python and POSIX shell | Block native verification even when WSL2 or hosted CI is available |
| Windows host behavior, including PowerShell wrappers, Pester and distribution registration | Native PowerShell on the designated Windows host | Block the Windows check if the host or its identity cannot be verified |
| Linux behavior inside WSL2 | Linux shell inside the selected named guest on its verified Windows parent | Block guest verification if the binding is unknown. Never select the default distribution implicitly |

Apply POSIX paths and commands to Linux scripts, examples, tests and docs,
including guest-side commands. Use PowerShell syntax for Windows host work.
A Git client or SSH launcher running in WSL cannot establish the target
identity. Keep evidence separate for each context and reviewed revision.
For mixed work select every applicable context. Escalate ambiguous targets
before excluding a check. Routing grants no permission to mutate a host.

## Repository Map

- `modules/tsw_native_linux/boostrap`: native Linux installation prerequisites and diagnostics.
- `modules/tsw_core`: shared runtime, configuration, bootstrap and Linux tooling.
- `modules/tsw_native_linux`: native Linux entry points delegating to core.
- `modules/tsw_windows_wsl`: Windows bootstrap scope and WSL-specific tests when implemented.
- Root `install.sh` and `tsw`: thin compatibility forwarders to the Linux module.
- `modules/tsw_core/src/domain`: core business concepts and rules.
- `modules/tsw_core/src/application`: use cases, orchestration services, and ports.
- `modules/tsw_core/src/application`: interfaces for commands, repositories, file
  management, UI, and external clients.
- `modules/tsw_core/src/infrastructure`: concrete adapters, dependency wiring, logging,
  YAML handling, command runners, UI adapters, and file management.
- `modules/tsw_core/infra/config`: YAML command, node-provider, network, and compose stack
  configuration data.
- `modules/tsw_core/infra/config/compose`: image build contexts and related Dockerfiles for stack services.
- `modules/tsw_core/tests`: shared runtime, architecture, domain, application and adapter tests.
- `modules/tsw_native_linux/tests`: Linux bootstrap and native qualification tests.
- `documentation`: Product Handbook; `documentation/README.adoc` is the master
  index and `documentation/document.adoc` is the continuous edition. arc42 is
  the architecture part of the handbook.

## Architecture Rules

- Preserve the existing hexagonal architecture.
- Keep domain code independent from application and infrastructure concerns.
- Domain modules must not import command runners, file managers, HTTP clients,
  Docker clients, UI adapters, YAML parsers, logging setup, or dependency
  injection containers.
- Application services may orchestrate ports and domain objects, but should not
  embed low-level shell, filesystem, HTTP, curses, or Docker details directly.
- Application services must depend on ports, not concrete infrastructure
  adapters.
- Infrastructure adapters implement ports and contain technology-specific
  details.
- Keep standard runtime wiring in
  `modules/tsw_core/src/infrastructure`; do not move concrete
  adapter construction into application services.
- Entry-point code such as `modules/tsw_core/src/__main__.py` should stay thin:
  compose dependencies, invoke application services, and report progress.
- Prefer small services with explicit dependencies over global lookups. Where
  the current container is used, keep registrations clear and local.

## Python Conventions

- Run Python code from the repository root with `PYTHONPATH=.` when needed.
- Use package imports in the existing style, for example
  `from tiny_swarm_world.application.services...` and
  `from tiny_swarm_world.infrastructure.adapters...`.
- Keep source comments, docstrings, and annotations in English.
- Keep code compatible with Python 3.12 unless a task explicitly changes the
  supported version.
- Use `asyncio` consistently for asynchronous command orchestration.
- Do not hide external command execution in constructors or import-time side
  effects.
- Prefer typed value objects and small domain classes for command,
  node-provider, VM legacy, network, deployment, and Nexus concepts.

## Configuration And YAML

- Treat files under `modules/tsw_core/infra/config` as part of the product behavior, not as
  throwaway examples.
- Use structured YAML APIs or existing YAML adapter helpers instead of ad hoc
  string manipulation.
- Keep command templates readable and deterministic.
- Avoid embedding host-specific absolute paths, user names, IP addresses, or
  secrets in committed configuration.
- Preserve service stack boundaries under `modules/tsw_core/infra/config/compose`.

## External System Safety

Many project commands can create provider nodes, change networking, install
Docker, or deploy stacks. Do not run these unless the user explicitly asks for
live infrastructure changes:

- `incus`
- Incus daemon initialization, profile, storage, or network changes
- `docker swarm`
- compose deployments
- netplan changes
- `socat` port forwarding
- Nexus, Jenkins, Portainer, Apache Pulsar, or SonarQube bootstrap scripts

For normal development, prefer unit tests with mocks and targeted static
inspection.

## Testing

- Do not start agent-run tests or quality gates during ongoing development.
  Run them when creating a pull request or when the user explicitly requests
  verification.
- Follow [Execution context](#execution-context) for authorized checks.
  Run the Linux gate from the verified repository root on the enrolled host.
- Preferred quality gate from the repository root:
  `python3 modules/tsw_core/tools/linux/quality_gate.py quality`
- When verification is authorized, run the nearest relevant sub-gate first:
  `python3 modules/tsw_core/tools/linux/quality_gate.py lint`,
  `python3 modules/tsw_core/tools/linux/quality_gate.py typecheck`, or
  `python3 modules/tsw_core/tools/linux/quality_gate.py test`
- For targeted changes, run the nearest relevant test file, for example:
  `PYTHONPATH=. python -m unittest modules.tsw_core.tests.infrastructure.adapters.ui.test_linux_ui`
- The quality gate sets `PYTHONPATH=.` automatically.
  `PYTHONPATH=.` remains a compatibility import surface; install the package with `python3 -m pip install --no-deps -e .` before development checks.
- `arch-lint` requires `.importlinter`; `arch-tests` requires
  `modules.tsw_core.tests.architecture.test_hexagonal_imports`.
- Add or update tests when changing domain behavior, application orchestration,
  command construction, YAML parsing, path handling, repositories, or adapters.
- Mock command execution, network calls, node-provider or VM operations, and
  Docker operations unless the task explicitly requests an integration run.
- Keep Linux behavior as the baseline in tests.

The canonical verification-state policy is
`documentation/handbook/05-development/process/verification-state-policy.md`. It governs the
distinction between default local verification, Three-Amigos applicability,
explicit live consent, live prerequisite/result states, and external quality
gate availability. A local quality-gate pass must not be reported as live,
Selenium, or SonarQube success without executed evidence.

## Documentation

- Record every TSW WSL problem in the Obsidian vault `vault` at
  `Working/Projekte/TSW – Tiny Swarm World/TSW - WSL - Problems/TSW - WSL - Problems.md`.
  Write in German. Include the date, symptoms, known cause, solution or
  workaround, and verification result. Mark unresolved cases open and update
  the same entry when resolved. Omit secrets and report any failed write.
- Use `documentation/README.adoc` as the master documentation hierarchy.
  Assign each new source to exactly one of the seven handbook parts and add
  its link to that part's `README.adoc` source catalogue. Store the source
  physically under `documentation/handbook/<part>/`; do not create parallel
  specialist directories directly under `documentation/`.
- Keep one canonical source per topic. Architecture lives under
  `documentation/handbook/02-architecture/`; audit registers live under
  `documentation/handbook/06-quality-security/audit/`.
- Preserve the native Linux baseline and label Windows host and WSL2 examples.
- Use forward slashes for repository links.
- Update the relevant file under `documentation/` when a behavior, workflow, or
  deployment step changes.
- Keep README instructions concise and operational.

## Change Discipline

- Keep changes scoped to the requested behavior.
- Do not rewrite unrelated legacy modules as part of a narrow task.
- Do not commit generated caches such as `__pycache__`, logs, local virtual
  environments, or IDE state.
- Preserve user changes already present in the working tree.
- Before removing a legacy adapter or config file, verify no tests, scripts, or
  docs still reference it.

## Skill And Agent Governance

Root agent: `tiny-swarm-world-lead-architect`.

This is the repository governance identity for Tiny Swarm World agent and skill
work. It is not a new callable role file. It applies root `AGENTS.md`,
`QUALITY.md`, the active workflow, and the owner map before specialist routing.
Issue-driven work also applies
`documentation/handbook/05-development/process/issue-completion-discipline.md` as the completion
authority for requirement extraction, evidence, verification and final status.

Tiny Swarm World is currently Docker Swarm first. Tiny Swarm World must remain
Kubernetes-aware but not Kubernetes-first.

Tiny Swarm World is not `forensic_analytics`.
Tiny Swarm World is not forensic analytics.
Tiny Swarm World is not a Spring Boot application.
Tiny Swarm World is not a React frontend project.

### Governance Hierarchy

```text
tiny-swarm-world-lead-architect
|
+-- Agent Workflow Orchestrator / Senior Swarm Orchestrator
+-- Workflow Executor Skill
+-- Senior System Architect
+-- Senior Workflow Architect
+-- Senior Requirement Engineer
+-- Senior Documentation Engineer
+-- Senior Tester
+-- Senior DevOps Engineer
+-- Senior Python Automation Developer
+-- Console/status UI skills
+-- Service-boundary and contract-governance skills
```

### Registry And Owner Map

Canonical audit and navigation paths:

- `documentation/handbook/05-development/process/skills/audit/skill-registry.md`
- `documentation/handbook/05-development/process/skills/audit/skill-registry.json`
- `documentation/handbook/05-development/process/skills/audit/organigramm.md`
- `documentation/handbook/05-development/process/skills/audit/owner-map.md`

Repository files govern local responsibilities under the
[shared workflow precedence rule](#pinned-shared-workflow-references).
The registry and organigramm are audit,
navigation, and coordination artifacts.

Owner mapping:

- Organigramm Maintainer: Senior Documentation Engineer, reviewed by Skill
  Registry Conflict Auditor, Senior Workflow Architect, and Senior System
  Architect when hierarchy changes affect architecture governance.
- Process Governance Maintainer: Senior Workflow Architect, reviewed by Senior
  Requirement Engineer, Senior Tester, and Engineering Governance.
- Root Architect: Senior System Architect escalation, with requirement,
  security, DevOps, data, contract, release, or quality owners brought in when
  those concerns are primary.
- Typed Error Router: Workflow Executor / Senior Workflow Architect, with
  Senior Execution Orchestrator for lock conflicts and Senior Tester plus
  Quality Gate Orchestrator for quality failures.
- Service Boundary Governance: Senior System Architect plus
  `service-decomposition-bounded-context`,
  `microservice-runtime-readiness-expert`,
  `microservice-migration-safety-gate`, and `contract-governance-expert`.

### Skill Groups

- Governance and documentation: `engineering-governance`,
  `documentation-sync`, `requirement-engineering`, `github-sub-issues`,
  `arc42-architecture-governance`, `adr-steward`,
  `skill-registry-conflict-auditor`,
  `issue-completion-auditor`,
  `audit-evidence-manager`, `qms-light-governance-expert`,
  `traceability-engineer`, `documentation-audience-architect`,
  `release-baseline-governance-expert`, and
  `tiny-swarm-world-system-architecture`.
- Workflow execution: `workflow-executor`, `workflow-slice`,
  `workflow-slice-execution`, `workflow-orchestration`,
  `execution-profile-router`, and `s3d-execution-orchestrator`.
- Python automation and quality: `python-automation`,
  `python-senior-developer`, `python-cli-automation`,
  `python-test-automation`, `python-pip-packaging-expert`, `quality-gate`,
  `quality-gate-orchestrator`, `platform-quality-gates`, `tdd-expert`,
  `bdd-expert`, and `acceptance-checks`.
- Platform and runtime: `setup-bootstrap-expert`,
  `linux-host-preparation`,
  `network-topology-design`, `docker-engine-installation`,
  `docker-swarm-initialization`, `swarm-node-management`,
  `swarm-stack-deployment`, `swarm-volume-network-governance`,
  `registry-infrastructure`, `image-build-publish`,
  `image-versioning-tagging`, `image-verification`, and service bootstrap
  skills.
- Console/status UI: `frontend-developer`,
  `console-status-ui-developer`, and `terminal-status-dashboard`. These are
  terminal and console skills, not browser or React frontend authority.
- Service boundaries and contracts: `service-decomposition-bounded-context`,
  `microservice-runtime-readiness-expert`,
  `microservice-migration-safety-gate`, `contract-governance-expert`,
  `contract-first-api-steward`, `protobuf-contracts`, `grpc-ingestion`, and
  `grpc-streaming-specialist`.
- Security and audit remediation: `isms-light-security-governance-expert`,
  `owasp-asvs-local-infrastructure-expert`,
  `supply-chain-security-expert`, `live-evidence-validation-expert`, and
  `branch-ci-governance-expert`.

Do not route Tiny Swarm World work to unrelated Spring Boot, browser React,
forensic analytics, generic backend/frontend, database/vector/graph analytics,
JavaParser scanner, Joern scanner, BTM generation, or removed
`microservice-senior-expert` roles unless a later explicit workflow verifies
that scope from repository evidence.

Project skills are discoverable only as `.agents/skills/<skill-name>/SKILL.md`
unless local skill discovery rules change. Grouped `.md` files are not
authoritative skill entrypoints.

### Workflow Execution Rules

- Every Epic creation must use `.agents/skills/github-sub-issues/SKILL.md`.
  Local drafts must record pending native linkage verification; publishing a
  GitHub Epic with child issues requires verified native Sub-Issue relationships.
  Markdown checklists and `Parent: #N` text do not satisfy this requirement.
  Follow the skill's duplicate checks, ID validation and conflict handling.
  Skill invocation alone does not authorize GitHub publication.
- Issue and workflow text must follow
  `documentation/handbook/05-development/process/verification-state-policy.md`: local quality is the
  default authority; live and external checks require applicability, explicit
  consent or access, and state-specific evidence.

- Exact `workflow execute` uses `.agents/skills/workflow-executor/SKILL.md`.
- Issue-driven work must follow
  `documentation/handbook/05-development/process/issue-completion-discipline.md`: extract a
  requirement matrix before implementation, map every requirement to
  implementation and verification evidence, and block `DONE` when any
  requirement is open or unverified.
- Completion of issue-driven work requires `issue-completion-auditor` review.
  The implementer must not be the only authority deciding that an issue is
  done.
- Verify the active workflow, branch, slice metadata, locks, and quality gates
  before any write-capable work.
- Use S3/S3D preflight for workflow execution.
- During every `workflow execute`, inspect each executable slice and decide
  automatically whether it can be split into specialist execution streams.
- Prefer automatic work distribution when backend, frontend, tests, runtime,
  documentation, quality, architecture, or security concerns are clearly
  separable.
- Use real Codex subagents where supported. If real subagents are unavailable
  or not visible, perform an explicit role-based fallback review in the main
  execution thread and record that fallback in evidence.
- Parallel stream work must use isolated Git worktrees and stream branches.
- Do not parallelize unsafe slices, including overlapping files, unclear
  architecture boundaries, contradictory requirements, mandatory ordering,
  shared migrations, strict database/schema sequencing, generated-file merge
  conflicts, unclear secrets handling, weakened safety guards, or a Three
  Amigos decision that marks the slice as not safely parallelizable.
- Codex remains the final integration owner for consolidation, tests,
  evidence, PR readiness, and merge readiness.
- `workflow execute` must never call `workflow create` backwards.
- Each slice commit must represent exactly one slice; multi-slice commits are
  forbidden.
- External AI, subagents, or stream workers may advise or produce isolated
  stream changes, but Codex remains the final executor and decision owner.
- Subagents or stream workers must not directly merge to the main workflow
  branch without consolidation.
- Keep slice edits inside the workflow's allowed files and locks.
- Run targeted checks first, then required `QUALITY.md` gates.
- Classify failures through the Typed Error Router before retries.
- Slice checkpoint push is not `push auto` and must not create or merge a pull
  request.
- Workflow-create publication is not `push auto`; after `workflow create`, the
  default publication action is a guarded commit and branch push to
  `origin/<workflow-branch>` without PR merge, branch deletion, or cleanup.
- Exact `push auto` may publish and automatically merge any task-scoped
  implementation change, including Python product code and Python
  product-behavior tests. It is blocked for workflow-create-only branches
  unless the user explicitly confirms a workflow-documentation-only PR merge
  after the workflow-create guard is reported.
- `push auto` must run the full guarded lifecycle: create the commit, push the
  branch, create or reuse a pull request, wait or retry until required checks
  are green including SonarQube when configured, merge the pull request, delete
  the merged remote head branch, and clean up the local branch.
- `push auto` must stop on unrelated changes, sensitive files, generated local
  artifacts, failed or unverifiable required checks, failed or unverifiable
  SonarQube status, unknown mergeability, or unverifiable branch cleanup.

Stop and report when documented behavior cannot be verified from repository
evidence, a governance conflict remains unresolved after applying
[workflow precedence](#pinned-shared-workflow-references), ownership or quality authority would
require guessing, planned behavior would be documented as implemented behavior,
a workflow would touch product implementation outside its declared scope, live
infrastructure commands would be required without explicit approval, or an
architecture decision or ADR is needed before continuing.

## Command Shortcuts

- If the user sends exactly `cc`, execute the workflow in `commit_push.md`.

## Pinned shared workflow references

For an adopted workflow, the verified, pinned ai-capabilities method takes
precedence over conflicting TSW instructions, skills and workflow text.
Apply the shared method and correct the conflicting local text at its source.
Keep compatible local requirements and decisions that ai-capabilities assigns
to the project. See [ownership and conflict resolution](documentation/handbook/05-development/process/shared-capabilities.md#ownership-and-conflict-resolution).

For an authorized incident-to-PR assignment, select
`python3 -B .agents/capabilities/resolver.py ac.rca-to-pull-request --read-only`
after local routing. Use the local [Three Amigos resolution](.agents/skills/rca-three-amigos-resolution/SKILL.md)
with all local gates.
Keep diagnosis-only requests on the existing read-only path. The shared
route ends at PR handoff and grants no publication or merge authority.

The local activation resolver still decides external eligibility. These references add no executable skill and never authorize a host, write, live check or repair. Keep the four local review roles, conditional UI review and issue-completion audit.

After local routing, use `python3 -B .agents/capabilities/resolver.py <skill-name>`
from this root for a mapped skill, once per applicable task. On a cache miss with no
local source, retry with --online only if public GitHub reads are authorized.
Follow the verified method for the selected route. For an uncategorized material task start with
`intake`, then load only the matching route. Use `diagnosis --read-only`
for investigations, `issue` for issue refinement and `finish` for PR handoff.
Skip extra lookups for trivial work. Never start shell commands during an
inspection-only hook. Respect local command and network permissions.

See [route selection, offline use and recovery](documentation/handbook/05-development/process/shared-capabilities.md).
On missing evidence or a failed lookup, preserve the local gates and report
the gap. Pause the affected step until the pinned method can be verified.
