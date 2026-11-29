# #516 context pack

Version 1.0 on `feature/workflow-issue516-native-20261129`. Workflow authoring
followed FULL_PATH. Execution follows S516-01 → S516-02 → S516-03.
See [workflow](workflow.md), [Three Amigos](authoring-review.md),
[requirements](requirement-matrix.md) and [prerequisites](prerequisite-ledger.md).

Authoritative inputs include root AGENTS.md, QUALITY.md, the verification-state
and issue completion policies, routing rules, and native arc42/ADR references
listed in [context-pack.json](context-pack.json). Reopen authoritative documents
if their hashes change. The candidate is official Git tag 0.6.3. Scenario
fixtures, protected evidence and human operator admission remain separate from
source and host verification. Scope excludes product, CI and deployment design
changes. Role ownership and quality gates are in the slice metadata.
