# Three Amigos planning decision

Requested scope is the remaining Native Linux acceptance of #516 and durable test-host identification. This is workflow authoring under FULL_PATH because test-host selection changes agent governance. The Classic Beta scope in #513 and the frozen candidate in #514 remain authoritative. The closed #440 workflow is historical and remains in Git at the authoring baseline. Confidence for the bounded plan is 95%. Decision **READY_FOR_WORKFLOW**. Live execution remains contingent on the relevant prerequisites.

| Review role | Finding |
| --- | --- |
| Senior Requirement Engineer | Keep the independent human acceptance criterion. Retain adequate RC-6.3 upgrade and recovery evidence. #517 owns release approval. |
| Senior System Architect | Pin machine identity outside Git and revalidate every session. Strict SSH is the remote route. Admission of the host and qualification of a clean fixture are independent. The arc42 constraints, quality requirements and native lifecycle ADR cover the existing boundary. |
| Senior Python Automation Developer | Host selection belongs in agent operating instructions. The reproduced inventory limit belongs with the Incus adapter owner. A later repair must retain bounded output, complete ownership verification and fail-closed behavior. |
| Senior Tester | Review retained exact-candidate files and rerun deficient cases only. Human setup must record all interventions and verify required functions and credentials with trusted TLS. |

## Options considered

| Option | Assessment |
| --- | --- |
| Replace the hardcoded IP | Restores routing until the next address change. The address provides no durable identity. |
| Require SSH on every run | Pinned SSH works off-host. Local sessions incur an unnecessary network dependency. |
| Enroll local identity and keep pinned SSH for remote sessions | Selected. Persists across sessions, preserves target verification and supports execution on the host regardless of address. Enrollment needs operator designation and host-specific evidence. |
| Use a separate clean native fixture | Preferred for BETA-02. Preserves the current installation. A verified pre-install restore point on the designated host is also viable, subject to specific operator consent for restoration. |
| Accept the agent replay or current installation | Useful technical evidence. Neither covers the fresh, independent human criterion. |
| Raise the inventory cap or remove archives | Changes candidate behavior or fixture state. Record the defect with the responsible owner. If a successor is selected, qualify its exact revision. |

Dependency review found one serial path with no cycles. A clean fixture, a human operator and live consent are execution prerequisites. Backend, frontend and product architecture changes are outside this workflow. Native Linux, Incus/LXC and Docker Swarm boundaries remain applicable.
