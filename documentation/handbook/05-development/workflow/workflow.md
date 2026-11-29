# #516 Classic Beta Native Linux acceptance

Workflow ID: issue-516-classic-native-acceptance
workflowVersion: 1.0
Branch: `feature/workflow-issue516-native-20261129`
Status: READY_FOR_WORKFLOW. Live execution gated.
Execution profile: FULL_PATH
Authoring baseline: `417120b5d36fafffc9927bad1bc8a82b0c11a7a4`
Issue: [#516](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/516)

## Outcome and scope

Qualify the released Classic operator path on Native Linux and hand the
candidate-bound results to #517. Read the [Three Amigos decision](authoring-review.md),
[requirement matrix](requirement-matrix.md), [prerequisites](prerequisite-ledger.md)
and [scenario plan](scenario-plan.md). The frozen operator artifact is the
official Git checkout for RC-6.3. Follow its public setup and upgrade guides.
The host identity rule in root AGENTS.md applies to future sessions including
read-only and local verification. An identity match admits the host as a target.
Validate fixture readiness and live consent separately.

This workflow covers fixture admission, operator acceptance, retrospective
evidence review and defect routing. It excludes Python/product repair, runtime
architecture or contract changes, UI implementation, destructive reset without
specific consent and the #517 release decision. arc42 constraints and quality
requirements and the native lifecycle ADR were checked. No design amendment is
needed for this scope.

## Slice 01 — Admit the host, candidate and existing evidence

```yaml
slice_id: S516-01
profile: FULL_PATH
owner: senior_tester
secondary_reviewers: [senior_system_architect, senior_devops]
affected_files: [.tiny-swarm/evidence/issue-516/requirement_matrix.md, .tiny-swarm/evidence/issue-516/test_results.md]
affected_modules: []
affected_contracts: []
dependencies: []
parallel_group: serial-01
file_locks: [.tiny-swarm/evidence/issue-516/requirement_matrix.md, .tiny-swarm/evidence/issue-516/test_results.md]
contract_locks: []
architecture_locks: [native-test-host]
quality_gates:
  targeted: ["git diff --check"]
  required: ["Verify official Git SHA, tree and six release manifest checksums", "Audit retained evidence and operator fixture admission"]
documentation:
  arc42: [02_constraints, 10_quality_requirements]
  adr: [adr-native-linux-preparation-and-install-lifecycle]
stop_conditions: [Unverified host or checkout, Candidate identity mismatch, Unsafe fixture or missing consent for live steps]
```

Verify branch and baseline with `git status --short --branch`. Compare
`git ls-remote origin refs/tags/0.5.0 refs/tags/0.6.3` and
`git rev-parse '0.6.3^{tree}'` with the release. Check the published
`RC-6.3-SHA256SUMS` against the tagged files. Verify local enrollment per
AGENTS.md and verify the actual fixture checkout before any authorized checks.
For HOST-01 record only identity match, native classification and checkout
identity. For BETA-03/04 and R516-E audit commands, exits, SHA, fixture provenance,
before/after state and protected digests. Report gaps per case. Retain
verified results and prepare a consented rerun only where a gap prevents reuse.
Record remaining human or fixture prerequisites for BETA-02.

## Slice 02 — Run independent operator acceptance and route deviations

```yaml
slice_id: S516-02
profile: FULL_PATH
owner: senior_devops
secondary_reviewers: [senior_tester, senior_requirement_engineer, senior_python_automation_developer]
affected_files: [.tiny-swarm/evidence/issue-516/test_results.md, .tiny-swarm/evidence/issue-516/acceptance_checklist.md]
affected_modules: [tsw_native_linux, tsw_core]
affected_contracts: []
dependencies: [S516-01]
parallel_group: serial-02
file_locks: [.tiny-swarm/evidence/issue-516/test_results.md, .tiny-swarm/evidence/issue-516/acceptance_checklist.md]
contract_locks: []
architecture_locks: [native-test-host, incus-swarm-fixture]
quality_gates:
  targeted: ["git diff --check"]
  required: ["Human public Quickstart and candidate-native Browser/API acceptance", "Redacted case evidence and defect traceability"]
documentation:
  arc42: [02_constraints, 10_quality_requirements]
  adr: [adr-native-linux-preparation-and-install-lifecycle]
stop_conditions: [Missing independent human operator, Missing clean supported fixture, Missing live consent, Unsafe or undocumented intervention]
```

Apply the [scenario plan](scenario-plan.md). BETA-02 requires a human outside
implementation and a clean native baseline. Record exact commands and exits
for guided setup, documented resume if used, required service functionality
and authenticated checks. Before mutation confirm owned disposable or verified restorable scope
and action-specific approval. If an approved restore path is needed,
obtain separate explicit approval before executing it. Preserve evidence
before reattempting a failed phase. Capture SHA, full artifact identity,
baseline, timestamps, redacted pre/post state and explicit verification state.
If retained upgrade evidence is insufficient, repeat only the missing case
on the approved separate RC-5 fixture. For R516-E identify the responsible
issue for the inventory limit and record the redacted reproduction. Obtain
authorization before external issue writes. Stop release acceptance on any
unresolved mandatory case. Report observations under the canonical
[verification-state policy](../process/verification-state-policy.md).

## Slice 03 — Audit and hand off to #517

```yaml
slice_id: S516-03
profile: FULL_PATH
owner: senior_requirement_engineer
secondary_reviewers: [senior_system_architect, senior_tester, senior_documentation_engineer]
affected_files: [.tiny-swarm/evidence/issue-516/requirement_matrix.md, .tiny-swarm/evidence/issue-516/acceptance_checklist.md, .tiny-swarm/evidence/issue-516/completion_audit.md, .tiny-swarm/evidence/issue-516/implementation_summary.md, .tiny-swarm/evidence/issue-516/changed_files.md, .tiny-swarm/evidence/issue-516/remaining_risks.md]
affected_modules: []
affected_contracts: []
dependencies: [S516-02]
parallel_group: serial-03
file_locks: [.tiny-swarm/evidence/issue-516/requirement_matrix.md, .tiny-swarm/evidence/issue-516/acceptance_checklist.md, .tiny-swarm/evidence/issue-516/completion_audit.md, .tiny-swarm/evidence/issue-516/implementation_summary.md, .tiny-swarm/evidence/issue-516/changed_files.md, .tiny-swarm/evidence/issue-516/remaining_risks.md]
contract_locks: []
architecture_locks: []
quality_gates:
  targeted: ["git diff --check"]
  required: ["Issue Completion Auditor decision and exact-candidate handoff"]
documentation:
  arc42: []
  adr: []
stop_conditions: [Open or unverified requirement blocks DONE, Unredacted evidence, Candidate mismatch]
```

Review every requirement and check existence and consistency of all evidence
files. Record the decision and open items even if a live prerequisite blocks
completion. Handoff links R516-H to #517. The release review observes exact
candidate CI and Sonar when applicable and decides Go/No-Go. Any successor
candidate needs its own required qualification.

## Parallel Execution

Slice order is S516-01 → S516-02 → S516-03. No concurrent live writers.
The native fixture, protected evidence directory and its shared matrix are
serialized resources. Coordinate other qualification workflows using the
same host before mutation. #517 may read the status while #516 is open.
Keep this workflow on its dedicated branch. Use an isolated execution worktree
with a verified candidate checkout outside the authoring tree as needed.
Consolidate evidence in dependency order.

## Automatic Work Distribution Policy

At `workflow execute`, analyze every slice for safe decomposition with S3/S3D.
Use real subagents where supported and document explicit role review when
unavailable. Senior Python Automation Developer owns backend or adapter
assessment and console skills own terminal UI assessment when applicable.
Senior Tester covers tests and quality. Senior DevOps covers runtime, Senior
Documentation Engineer covers documentation, Senior System Architect covers
architecture, and Senior Security Sandbox Engineer covers security. Record
`.codex/evidence/slice-<number>-distribution.md` before implementation
and `.codex/evidence/slice-<number>-consolidation.md` for completed slices.
Codex owns final integration and evidence. Serialize overlapping files,
unclear architecture or secret handling, contradictory requirements, ordered
migrations or schemas, generated conflicts, weakened safety guards and any
work Three Amigos judges unsafe to parallelize.

## Git Worktree Execution Rule

Use isolated worktrees and `<workflow-branch>-slice-<number>-<stream>`
branches for authorized parallel streams only after S3D proves disjoint locks.
No such live stream is eligible here. Verify active workflow branch and
frozen product checkout independently before using the shipped entry points.

## Issue Completion Discipline

- Requirement matrix path is [requirement-matrix.md](requirement-matrix.md).
- Required evidence path is `.tiny-swarm/evidence/issue-516/` with
  `requirement_matrix.md`, `implementation_summary.md`, `changed_files.md`,
  `test_results.md`, `remaining_risks.md` and `acceptance_checklist.md`.
- The Requirement Lead reviews completeness, the System Architect Reviewer
  checks scope and fixture boundaries, and the Test/Evidence Reviewer checks
  traceability, logins, candidate identity and consented verification.
- Issue Completion Auditor independently reviews the collected evidence.
  Open or unverified requirements force INCOMPLETE, BLOCKED or FAILED.

## Quality and handoff

Authoring uses `git diff --check` plus static metadata, link and hash checks.
No product source changes are in scope. Authorized product verification
follows QUALITY.md from the admitted host and checkout. Live Browser/API and
installation are APPLICABLE_LIVE. Exact-candidate CI/Sonar handoff is
APPLICABLE_EXTERNAL for #517. The workflow branch publication is authoring
only. To start the execution preflight, select this branch and use
`workflow execute`. Capture and classify blockers before retrying and
escalate uncertainty to the responsible reviewer.
