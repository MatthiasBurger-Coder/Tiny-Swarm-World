# Skill Registry

## Status

```text
CURRENT_WITH_VALIDATED_DISCOVERY_AND_ISSUE_COMPLETION_GATES
```

This is the canonical Tiny Swarm World skill registry path. Repository files
remain the source of truth; this registry is an audit and navigation artifact.

## Authority

- Root engineering authority: `AGENTS.md`.
- Quality authority: `QUALITY.md`.
- Issue completion authority:
  `documentation/handbook/05-development/process/issue-completion-discipline.md`.
- Project-specific skills: `.agents/skills/<skill-name>/SKILL.md`.
- Reusable Codex skills: `.codex/skills/<skill-name>/SKILL.md`.
- Owner map: `documentation/handbook/05-development/process/skills/audit/owner-map.md`.
- Organigramm: `documentation/handbook/05-development/process/skills/audit/organigramm.md`.

## Cross-platform workflow

| #614 requirement | Source | Verification |
| --- | --- | --- |
| AC-17-1 | Prompts, quality gate skill, owner map, organigramm and handbook catalogue | Follow the native Windows route to its policy, owner and adapter |
| AC-17-2 | Documentation audit | Reject a stale Linux-only prompt or a broken destination with its path |
| Pin and scope | Consumer lock and #613 rehearsal | Compare revision and separate engineering evidence from product acceptance |
| Engineering guide | [TSW wiki](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/wiki) | Check the published links against the repository and shared guide |

Use the [rule and implementation index](owner-map.md#engineering-workflow)
and [review routing](organigramm.md#engineering-workflow). The reviewed
[reference revision](https://github.com/MatthiasBurger-Coder/ai-capabilities/commit/c01fc2823abf70a2cbb06378f57b0131f22a0e42)
is pinned by the [consumer lock](../../../../../../.agents/capabilities/lock.json).
The [rehearsal](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/pull/643)
verified a blocked guest probe and fresh three-context recovery. Windows
deployment, restart and support decisions remain with #579 and #580.
Classic operational readiness stays with #550.

Run `python3 -B .agents/orchestrator/documentation_audit.py` from the
repository root to check the workflow routes. Verify external wiki links
separately. A reported path blocks sign-off until corrected.

## Current Registry Decision

- Required Tiny Swarm World project skills use the discoverable
  `.agents/skills/<skill-name>/SKILL.md` format.
- Grouped `.md` files under category directories are non-authoritative unless a
  later workflow changes local skill discovery.
- `.codex` skills remain reusable fallback or portable team assets, not the
  place for project-specific Tiny Swarm World policy.
- The removed `microservice-senior-expert` route is replaced by Senior System
  Architect plus `service-decomposition-bounded-context`,
  `microservice-runtime-readiness-expert`,
  `microservice-migration-safety-gate`, and `contract-governance-expert`.

## Current Counts

- Project-specific discoverable skills: 136.
- Project skill entrypoints with valid name and description frontmatter: 136.
- Reusable `.codex` skills: 6.
- Canonical required Tiny Swarm World skills: 49.
- Removed stale microservice-specific artifacts: 4.

## Skills Imported From Neighboring Repositories

| Skill | Source repository | Use in Tiny Swarm World |
| --- | --- | --- |
| [`source-code-responsibility`](../../../../../../.agents/skills/source-code-responsibility/SKILL.md) | `forensic_analytics` | Python responsibility and refactoring review alongside the relevant implementation skill. |
| [`root-cause-analysis`](../../../../../../.agents/skills/root-cause-analysis/SKILL.md) | `Cognitive-Gateway` | Read-only incident diagnosis with evidence and falsification criteria. |
| [`rca-three-amigos-resolution`](../../../../../../.agents/skills/rca-three-amigos-resolution/SKILL.md) | `Cognitive-Gateway` | Incident repair selection and verification using RCA evidence and the TSW readiness and issue-completion rules. |

## Epic Creation

`github-sub-issues` is mandatory for every Epic creation and is owned by the
Senior Requirement Engineer. Its discoverable entrypoint is
[`.agents/skills/github-sub-issues/SKILL.md`](../../../../../../.agents/skills/github-sub-issues/SKILL.md).
It complements `requirement-engineering`: local drafts record planned children
and pending native verification; requested GitHub publication requires duplicate
checks, individually validated database IDs, sequential linking and API evidence
from both parent and children, including the parent's expected total. Text
checklists do not establish native relationships. Permission failures or parent
conflicts must be reported. The skill does not itself authorize publication.

## Audit-Derived Governance Skills

These skills were added for audit remediation workflows #121 through #130 and
local completion-discipline hardening. No existing skill was removed or
renamed; the new skills narrow ownership for issue completion, audit evidence,
QMS-light, ISMS-light, traceability, live evidence, ASVS mapping, supply chain
security, branch/CI governance, documentation audiences, and release baselines.

| Skill | Group | Owner Role | Primary Paths | Related Issues |
| --- | --- | --- | --- | --- |
| `issue-completion-auditor` | Governance and quality | Senior Requirement Engineer | `.agents/skills/issue-completion-auditor/SKILL.md`, `documentation/handbook/05-development/process/issue-completion-discipline.md`, `.tiny-swarm/evidence/` | local governance hardening |
| `audit-evidence-manager` | Audit and quality | Senior Documentation Engineer | `documentation/handbook/06-quality-security/audit/` | #121 |
| `qms-light-governance-expert` | Audit and quality | Senior Tester | `documentation/handbook/06-quality-security/qms/`, `QUALITY.md`, `AGENTS.md` | #122 |
| `traceability-engineer` | Audit and quality | Senior Requirement Engineer | `documentation/handbook/07-evidence-release/traceability/` | #124 |
| `isms-light-security-governance-expert` | Security | Security Owner | `documentation/handbook/06-quality-security/security/` | #123 |
| `owasp-asvs-local-infrastructure-expert` | Security | Security Owner | `documentation/handbook/06-quality-security/security/owasp-asvs-mapping.md`, `documentation/handbook/06-quality-security/security/admin-surface-rbac.md`, `documentation/handbook/06-quality-security/security/service-access-threat-model.md` | #126 |
| `supply-chain-security-expert` | Security | Security Owner | `documentation/handbook/06-quality-security/security/supply-chain-security.md`, `documentation/handbook/06-quality-security/security/sbom-policy.md`, `documentation/handbook/06-quality-security/security/dependency-scan-policy.md`, `documentation/handbook/06-quality-security/security/container-image-scan-policy.md`, `modules/tsw_core/tools/linux/security_gate.py` | #127 |
| `live-evidence-validation-expert` | Operations, CI, and release governance | Senior DevOps Engineer | `documentation/handbook/07-evidence-release/evidence/`, `documentation/handbook/04-operations/system/live-operation-surfaces.adoc` | #125 |
| `branch-ci-governance-expert` | Operations, CI, and release governance | Senior DevOps Engineer | `documentation/handbook/06-quality-security/governance/branch-protection.md`, `documentation/handbook/06-quality-security/governance/ci-quality-gates.md`, `documentation/handbook/06-quality-security/governance/pr-review-policy.md` | #128 |
| `release-baseline-governance-expert` | Operations, CI, and release governance | Root Architect | `documentation/handbook/07-evidence-release/release/`, `pyproject.toml`, `README.md` | #130 |
| `documentation-audience-architect` | Documentation governance | Senior Documentation Engineer | `documentation/manuals/`, `README.md`, `documentation/README.adoc`, `documentation/handbook/03-user-guide/user_guide/` | #129 |

Conflict decision: no equivalent project skill with the same narrow ownership
was found in the current registry. Existing broader skills remain escalation and
collaboration partners.

Routing validation: workflow authoring uses Requirement, System Architecture,
Python Automation, and Test as mandatory review roles. Console/status UI review
is conditional on terminal UX impact. Browser React, forensic analysis storage,
Joern, and Code Property Graph routing remain outside the project unless a later
explicit workflow changes the root project scope.

## Verification

Refresh this registry after `.agents/**`, `.codex/**`, `AGENTS.md`,
`QUALITY.md`, `documentation/handbook/05-development/workflow/**`, `documentation/handbook/05-development/process/skills/audit/**` or
process documentation changes.
