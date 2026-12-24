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

## Packaged suite and technical checks (#577)

The reviewed checkout supplies scenario_suite.py. There is no external
scenario executable or plan-provided command. The site adapter dispatches
only the pending controller step. Discovery, Python tests and Pester do
not start a guest, reserve a host or execute the live plan.

~~~powershell
python.exe -B -m modules.tsw_windows_wsl.scenario_suite --list
python.exe -B -m unittest modules.tsw_windows_wsl.tests.test_scenario_suite modules.tsw_windows_wsl.tests.test_acceptance
Invoke-Pester -Path ./modules/tsw_windows_wsl/tests
~~~

Run the complete existing access, dispatch, recovery, diagnostics and upgrade
contracts in that Pester directory. Keep native regressions separate. Pester
also parses the bridge scripts. For #577, a missing Windows lab has no bearing
on these fixture verdicts. For #579 the controller requires the following
additional fields in the approved plan.

- disposable_guest must be true. The profile must have no TSW-Ubuntu, previous
  guest receipt, install checkpoint or TSW session task. protected_markers is
  a nonempty list of absolute paths to stable Windows test files. Include an
  unrelated distribution's exported data marker for the existing profile.
  settings_files lists any additional configuration files to compare.
- fault_service is an explicitly selected disposable Swarm service with one
  running manager-local container. The test stops only that container.
  Swarm must restore availability without manual intervention.
- remove_disposable_guest must be true to permit cleanup. This removes the
  owned session task and permanently unregisters the disposable TSW-Ubuntu.
  The registration UUID and provisioning receipt must still match. No blanket
  WSL shutdown or deletion of other distributions is allowed. Restore the
  isolated host snapshot after the run to reset remaining host state.
- upgrades contains upgrade and recover_upgrade. Each object names a different
  prepared installation checkout, its active checkout, existing journal,
  overrides file and selection file as absolute guest paths under
  /home/tswoperator. Use the reviewed source and frozen candidate. An unsupported
  or preview-only transition is blocked in #579. Never substitute a historical
  revision. The repeat operation requires a structured no_op result.

The bridge holds loopback port 443, checks the preflight warning and bridge
conflict, then releases the listener in a finally block. The interruption
scenario waits for a new started checkpoint before stopping only the selected
guest. Logon and reboot observation cannot re-run setup. Record any manual
intervention by placing a manual-intervention marker in the run directory.
Step results are claimed before execution and only boolean observations are
retained. A missing, stale or already claimed result cannot be replayed.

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
