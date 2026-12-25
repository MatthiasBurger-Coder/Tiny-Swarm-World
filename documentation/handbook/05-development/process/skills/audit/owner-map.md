# Owner Map

## Status

```text
CURRENT_WITH_ISSUE_COMPLETION_GATES
```

| Concept | Owner | Review And Escalation |
| --- | --- | --- |
| Organigramm Maintainer | Senior Documentation Engineer | Skill Registry Conflict Auditor, Senior Workflow Architect, Senior System Architect when hierarchy changes affect architecture governance. |
| Process Governance Maintainer | Senior Workflow Architect | Senior Requirement Engineer for drift, Senior Tester for quality authority, Engineering Governance skill for consistency. |
| Issue Completion Discipline | Senior Requirement Engineer | Use `issue-completion-auditor` for final PASS/INCOMPLETE/BLOCKED/REJECTED decisions; Senior System Architect reviews architecture fit, Senior Tester reviews test and evidence coverage. |
| Epic Creation And Native Sub-Issues | Senior Requirement Engineer | Mandatory `github-sub-issues` skill for every Epic creation; verify native parent relationships during GitHub publication and report permission or parent conflicts. |
| Root Architect | Senior System Architect | Escalate to requirement, security, DevOps, data, contract, release or quality owners when those concerns are primary. |
| Typed Error Router | Workflow Executor / Senior Workflow Architect | Senior Execution Orchestrator owns lock-conflict routing; Senior Tester and Quality Gate Orchestrator own quality failure classification. |
| Service Boundary Governance | Senior System Architect | Use `service-decomposition-bounded-context`, `microservice-runtime-readiness-expert`, `microservice-migration-safety-gate`, and `contract-governance-expert` by concern. |
| Audit Evidence Governance | Senior Documentation Engineer | Use `audit-evidence-manager`; escalate quality evidence to `qms-light-governance-expert` and traceability to `traceability-engineer`. |
| QMS-Light Governance | Senior Tester | Use `qms-light-governance-expert`; escalate release readiness to `release-baseline-governance-expert`. |
| ISMS-Light Governance | Security Owner | Use `isms-light-security-governance-expert`; escalate ASVS and supply-chain concerns to the matching security skills. |
| Live Evidence Governance | Senior DevOps Engineer | Use `live-evidence-validation-expert`; escalate release claims to `release-baseline-governance-expert`. |
| Branch And CI Governance | Senior DevOps Engineer | Use `branch-ci-governance-expert`; escalate quality failures to Quality Gate Orchestrator. |
| Release Baseline Governance | Root Architect | Use `release-baseline-governance-expert`; require quality, security, documentation, traceability and live-evidence owners when applicable. |
| Documentation Audience Governance | Senior Documentation Engineer | Use `documentation-audience-architect`; escalate architecture documentation to arc42 governance. |

## Engineering workflow

Each row names one accountable owner. The linked rule defines review,
permissions and evidence. Follow the [routing hierarchy](organigramm.md#primary-routing)
for escalation.

| Rule | Owner | Implementation |
| --- | --- | --- |
| [Workflow start](../../shared-capabilities.md#workflow-start) | Senior Workflow Architect | [resolver.py](../../../../../../.agents/capabilities/resolver.py) |
| [Review selection](../../shared-capabilities.md#review-selection) | Senior Requirement Engineer | [review.py](../../../../../../.agents/orchestrator/review.py) |
| [Trace](../../issue-completion-discipline.md#cross-platform-trace) | Senior Requirement Engineer | [trace_matrix.py](../../../../../../.agents/orchestrator/trace_matrix.py) |
| [Stage decisions](../../verification-state-policy.md#stage-decisions) | Senior Tester | [verification.py](../../../../../../.agents/orchestrator/verification.py) |
| [Test profile](../../verification-state-policy.md#test-profile) | Senior DevOps Engineer | [targets.py](../../../../../../.agents/orchestrator/targets.py) |
| [Cross-platform impact](../../verification-state-policy.md#cross-platform-impact) | Senior Tester | [impact.py](../../../../../../.agents/orchestrator/impact.py) |
| [Native Linux execution](../../verification-state-policy.md#native-linux-execution) | Senior DevOps Engineer | [native_linux.py](../../../../../../.agents/orchestrator/native_linux.py) |
| [Native Windows execution](../../verification-state-policy.md#native-windows-execution) | Senior DevOps Engineer | [native_windows.py](../../../../../../.agents/orchestrator/native_windows.py) |
| [WSL2 guest execution](../../verification-state-policy.md#wsl2-guest-execution) | Senior DevOps Engineer | [wsl_guest.py](../../../../../../.agents/orchestrator/wsl_guest.py) |
| [Coordinated runs](../../verification-state-policy.md#coordinated-runs) | Senior Swarm Orchestrator | [coordinator.py](../../../../../../.agents/orchestrator/coordinator.py) |
| [Evidence aggregation](../../verification-state-policy.md#evidence-aggregation) | Senior Tester | [verdicts.py](../../../../../../.agents/orchestrator/verdicts.py) |
| [Failed verification recovery](../../verification-state-policy.md#failed-verification-recovery) | Senior Workflow Architect | [recovery.py](../../../../../../.agents/orchestrator/recovery.py) |
| [Git delivery reconciliation](../../verification-state-policy.md#git-delivery-reconciliation) | Senior DevOps Engineer | [delivery.py](../../../../../../.agents/orchestrator/delivery.py) |
| [Cross-platform rehearsal](../../verification-state-policy.md#cross-platform-rehearsal-613) | Senior Tester | [qualification.py](../../../../../../.agents/orchestrator/qualification.py) |

Root `AGENTS.md` and `QUALITY.md` remain authoritative when this map conflicts
with project-wide engineering or quality rules.
