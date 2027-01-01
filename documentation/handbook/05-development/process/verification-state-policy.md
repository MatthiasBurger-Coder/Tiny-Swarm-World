# Verification-State Policy

This policy is the canonical repository rule for deciding whether local,
live, browser, installation, or external quality checks apply to a change.
It is referenced by `AGENTS.md`, `QUALITY.md`, the workflow processes, and the
issue-completion discipline.

## Disposable test systems

These rules apply across all issues and workflows on designated native Linux,
Windows and WSL test systems. They do not authorize changes to development
workspaces, unrelated distributions, shared settings or user data.

- Keep the host operating system installed. No host snapshot, restore point
  or backup is required for testing or cleanup. Reset only TSW-owned test
  state. Preserve the evidence for each run.
- If a system stops responding, restart the affected guest or host within
  the authorized scope. Between runs, adjust the configuration or version of
  affected test services, update them in place or reinstall them as needed.
  Verify service health and record the versions used for the next run.
- Start independent live installation tests with a fresh TSW installation.
  Keep the Windows reset and fresh deployment rule for every independent
  Windows run. Coordinate Windows and WSL through the orchestrator, Windows
  agent and WSL agent. Native Linux checks use their own verified context.
- Preserve state across steps of a repeat, upgrade or recovery scenario.
  Record unplanned restarts and manual repairs as interventions. They cannot
  establish automatic recovery. Keep the original result when retesting.
- Reuse valid approvals for the same scope. Identify missing prerequisites
  and supply them when authorized. Request only missing permissions.

## Cross-platform rehearsal (#613)

| Requirement | Procedure | Evidence |
| --- | --- | --- |
| AC-16-1 | Run the three enrolled contexts, withhold delivery on failure, review recovery and qualify a new revision | Command trail, per-context reports and delivery checkpoint |
| AC-16-2 | Evaluate hosted checks alone | Three missing machine observations and no Git effects |

Use [the rehearsal plan](../../../../.agents/orchestrator/qualification.py)
for each immutable candidate. Record the run ID, head, base and reviewed
authorizations before dispatch. Run the native quality gate and the
Windows preflight and Pester contracts. Verify the selected guest separately
with the checkout probe. Include the available #577 tests in the candidate.
Record reset, fresh deployment and results separately. Preserve raw skips
and withhold qualification for skipped required checks.

Review each sanitized report and its digest independently. Keep CI and
simulations outside the machine evidence catalogue. Pass every gap to the
recovery owner and retain the original checkpoint. After review, repeat
all three checks on the replacement revision under a new run ID. Require
the stage decisions below and recheck the delivery binding before any Git
effect. Record the actual merge and cleanup separately. Product decisions
remain with #550, #579 and #580.

Use `assess_recovery` with the preserved failed run and the reviewed
replacement head. A successful diagnostic retry on the original revision
cannot release the hold. Keep the provisioning record at its original
revision when staging a new checkout within the same recovery scenario.
Verify both replacement checkouts independently.

In [PR #643](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/pull/643),
the guest probe failed on `16407e91` before bridge registration. Native
Windows preflight and 90 Pester tests passed. The network plan required
Incus network project evidence. The earlier Ubuntu package response omitted it.
The [reviewed 7.8 build](../../07-evidence-release/evidence/incus-7.8-wsl-listener-qualification.md)
provided it. The SSH session could not display the initial Windows dialog.
Reinventory left only registration pending. A temporary PowerShell 7
console transport for the existing network adapter allowed the owner
prompt. The guest probe then passed on the same head. This was a
diagnostic retry. The standard runner still requires an interactive
Windows session. See the PR for replacement results and delivery state.

## Stage decisions

[Issue #601](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/601)
uses the following requirement and verification map.

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| Separate authorized checks, candidate and PR | QUALITY.md, commit_push.md and D8 stage table | Stage ordering tests |
| Reconcile local, live and external states | Gate evaluator and state tables below | Missing evidence and mismatched state tests |
| AC-04-1 | Checkpoint policy | Passing checkpoint with pending PR test |
| AC-04-2 | Live preflight | Missing consent test before dispatch |
| Preserve advisory Q11 | Only explicit D8 requirements enter the plan | Advisory and mandatory report tests |
| Delivery | Linked PR | Candidate, native test results, hosted checks and live exclusions |

Use [the D8 evaluator](../../../../.agents/orchestrator/verification.py)
with the reviewed check plan in this order. A check becomes mandatory at
its assigned stage and stays mandatory for subsequent transitions.

| Stage | Required decision |
| --- | --- |
| `pre_commit` | Run only explicitly authorized checks or checks authorized by PR preparation. Credentials and a request to commit alone confer no test consent. |
| `checkpoint` | Require the assigned local build, tests, architecture, documentation and workflow version evidence. An authorized branch checkpoint can pass with PR results pending. |
| `candidate` | Verify the immutable candidate against its required environments. Require separate scoped authorization before each live mutation. |
| `merge` | Recheck the candidate, current base, reviews, required CI and applicable Sonar results. No pending result can satisfy a required gate. |

The coordinator supplies one `Requirement` per check, unique names, and
the authorized names for this run and scope. Before dispatch call
`preflight`. Record its exact denial and stop that check before any effect.
Before each transition call `blockers` with the stage, plan, authorizations
and independently validated results for this revision. Record all returned
reasons. Invalid input, no due requirements or any blocker stops the
transition. A successful decision confers no Git or live permissions.
Discard stale results when inputs change. Evidence references must point to
reviewed artifacts. The evaluator does not authenticate artifacts.

Use `LOCAL_VERIFIED` with a reference only after success, `LOCAL_FAILED`
for failure, `LOCAL_AUTHORIZATION_MISSING` for absent permission and
`LOCAL_EVIDENCE_MISSING` for absent proof. Missing live or external proof
uses `LIVE_EVIDENCE_MISSING` or `EXTERNAL_GATE_EVIDENCE_MISSING`.
Pending PR checks use `EXTERNAL_GATE_PENDING`. Preserve the specific
observed live and external states below. Q11 notes are advisory by default.
Only a report explicitly required by the workflow enters D8 as mandatory.

## Test profile

[Issue #602](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/602)
binds logical targets in [targets.py](../../../../.agents/orchestrator/targets.py).

| Requirement | Implementation | Native verification |
| --- | --- | --- |
| AC-05-1 | Resolve distinct Linux, Windows and guest contexts before dispatch | Three bindings, platform, capabilities and parent tests |
| AC-05-2 | Deny missing or changed enrollment without disclosing identity | Changed identity, absent approval and sanitized denial tests |
| Linux trust | Read enrolled identity locally and require pinned remote transport | Enrollment file and trust tests |
| Host Fabric alignment | Consume operator bindings and fresh observations through a narrow port | Boundary review and linked PR |
| Evidence | Record logical outcomes only | Linked PR records candidate, environments and live omissions |

The operator supplies private bindings outside Git. The adapter implements
`Enrollment` with independent approval and observation sources. Never
derive approval from a probe, address, SSH alias or credential. Verify
transport pins before remote observation. Set `local` only for execution
on the destination itself. Resolve immediately before dispatch and use the
same verified session. Persist only logical context and fixed denial codes.

- Native Linux requires the existing on-host `linux_enrolled` comparison of
  `~/.config/tiny-swarm-world/test-host-id` against `/etc/machine-id`.
  Verify the native platform independently and reject WSL. For SSH check
  the operator hint, effective route and trusted Linux pin before connecting.
- Native Windows requires separate operator approval of the machine identity
  and independent Windows trust. Require additional capabilities such as
  Pester for the selected command.
- WSL2 requires the verified parent with WSL2 support, the approved guest
  identity and the exact named distribution. A replacement needs explicit
  reapproval. Never fall back to another distribution.

The port leaves inventory to #382, trust changes to #384, capability
discovery to #385 and distributed preflight to #386. Until those contracts
are available, #606–#608 own platform observations. Use no implicit enrollment
or shared scheduling. Keep the product acceptance reservation separate.

## Cross-platform impact

[Issue #603](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/603)
extends [quality impact classification](../../../../.agents/skills/quality-impact-classifier/SKILL.md)
with the [context matrix](../../../../.agents/orchestrator/impact.py).

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| AC-06-1 | Union path and criterion impacts, with reasons and checks for each target | Shared installer and shared criteria tests |
| AC-06-2 | Retain every context and require review for unknown impact | Unclassified bootstrap and invalid input tests |
| Scope | Native baseline, WSL regression, explicit exclusions and live applicability | Native, WSL and mixed scope tests |
| Delivery | Reuse quality-impact-classifier and #602 contexts | Linked PR records native results, revision, hosted checks and live exclusions |

Use repository-relative POSIX paths including both sides of renames.
For each acceptance criterion provide a unique ID, reviewed impact scope
and explicit live applicability. Use multiple scenario IDs for differing
live scopes. Scope and path requirements accumulate. Until dispatch is
automated, review the following matrix manually with ongoing WSL changes.

| Impact | Native Linux | Native Windows | Named WSL2 guest |
| --- | --- | --- | --- |
| Confirmed native only | Python quality gate | Record exclusion | Record exclusion |
| WSL | Native regression gate | Pester 5 and setup preflight | Registration, bridge and available #577 regression checks |
| Shared installer, runtime, network, service or release | Python quality gate | Pester 5 and setup preflight | Registration, bridge and available #577 regression checks |
| Unknown path or criterion | Retain checks | Retain checks | Retain checks |

Escalate any review request before dispatch. Record the resolution and
rerun classification after an approved mapping change. An unavailable
mandatory suite remains a gap. Report missing regression coverage to #577.
`LIVE_REQUIRED` is a planning flag. A WSL-only live criterion retains
non-live native regression. Apply the consent gate separately to every
mutation. Neither a plan nor an exclusion constitutes evidence of execution.

## Native Linux execution

[Issue #606](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/606)
uses the [destination adapter](../../../../.agents/orchestrator/native_linux.py).

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| AC-09-1 | Execute an allowlisted gate in a verified clean checkout, return revision, exit and totals | Clean candidate and skip count tests |
| AC-09-2 | Reject WSL, mismatched and dirty checkouts without repair | Refusal and preservation tests |
| Scope | Reuse #602 enrollment, existing pinned transport and QUALITY.md | Native gate results and independent review |
| Delivery | Keep live mutations separate from local quality | Linked PR records candidate, environment and exclusions |

Run `native_linux.run(root, candidate, gate, authorized=...)` on the
verified destination, locally or through the existing pinned session.
Confirm the effective SSH route against the current operator hint first.
Use a dedicated clean checkout, an activated environment with locked
dependencies, the full reviewed Git SHA and authorization from D8.
The adapter rechecks local enrollment, native platform and checkout.
It executes only named quality gates with a bounded timeout. Use
`quality` for the canonical command. Record the returned command, target,
revision, exit code and final unittest totals, including skips. The
architecture suite also runs independently within the full gate, so its
tests must not be added twice. Missing counts cannot prove a test pass.

A timeout requires reconciliation before retry. Preserve dirty files and
stop on checkout drift. Leave transport to #383 and operational acceptance
to #550. The adapter has no installation or live mutation mode.

## Native Windows execution

[Issue #607](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/607)
uses the [Windows adapter](../../../../.agents/orchestrator/native_windows.py).

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| AC-10-1 | Verify enrollment and clean checkout, run Pester 5, record totals and host context | Passing contract and preflight tests |
| AC-10-2 | Reject empty discovery, required skips, failures and incomplete totals | Counterexample tests |
| Reuse | Invoke #567 wrapper and available #577 tests without guest operations | Command and platform review |
| Delivery | Keep hosted contracts and live acceptance distinct | Linked PR records native fixture results, revision, hosted checks and live exclusions |

Use `native_windows.run` inside the designated Windows session. The
coordinator verifies reset and fresh deployment before each Windows run
and passes its confirmed revision. Use the private #602 enrollment port
with independent machine observation, PowerShell and Pester 5 capability
checks. For local observation use `LocalWindows(record)` with a private,
operator-controlled file containing the SHA-256 of the trimmed lowercase
MachineGuid encoded as UTF-8. Never derive the approved value during a run.
Scope any private Pester module directory to the test process via
`PSModulePath`. For approved preflight select `preflight=True`. A nonzero
`setup_wsl.ps1 -Preflight` exit prevents Pester execution. The adapter
runs the existing test directory under native PowerShell 7.3 or newer.
Every selected test is mandatory. Zero passes, skips, failed or inconsistent
totals and nonzero exit codes withhold verification.

Record reset, deployment and contract outcomes separately. Hosted Pester
results belong to CI only. Guest acceptance stays pending even on successful
native Windows verification. Do not start a distribution through this adapter.

## WSL2 guest execution

[Issue #608](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/608)
uses the [guest adapter](../../../../.agents/orchestrator/wsl_guest.py).

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| AC-11-1 | Bind the guest to the verified Windows parent, named registration and exact checkout | Profile and revision tests |
| AC-11-2 | Reject unavailable targets without provisioning or default selection | Missing, stopped and unrelated guest tests |
| Reuse | Invoke registration, session, bridge and checkout contracts from #587 and #588 | Command review and adapter tests |
| Delivery | Keep #565 product operations and #577 coverage separate | Linked PR records environments, revision, checks and live exclusions |

Run `wsl_guest.run` from the exact clean Windows checkout after confirming
fresh deployment, an active owner session and approval for this check.
Pass the private profile with the verified Windows parent digest, the
SHA-256 of the UTF-8 lowercase registration GUID in D format, exact
distribution, non-root Linux user and staged repository under /home.
Use an operator-approved baseline independent of runtime observations.
Keep those values out of the evidence. Record the logical profile, candidate,
guest result and parent separately from the Pester report.

The adapter inspects the session without applying changes. It requires the
selected registered WSL2 guest to be running before calling the existing
checkout and bridge verifier. Preserve the active session through completion.
Any timeout or uncertain effect requires reconciliation. Never retry using
a default guest. This check covers the available staged verification path
from #571–#574. Keep additional #577 regression suites as separate checks.
Installation, journal recovery and service repair remain with #565.

## Coordinated runs

[Issue #609](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/609)
connects the workflow executor to the [verification coordinator](../../../../.agents/orchestrator/coordinator.py).

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| AC-12-1 | Bind every job to a frozen revision and run ID, lock resources | Parallel hosts and serialized guest test |
| AC-12-2 | Retain unresolved operations and inspect before retry | Disconnection, timeout and reconciliation tests |
| Isolation | Require distinct verified checkouts, bounded time and durable results | Refusal and persistence tests |
| Boundaries | Reuse #606–#608 adapters and #388 ordering principles | Linked PR records native results and live exclusions |

Use one private persistent POSIX controller directory outside disposable
checkouts for every run sharing these machines. Pass the frozen full Git
revision and one `Lane` per selected target to `dispatch`. Before dispatch
apply D8, target authorization and the profile matrix. Bind each inspection
to its own isolated checkout on the verified destination. Check root,
revision and cleanliness inside the reservation. Use the same checkout
for execution. Retain the reset and fresh deployment requirements.

Supply asynchronous callbacks. Pass the immutable job to each operation,
invoke the matching #606–#608 adapter under the existing trusted route,
save its sanitized observation by run and target and return its verified
boolean. Wrap blocking destination calls with `asyncio.to_thread` or the
existing asynchronous transport. Bound the transport timeout as well.
Cancellation, transport exceptions and unknown effects must propagate. Keep Windows
and guest operations ordered. Linux runs independently.

Inspect the durable plan and each target file before advancing. A missing
result, busy resource, interrupted dispatch or failed check blocks readiness.
The shared Windows resource also covers guest operations. After unknown
effects inspect the pending job on its destination, compare run, target
and revision, establish that the operation ended and verify resulting state.
Call `reconcile` only with that inspection. Never clear a pending marker to
force a retry. Preserve prior evidence and start a new run for a retry.
These reservations cover engineering checks on one controller. Coordinate
external reservations separately with owners, including #577 and #579.

## Evidence aggregation

[Issue #610](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/610)
uses the [criterion validator](../../../../.agents/orchestrator/verdicts.py).

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| AC-13-1 | Group verified row references by criterion | All lanes and independent criteria tests |
| AC-13-2 | Name absent, conflicting, stale, skipped and failed observations | Earlier guest SHA with successful CI test |
| Provenance | Check scope, time, source, command and reviewed artifact links | Mismatch and unsafe link tests |
| Integration | Reuse the plan and D8 reviews, separate #389 and #319 | Linked PR records native results and live exclusions |

Mark each planned row with its evidence source. Use `LOCAL` for direct
local checks, `LIVE` for designated live observations, `CI` for hosted
jobs and `PR` for pull request decisions. Separate rows even where the
command matches. Use the same frozen revision and run ID as the dispatcher.

Before calling `aggregate`, the evidence reviewer inspects the actual
artifact, verifies the observation against it, checks provenance and
redaction and computes SHA-256 from the approved bytes. Supply a separate
catalogue of reviewed relative references and digests for this run.
Do not accept a catalogue supplied by the result producer. Reject links
outside the evidence package, private names, credentials and identifiers.
Use logical row IDs and sanitized command templates. Supply timezone-aware
timestamps and count skips for required observations. Preserve raw suite
skip totals separately with reviewed exclusions.

Reject invalid plans or run scopes. A criterion passes only if every
required row has exactly one matching, current passing observation.
Use the named gaps to request fresh evidence. An earlier guest result
cannot be replaced by hosted CI. Preserve links to valid rows for diagnosis.
#389 owns product run bundles and #319 owns release acceptance.

## Failed verification recovery

[Issue #611](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/611)
uses [the recovery router](../../../../.agents/orchestrator/recovery.py).

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| AC-14-1 | Preserve symptoms, evidence, confidence, defect, regression and owner | Reproduced contract test |
| AC-14-2 | Invalidate qualification on change and require a fresh plan | Replacement revision test |
| Routing | Distinguish product, installation, infrastructure, consent and stale results | Routing and hold tests |
| Bounds | Carry retry history across calls and cap attempts at three | Retry exhaustion test |
| Integration | Use local RCA, review and Typed Error Router decisions | Linked PR records native checks, candidate and live exclusions |

Apply [Typed Error Router](../../../../.agents/skills/workflow-executor/SKILL.md#typed-error-router)
and [root cause analysis](../../../../.agents/skills/root-cause-analysis/SKILL.md)
to the failed row. Record the observed symptom separately from any causal
hypothesis. Use the pinned diagnostic route read-only and preserve independent
counter-evidence. Capture defect link and regression example for a product
failure. #576 owns product diagnostics and #574 installation recovery.
Stale evidence requires fresh observations. Missing consent stops dispatch.
Infrastructure prerequisites belong to Senior DevOps.

Save the sanitized `Recovery` record with the issue evidence, including
the failed job link, original command, confidence, assigned owner, action
and every attempted run ID. Continue the same record across restarts.
Before a retry verify authorization and reconcile outstanding effects.
Append the next attempt before dispatch. Stop after three and escalate.
Do not reset the count on another failure of the same operation.

On a candidate change revoke qualification immediately. Repeat impact
classification, select the [scoped review](shared-capabilities.md#review-selection)
and call `replan` with the updated complete matrix. Submit all pending
rows under a new run ID. Preserve each required row ID, criterion,
scenario, target and source. Route any proposed removal back to scope review. Keep old results for diagnosis only. Gate owners
must still authorize each action. Never automatically open a defect,
install software or invoke repair from triage.

## Git delivery reconciliation

[Issue #612](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/612)
uses the pinned git-delivery references and [local controller](../../../../.agents/orchestrator/delivery.py).

| Requirement | Implementation | Evidence |
| --- | --- | --- |
| AC-15-1 | Confirm integration, reconcile closure, remove verified resources in order | Already closed and ordered cleanup tests |
| AC-15-2 | Retain handoff on unknown or changed merge state | Queue, changed head and checkpoint tests |
| Authority | Separate authoring, checkpoint, PR, merge, issue and cleanup effects | Permission and gate tests |
| Integration | Bind release governance, push rules and git-clean | Linked PR records native results and authorized delivery |

Resolve the pinned `finish` and `cleanup` routes and apply the local
[publication modes](../../../../.agents/skills/release-branch-governance/push-rules.md#publication-modes).
Workflow creation and checkpoint publication stop at their authorized
branch boundary. Normal push may publish the PR. Only separately approved
automatic delivery enters reconciliation. Enforce the creation-only guard.

Bind the operator to one repository, issue, PR, task branch, canonical
linked checkout and expected head and main base commits. Keep its private
checkpoint directory outside the disposable tree. Inspect the retained
checkpoint after interruption. Reconstruct permissions from the actual
request, never from that file. Pass independent grants for merge, closure,
remote deletion, worktree removal and local deletion.

The Git operator supplies fresh observations before and after each effect.
Verify PR identity and current base, approval, applicable CI, Sonar, D8
and independent issue audit for the expected head. After integration verify
the actual merge commit and its source mapping on main. Use the reviewed
pre-merge base as the binding for that merged PR. Require completion status
for an already closed issue. Keep unknown states unresolved.

Before any removal verify ownership, current ref tips, preservation of
unrelated work, stashes, pending operations, ignored files and other users.
Recheck at execution time. Use expected-head merge protection and conditional
remote deletion with an explicit lease. Verify remote absence, remove the
clean linked checkout from outside it, verify both directory and registration
absence, then use safe local branch deletion. Never force cleanup. If a
requested effect is absent, skip it. On unexpected state or uncertain effect
retain the checkpoint and reconcile from fresh independent observations.

## Default local verification

Unless a Three-Amigos decision classifies a live or external check as
applicable and separate operator consent is available, implementation
verification consists of:

```bash
python3 modules/tsw_core/tools/linux/quality_gate.py quality
```

plus focused unit, integration, architecture, contract, or mocked-adapter
tests appropriate to the change. The command is the default authoritative
local gate.

The default gate must not implicitly:

- create or destroy VMs or containers;
- reset an installation;
- change WSL, Linux, or Windows networking;
- bootstrap LXC, LXD, or Incus;
- deploy Docker or Swarm stacks;
- use real credentials;
- start Selenium against live services; or
- require a SonarQube or other external result that the workflow cannot access.

## Applicability decision

The Three-Amigos note for each affected workflow must classify every optional
gate as exactly one of:

| State | Meaning |
|---|---|
| `NOT_APPLICABLE` | The check protects no behaviour changed by the workflow. |
| `APPLICABLE_LOCAL` | A local, static, mocked, or deterministic check protects the changed behaviour. |
| `APPLICABLE_LIVE` | A live installation, service, browser, or infrastructure check protects the changed behaviour. |
| `APPLICABLE_EXTERNAL` | An external system, such as SonarQube, protects the changed behaviour. |

This decision explains why the gate applies and what behaviour it protects. It
does not grant permission to mutate live infrastructure. Live execution still
requires explicit operator approval through the approved live-validation
mechanism.

## Live-validation states

Installation, Docker/Swarm, LXC/LXD/Incus, networking, service bootstrap,
credential-backed, and browser/Selenium checks use these states:

| State | Meaning |
|---|---|
| `LIVE_NOT_APPLICABLE` | The live check was classified as not applicable. |
| `LIVE_CONSENT_MISSING` | The check applies, but explicit operator consent is absent. |
| `LIVE_PREREQUISITE_MISSING` | Consent exists, but a required runtime, credential, or service prerequisite is absent. |
| `LIVE_BLOCKED_BEFORE_MUTATION` | A guarded preflight stopped the check before mutation. |
| `LIVE_FAILED_AFTER_MUTATION` | The check failed after live mutation started. |
| `LIVE_PARTIAL` | Only part of the live scenario was verified. |
| `LIVE_DEGRADED` | The scenario completed with an observed degraded or incomplete runtime state. |
| `LIVE_VERIFIED` | The authorized scenario executed successfully and produced redacted evidence. |

Only `LIVE_VERIFIED` may be described as live success. A skipped test,
unavailable credential, missing prerequisite, absent infrastructure, or missing
evidence is never a pass. A failure after mutation blocks completion until it
is repaired or handled under the repository blocker policy.

For installation-relevant pull requests, installation and browser-verification
applicability must always be classified. The existing canonical WSL2 reset
live-install compatibility command remains:

```bash
./install.sh --headless --confirm-reset --non-interactive-live-approval
```

Ordinary native and WSL2 installation now reconciles. The reset command above
is explicitly destructive deprecated WSL compatibility, never the default.
Host preparation remains a separate operator step. The ordinary live-install
command omits the destructive reset flag:

```bash
./modules/tsw_native_linux/boostrap/prepare_linux.sh --preflight
./modules/tsw_native_linux/boostrap/prepare_linux.sh
./install.sh --headless --non-interactive-live-approval
```

For issue #427, the operator's 2026-09-27 amendment makes a clean Ubuntu 26.04
first installation, a safe second run and interruption recovery the required
live scenarios. Ubuntu 24.04 remains a supported host path with local tests,
but its live result is tracked separately. Reconciliation of an existing
platform is `LIVE_VERIFIED` only for that specific scenario; it is not clean
installation evidence. Use an isolated clean host or a verified pre-install
snapshot for the clean scenario, and record each result separately.

It is opt-in and must never be executed automatically merely because a change
touches an installation-related file. When authorized, the evidence must be
redacted and identify the command, runtime classification, selected profile,
reset/setup result, exit code, evidence path, and blocker or success summary.

## External quality-gate states

SonarQube and other external systems use these states:

| State | Meaning |
|---|---|
| `EXTERNAL_GATE_NOT_APPLICABLE` | The external check protects no behaviour changed by the workflow. |
| `EXTERNAL_GATE_UNAVAILABLE` | The external system or its result cannot be accessed. |
| `EXTERNAL_GATE_BLOCKED` | Repository policy prevents publication or merge until the external gate can be observed. |
| `EXTERNAL_GATE_FAILED` | The accessible external result is a failure. |
| `EXTERNAL_GATE_VERIFIED` | The workflow accessed the actual external result and it passed. |

`EXTERNAL_GATE_VERIFIED` is valid only when the actual result is observable.
When the gate is unavailable, the local quality gate remains authoritative for
local implementation completion; publication or merge may still be blocked by
repository rules. An unavailable external result must never be reported as
green.

## Completion and evidence language

Workflow and issue text must distinguish:

1. implementation completion based on local verification;
2. live applicability, consent, prerequisites, and evidence state; and
3. external-gate availability, result, and publication policy.

Claims such as “live verified”, “Selenium passed”, or “SonarQube is green”
require executed, redacted evidence for the actual scenario. The presence of a
configuration file, a skipped test, a planned command, or a reachable-looking
URL is not evidence of success. Local files such as
`.tiny-swarm-world/local/live-installation.env` are configuration inputs only;
they do not grant live consent and must not be committed.
