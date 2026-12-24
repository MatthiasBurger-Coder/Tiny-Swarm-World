# Governance conflict register for [#598](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/598)

## Requirement matrix

| ID | Requirement | Type | Implementation in this register | Review evidence |
| --- | --- | --- | --- | --- |
| S1 | Trace root rules, commands, workflow prompts, skills and policy | Scope | Source comparison A–F | Source review |
| S2 | Separate #377, #565 and #319 | Ownership | Handoffs | Boundary review |
| AC-01-1 | List competing sources, owner and proposed resolution | EARS | A–F | Scenario 1 |
| AC-01-2 | Flag unknown owners before migration | EARS | Hold U1 | Scenario 2 |
| E1 | Link scope, reused rules and remaining decisions | Evidence | Register and handoffs | Revision below and linked PR |
| E2 | Record both scenarios, environments and live omissions | Evidence | Review record | Scenario 1 and 2 |
| E3 | Apply #597 gates and preserve outstanding requirements | Delivery | Stage boundary | PR checks and independent review |

## Source comparison

Baseline [af981e22](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/tree/af981e22353f15f97613c26d060ec7429a292af9).
Paths start at the repository root. Decisions below are proposals for
[#597](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/597).
Existing rules remain in force. Role assignments follow
[the owner map](../../05-development/process/skills/audit/owner-map.md)
and [AGENTS.md](../../../../AGENTS.md).

| Rule | Sources and overlap | Decision owner | Proposed resolution |
| --- | --- | --- | --- |
| A. Execution host | `AGENTS.md` Operating Assumptions and `QUALITY.md` Runtime require native Linux. `.agents/skills/quality-gate/SKILL.md` steps 5–6 and `.agents/skills/git-commit-preparation/SKILL.md` Command Execution Environment direct Windows users to WSL. | Senior System Architect for platform boundaries, Senior Tester for gate execution | #600–#602 separate the shell invoking Git or SSH from the enrolled gate destination. Block when Linux identity fails. Record Windows and guest results separately. |
| B. Gate trigger | `commit_push.md` Phase 2 requests quality before commit work for `cc`. `AGENTS.md` Testing and `QUALITY.md` Full Local Quality Gate limit timing. Documentation And Governance Checks permits a recorded narrower check. | Senior Tester for applicability, Senior Workflow Architect for command dispatch | #601 classify the event and files first. Require PR preparation or explicit verification authority. Keep the documentation exception visible. |
| C. Live evidence | [Verification policy](../../05-development/process/verification-state-policy.md) separates applicability, consent and results. `QUALITY.md` External Systems and `AGENTS.md` External System Safety restrict mutation. | Senior Tester classifies, operator authorizes each live scope | #601 and #603 carry both decisions forward. Missing mandatory evidence blocks delivery even after local success. |
| D. Review roles | `.agents/prompts/workflow-create.md` uses Three Amigos. `AGENTS.md` Pinned shared workflow references preserves four local roles, conditional UI and completion audit. [Issue discipline](../../05-development/process/issue-completion-discipline.md) separates implementation and audit. | Senior Workflow Architect with Senior Requirement Engineer | #604 map responsibilities before adopting Five Amigos. Preserve independent review and conditional UI coverage. |
| E. Publication | `.agents/prompts/workflow-create.md` steps 20–21 limit authoring to branch publication. `.agents/prompts/workflow-execute.md` steps 29–30 and `.agents/skills/workflow-executor/SKILL.md` govern slice delivery. `AGENTS.md` Workflow Execution Rules and `.agents/skills/git-commit-preparation/SKILL.md` phases 11–13 distinguish checkpoint, push and push auto. | Senior Workflow Architect for routing, Git commit operator for authorized effects | #612 bind each effect to task, head and authorization. A checkpoint grants no merge or cleanup rights. Verify merge before closure and deletion. |
| F. Shared guidance | `AGENTS.md` Pinned shared workflow references and [shared capabilities](../../05-development/process/shared-capabilities.md) constrain `.agents/capabilities/lock.json` and resolver output. | Senior Workflow Architect for activation, Senior Documentation Engineer for registry | #599 reuse the reviewed pin and local resolver. #614 reconcile the registry. Shared text cannot grant execution authority. |

## Routing follow-up for [#600](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/600)

| Requirement | Source or implementation | Review method |
| --- | --- | --- |
| Preserve lead architect, language, hexagonal and Incus safeguards | Root instructions | Compare project, governance, architecture, Python and safety sections |
| Scope POSIX guidance and reference policy | Operating Assumptions and Testing | Trace the orchestrator and quality skill to root policy |
| AC-03-1 | Windows host route | Select a context for a PowerShell wrapper |
| AC-03-2 | Native Linux route | Offer only a WSL2 guest |
| Delivery evidence | Linked PR | Check revision, environments, omissions and required gates |

Manual routing review against base `438a9839` and the linked #600 change,
using the Windows workstation and WSL for source inspection:

- AC-03-1 passed. Following [the router](../../../../.agents/orchestrator/routing-rules.md#target-selection)
  for a change to `modules/tsw_windows_wsl/checkpoint.ps1` selects native
  Windows PowerShell. A guest shell cannot validate host behavior.
- AC-03-2 passed. Following [the quality skill](../../../../.agents/skills/quality-gate/SKILL.md)
  with only a guest available reaches [the native prerequisite](../../../../AGENTS.md#execution-context).
  Native verification stays blocked.
- The lead architect, English code convention, hexagonal dependencies and
  Incus consent boundary remain unchanged. The Git shell remains separate
  from verification targets. No live installation or guest reset was run.

## Migration holds

**U1 — UNRESOLVED / REVIEW BEFORE MIGRATION.** The scenario supplies a
pre-commit rule without an owner or source. No binding to a repository hook
was supplied. Keep the decision owner unassigned. Route intake to the Senior
Workflow Architect for source, trigger and explicit owner confirmation before
#601 imports any such rule. B describes the existing command and does not
assign ownership of the hypothetical hook.

## Handoffs

- [#377](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/377) owns Host Fabric. Reuse its identity and transport contracts where available. #602 owns engineering route selection and any missing narrow port.
- [#565](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/565) owns WSL product work. #577 owns regression gaps, #579 independent acceptance and #580 support. #607 and #608 must distinguish host and guest evidence.
- [#319](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/319) owns cross-profile release qualification under #251. #550 retains native Classic readiness. Engineering results alone cannot close those decisions.

## Review record

Manual source review at the baseline above, Windows workstation with WSL
for repository access. This change only adds the register and catalogue link.

1. **AC-01-1, source review passed.** Compared the Windows fallback in both
   skills with the native runtime and enrollment rules. Row A identifies
   both paths, the decision roles and the proposed treatment of a failed
   Linux route. A WSL-only result cannot satisfy the native gate.
2. **AC-01-2, negative example passed.** Applied the unowned pre-commit
   example. U1 remains visible with no assigned decision owner and a review
   condition. The named intake role cannot approve migration by default.

**Stage boundary.** Use the native documentation check and independent PR
review for this audit. The PR records the candidate and hosted checks.
No runtime or gate policy changes. Live Linux installation, Windows reset
and guest qualification were not run. The cross-machine demonstration
remains with #613. Keep delivery open until required checks are verified.
