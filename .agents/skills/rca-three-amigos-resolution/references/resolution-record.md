# Resolution record

Use one linked Markdown record per incident and authorized repair scope. Keep
stable IDs for options, claims, acceptance criteria, and checks. Reuse RCA
evidence and hypothesis IDs and retain locators for the source records.

## Scoring and decision

Score each eligible option on a 0–5 scale. A 0 means the option fails the
criterion, 3 meets it, and 5 strongly meets it. Higher is better for every
criterion, including implementation effort, where lower effort scores higher.
Attach a short rationale and source or claim ID for each rating. Mark
unresolved ratings as unknown. Do not rank incomplete scorecards.

| Criterion | Weight |
| --- | ---: |
| Sustainable elimination of the cause | 30% |
| Architecture fit | 20% |
| Regression prevention | 15% |
| Maintainability | 15% |
| Testability | 10% |
| Implementation effort | 5% |
| Reversibility | 5% |

For each role, sum `weight × rating / 5` to obtain a score out of 100. Compare
options by the arithmetic mean of their three role scores and retain the
individual scores and objections. The higher score supports ranking. Approval
still requires the causal eligibility check and explicit agreement. Record an
evidence-backed rationale if the group selects a lower-ranked eligible option.
A tie with no agreement follows the same escalation path as other disagreements.

Apply the causal veto before ranking. An eligible option names every causal
edge it must interrupt or invariant it must restore, links to the RCA evidence,
and states what observation would falsify that claim. Mark symptom-only
options `REJECTED` as resolution candidates and record any value as temporary
mitigation separately. Mark options with an unresolved causal claim
`NEEDS_EVIDENCE`.

## Record contents

| Section | Required contents |
| --- | --- |
| Incident and baseline | Incident ID, scope, expected and observed behavior, triggering conditions, environment, source revision or artifact, RCA outcome, confirmed causal mechanism and evidence locators. |
| Discovery and review | Three role assignments and actual review mode, initial proposals, eligibility and rationale per option, per-role ratings and scores, challenges and responses by ID, outstanding objections. |
| Solution decision | Selected option and reasons, rejected alternatives and reasons, explicit role decisions, readiness, approved scope, ordered implementation and rollback plan. If escalated, give the named owner or decision authority, precise decision needed, and supporting evidence. |
| Acceptance and regression | Criterion and check IDs, affected causal edge or contract, baseline observation or check, expected repaired result, command or measurement, environment and required evidence level. |
| Execution and verification | Delivered candidate identity, actual commands or measurements, observed results and artifact locators, scope and substitutions, completion review, failures and subsequent decisions. Mark unexecuted checks `NOT_RUN` or `BLOCKED`. |
| Closure and reuse | Each gate's status and supporting record section, final disposition, search terms or affected component, and applicability limits for future incidents. |

Record scope and revision changes when they occur. During repairs preserve the
prior decision and failed verification instead of overwriting their history.
Use dispositions `BLOCKED`, `ESCALATED`, `READY_FOR_IMPLEMENTATION`,
`AWAITING_VERIFICATION`, `VERIFIED_AWAITING_RECORD`, or `CLOSED` for the
overall run. Use `VERIFIED_AWAITING_RECORD` when only durable documentation
is pending. A planning-only assignment can reach `READY_FOR_IMPLEMENTATION`
while execution awaits scope authorization.

## Persistence

Use the repository's authorized incident or decision store when it can retain
the complete record. For issue-driven TSW work, link it from the evidence package
under `.tiny-swarm/evidence/<workflow-or-issue-id>/` and keep any repository
record within the workflow’s allowed files. Use a filesystem-safe incident
identifier with a scope suffix when needed. Verify
the incident and scope before updating an existing file. When the authorized
store is available, persist at the decision or escalation and update after
verification. Re-read the saved record and resolve its required evidence
references before passing Gate 7. If durable storage is unavailable or
outside the authorized scope, preserve the decision in the authorized working
record before any production edits and keep Gate 7 open until it can be saved.

Keep the record redacted. Link to protected evidence without copying secrets,
personal data, or sensitive payloads. Treat historical records as evidence for
their original incident and revision. Before reuse, validate the causal
mechanism, environment, and applicability limits for the new incident.
