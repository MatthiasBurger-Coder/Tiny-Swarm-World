# Shared workflow references

The local activation resolver still decides external eligibility. These references add no executable skill and never authorize a host, write, live check or repair. Keep the four local review roles, conditional UI review and issue-completion audit.

The reviewed consumer lock pins [ai-capabilities](https://github.com/MatthiasBurger-Coder/ai-capabilities)
by full Git commit and SHA-256 per document. The portable client is maintained
with the adopter tooling in Cognitive-Gateway and distributed as reviewed
source copies. It requires Python 3.10+ and Git for local imports. No Gateway
process, model call, credentials or background sync is required.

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
