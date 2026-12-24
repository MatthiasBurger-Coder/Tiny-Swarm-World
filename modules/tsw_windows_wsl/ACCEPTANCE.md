# Windows acceptance for #579

This opt-in runner changes an isolated lab and signs out and reboots the current user.
Never run it on a workstation or a privileged runner processing untrusted changes.
Use the reviewed #580 guide, a clean Git checkout, Python 3.12+, PowerShell 7.3+,
Playwright with Chromium, curl, the approved Ubuntu image and two independent
Windows 11 lab profiles. Keep secrets in the operator's protected environment.
Install no credentials in tasks or command lines.

## Lab contract

Place a reviewed copy of lab.ps1 and fixtures.ps1 in a private directory outside
Git beside plan.json and the bundled site.ps1. Protect all files from other
users. Use a separate directory for each run. The controller does not provision
Windows credentials, invent release pairs or select a destructive fault target.

Plan fields (JSON):

- profile is clean or existing. host is the SHA-256 of the UTF-8 MachineGuid
  with no trailing newline. candidate, source and guide are full Git SHAs.
- user is tswoperator. repository is the guest checkout under its home.
  image is the approved local Ubuntu image path. image_sha256, lab_sha256,
  hooks_sha256 and site_sha256 pin the image, lab.ps1, fixtures.ps1 and site.ps1.
- services lists exact Swarm service names. replicas is the desired total.
  versions and recovery are nonsecret environment and recovery metadata.
  routes maps service labels under tsw.local to expected HTTP status numbers.
- sites lists login definitions with name, path, user, password, submit, signed_in,
  user_env and password_env. Use CSS selectors for the four UI fields and
  environment variable names for the last two. Only same-origin traffic is allowed.
- apis lists protected stable data markers with name, path, header, env and sha256.
  The unauthenticated GET must return 401 or 403. The authenticated body must
  match the approved digest. Supply the entire header value via the named variable.

Set suite to the absolute path of the approved #577 PowerShell scenario entry
and suite_sha256 to its digest. The lab must provide this site-specific entry.
It receives -Step, -RunId, -Plan and -Result and must write a new, sanitized
JSON object at Result with run, step, candidate, profile, kind (windows-live)
and a facts object, then exit zero. The bridge rejects a stale or unrelated
result. During act-conflict the bridge already holds loopback port 443.
Exercise safe refusal and return refused=true only after observing it.
The bridge releases the listener even on failure. Never simulate lab facts.

The site adapter accepts -Step, -RunId and -Plan. It returns one PowerShell
hashtable. It is the boundary for the enrolled host's fixture manager. Never
fill missing observations with defaults. The runner stops if this adapter is absent.

| Step | Required behavior |
|---|---|
| baseline | Verify isolation, approved upgrade pair, console, rollback snapshots, existing guest and service data markers. Return ready. |
| act-conflict, act-interrupt, act-fault | Exercise the real approved port conflict, controlled installation interruption and service fault. Preserve evidence and return ok only on the expected outcome. |
| confirm-environment, documented-start | Verify prepared environment or start the selected guest per the guide. Return ok. |
| act-upgrade, act-recover_upgrade | Use separate equivalent prepared source installations. Execute normal or interrupted transition to the candidate, repeat and record markers. Return ok. |
| act-cleanup | Restore only owned resources and approved settings. Return ok. |
| observe-<scenario> | Return intervention and measured boolean facts named in acceptance_audit.SCENARIOS. Never mutate. Wait for bounded automatic readiness before health probes. |

Local probes supply preview, provision, prepare, cluster, routes, browser and API
checks. For cleanup the adapter must independently compare user data, unrelated
distributions and settings. The controller also compares WSL inventory and
.wslconfig. Keep per-run event logs at the site, stripped of raw credentials.
Do not enable transcript capture for interactive prompts. Manual repairs fail
automatic recovery. Review any failure through RCA and Three Amigos before retest.

## Execution

After reviewing the exact plan including shutdown and cleanup, supply its
approved lowercase SHA-256 as Approval. Run from the repository root.

~~~powershell
./modules/tsw_windows_wsl/resume_acceptance.ps1 -Plan $plan -Approval $approval
~~~

The limited interactive logon task resumes only pending logon or reboot steps.
It does not sign in for the operator. Supply any required interactive approvals
in the protected console. A changed host, wrong boot or ambiguous checkpoint
stops execution. On an abandoned run, use the same command with -Remove to
unregister the task and restore the lab through its snapshot manager.
Never delete a checkpoint to force a retry. Preserve the first result.

Each plan produces .report.json and .report.md. Exit 3 means awaiting sign-in,
2 means blocked, 1 means unsuccessful and 0 means the requested check passed.
Audit the pair independently from the reviewed checkout.

~~~powershell
python.exe -B -m modules.tsw_windows_wsl.acceptance --audit $cleanReport $existingReport
~~~

Audit trusted evidence only. JSON files are not signed attestations.
No live result is required for #577.

## Boundary with #597

Only #579 runs this destructive product qualification. Default Windows Pester
and guest verification (#607, #608) must never launch this controller.
The root scheduled task TSW-WSL13-HostReservation reserves an isolated host
for one plan across logons. No other #579 plan may replace it. The launcher
keeps it on failure for controlled recovery. Use a separate machine for #597
while acceptance is active. The #609 scheduler owns cross-workflow exclusion
and should check this reservation before dispatch. The task cannot prevent
other independent tools from starting Windows jobs.

Treat reports as product evidence for #579 only. They neither satisfy the
three engineering lanes of #610 nor authorize delivery or cleanup under #612.
The plan host fingerprint verifies continuity within a run. Enrollment and
eligibility remain with the designated host registry in #602.
