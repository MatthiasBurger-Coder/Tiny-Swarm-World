# Shared workflow references

## Ownership and conflict resolution

Follow the [ai-capabilities ownership map](https://github.com/MatthiasBurger-Coder/ai-capabilities/blob/c46cf6db26d802087a38c2897616ab489961369f/workflows/ai-assisted-software-lifecycle/references/capability-ownership.md#ownership-map)
at the revision in the [consumer lock](../../../../.agents/capabilities/lock.json).

1. Resolve the applicable route and verify its revision and file hashes.
2. When TSW contradicts a shared method, follow ai-capabilities. Correct the
   local rule and cite the shared step that resolves the conflict.
3. Keep project decisions delegated by the ownership map, including access,
   test environments, quality gates and release authority. Escalate only
   unresolved conflicts to the responsible owner.

For example, the [RCA workflow](https://github.com/MatthiasBurger-Coder/ai-capabilities/blob/c46cf6db26d802087a38c2897616ab489961369f/workflows/rca-to-pull-request/handoff.md)
ends at PR handoff even if a local shortcut normally continues to merge.
A separate delivery request must satisfy the applicable checks and approvals.

## Activation

The local activation resolver still decides external eligibility. These references add no executable skill and never authorize a host, write, live check or repair. Keep the four local review roles, conditional UI review and issue-completion audit.

The reviewed consumer lock pins [ai-capabilities](https://github.com/MatthiasBurger-Coder/ai-capabilities)
by full Git commit and SHA-256 per document. The portable client is maintained
with the adopter tooling in Cognitive-Gateway and distributed as reviewed
source copies. It requires Python 3.10+ and Git for local imports. No Gateway
process, model call, credentials or background sync is required.

## Workflow start

[Issue #599](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/599)
uses the reviewed [consumer revision](https://github.com/MatthiasBurger-Coder/ai-capabilities/commit/c01fc2823abf70a2cbb06378f57b0131f22a0e42).
The lock remains the authority for subsequent upgrades.

| Requirement | Implementation | Native Linux evidence |
| --- | --- | --- |
| Scope | Compose lifecycle transitions, review, trace and delivery through existing routes | `test_project_profile` |
| AC-02-1 | Publish the verified revision in the worktree selection | `test_explicit_update_interruption_and_offline_rollback` moves the upstream branch and checks the old pin |
| AC-02-2 | Fail before workflow steps on integrity errors | `test_workflow_start_rejects_mismatch` checks exit, output and recovery |
| Operations | Reuse offline cache, review lock diff and restore previous lock | Activation and recovery below |
| Delivery | Bind native results and hosted checks to the candidate | Linked PR records revision, checks and live exclusions |

Run `python3 -B .agents/capabilities/resolver.py workflow-executor --offline`
for a warm cache. Use the same command with `--source ../ai-capabilities`
instead of `--offline` to populate it from a trusted checkout. The composite
route reuses the upstream documents without copying them into this repository.
Record the printed revision before the next selection replaces the active
pointer. If startup fails, stop and follow the recovery instructions below.
A stale pointer is insufficient evidence of this run.

## Review selection

[Issue #604](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/604)
connects the [local review gate](../../../../.agents/skills/three-amigos-requirement-gatekeeper/SKILL.md)
and [decision record](../../../../.agents/orchestrator/review.py).

| Requirement | Implementation | Native evidence |
| --- | --- | --- |
| AC-07-1 | One record per scoped question, including findings, objections and next owner | Shared recovery and high-risk tests |
| AC-07-2 | Keep missing perspectives and unresolved questions open | Missing input and veto tests |
| Routine reuse | Match the reviewed candidate, question, applicable contexts and evidence | Reuse and stale scope tests |
| Lifecycle | Preserve local roles and selection rules at the pinned revision | Source review and linked PR with revision, checks and live exclusions |

Resolve `review` at the locked revision before selection. Use the upstream
lifecycle R1–R6 table for the question. Preserve permissions, mandatory
guards and vetoes at R1. Route disputed incidents through R2 and diagnosis
through R3 before selecting a solution review. Unresolved causes stay with
diagnosis. Record the originating question and gate, exact candidate,
reviewed contexts, risk, source references and evidence revision together.

For R4 resolve `five-amigos` at the same pin. One cross-platform or high-risk
decision covers every affected context, even for a small change. Also mark
upstream material questions such as migrations and changed user journeys.
Use the four local Three Amigos roles for requirements, testing, Python
development and architecture. Add the key-user perspective from actual
task evidence. Label hypotheses and never invent a user response. Retain
conditional console review in either mode.

Submit the actual contributions, reasons, source or finding IDs, objections,
outstanding vetoes and next owner together. Preserve unanswered questions
and return missing input to its owner. For routine R5 decisions reuse an
equivalent complete local record only when scope, revision, owner and
evidence still match. Update the evidence revision for changed assumptions,
permissions or objections. Reopen stale findings. At R6 return the single
record to the originating gate for its independent decision. Record the
owner decision and supporting evidence there. A completed review alone
cannot authorize delivery.

## Select only the current decision

Run from the project root. `.agents/capabilities/routes.json` maps the existing
entry names to routes and explicit required dependencies. Combine related
routes in one invocation. Unselected Markdown links are optional references,
resolved relative to their original path at the printed revision. A route
is never permission to execute commands in a document.

```sh
python3 -B .agents/capabilities/resolver.py --list
python3 -B .agents/capabilities/resolver.py three-amigos-requirement-gatekeeper --source ../ai-capabilities
python3 -B .agents/capabilities/resolver.py review --offline
python3 -B .agents/capabilities/resolver.py --active
```

| Local decision | Load when applicable |
| --- | --- |
| Unknown report, defect or proposed change | intake, defect, feature |
| Requirements, issue detail or examples | requirements, issue, specification |
| Review and escalation | review, five-amigos only after local selection |
| Diagnostic handoff | diagnosis with --read-only, which includes defect assessment |
| Coverage or changed evidence | verification, trace |
| Design, work selection or process record | architecture, planning, transitions, documentation |
| Resource constraints or verified feedback | budget, learning |
| Branch, commit, PR, release or cleanup decision | start, commit, finish, release, cleanup respectively |
| Migration or rollback decision | adoption |

Without a flag, cached objects are verified and missing documents are read
from the exact commit in a sibling ai-capabilities checkout. Supply --source
for a different trusted clone. With explicit network permission, --online
retrieves missing public files over HTTPS from that same immutable revision.
No task text is transmitted. --offline accepts verified cache hits only.
For a read-only investigation, use --read-only and a trusted source or an
already warm cache. No shared check substitutes for consumer verification.

## Activation and recovery

The cache defaults to ~/.cache/ai-capabilities. Set AI_CAPABILITIES_CACHE
to an operator-controlled private directory outside the checkout to isolate
it. Each worktree has one active selection. Output is returned only after
the full requested set verifies. The last successful atomic publication
wins. --active rechecks the saved scope against the current lock, then
rechecks every cached digest. Missing or corrupt content stops that lookup.
Keep the existing selection, investigate the source, then verify using a
fresh private cache. Never silently substitute an older revision.

For an authorized upgrade in a clean task branch, review the upstream change,
verify the full commit ID and run the following with a trusted clone.

```sh
python3 -B .agents/capabilities/resolver.py --pin "$REVIEWED_SHA" --source ../ai-capabilities
git diff -- .agents/capabilities/lock.json
python3 -B .agents/capabilities/test_resolver.py
python3 -B .agents/capabilities/resolver.py review diagnosis --source ../ai-capabilities
python3 -B .agents/capabilities/resolver.py review diagnosis --offline
```

The pin command changes the proposed lock only. Verify affected routes and
local approvals before merging. For rollback restore the previously reviewed
lock and matching routing/client files through the normal PR process, select
the old routes offline and verify --active. If the old objects are absent,
use the approved source at its old commit. Reverting the onboarding change
restores the original local-only entries. Never delete unrelated local skills.

## Principal coding guard pilot

Select the pcg route through the existing quality-gate skill's verification
process. Run python3 -B .agents/capabilities/resolver.py pcg --source
../ai-capabilities before use. This resolves the pinned skill and templates
as data. Keep the local registry and product quality gates active.

Use a clean Linux checkout of the locked source in PCG_ROOT, the consumer
commit in PCG_TARGET and Gitleaks 8.30.1 on PATH. From the approved binding
checkout run make guard. Only the explicitly selected template profile is
supported. It checks the source, the candidate lock and its pcg.json entry.
The inert acceptance marker exercises the scanner without a credential.
Run changes to the lock through separate review and re-pin the trusted
binding and caller together. Restore both previous pins on failure.
A successful template report cannot qualify application code or permit merge.

## PCG execution proof

The default-branch workflow pcg-proof.yml observes completed pull request
runs of Principal coding guard. It runs only the verifier from the trusted
default branch. It reads GitHub metadata without fetching candidate code,
artifacts or caches. Its only write permission is commit statuses.

Require both the existing template check and PCG / verified execution for
main. The second status binds the caller, reviewed workflow reference,
current attempt, open PR head and successful evaluation step.
A skipped job blocks approval. Missing evidence, including absent triggers,
leaves the additional requirement unsatisfied on a new head. Check the
original run and verifier before retrying. Rerun the whole original workflow
after transient API errors. A stale completion cannot approve another head.

Treat the caller, verifier and its trigger as protected policy. Changes to
these files require a separately authorized policy rotation. Plan that
rotation with the repository owner before changing the pins. Keep the
original requirement active during a rollback. A repository administrator
can remove the separate proof requirement before reverting the verifier.
This check assumes trusted status writers. It cannot authenticate an
independent issuer when other writers share the same GitHub app identity.

Run python3 -B .github/test_pcg_proof.py from the repository root for
isolated metadata cases. Verify hosted enforcement separately on a disposable
PR using a different approved workflow revision, a skipped job, then the
original caller. Never merge those test revisions.
