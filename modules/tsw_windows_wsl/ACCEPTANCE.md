# Windows acceptance for #579

This opt-in runner changes an isolated lab and signs out and reboots the current user.
Never run it on a workstation or a privileged runner processing untrusted changes.
Use the reviewed #580 guide, a clean Git checkout, Python 3.12+, PowerShell 7.3+,
Playwright with Chromium, curl and the approved Ubuntu image. One designated
Windows 11 host can exercise both starting states sequentially. For `clean`
there are no unrelated distributions. For `existing` keep an unrelated test
distribution with an exported data marker. Never delete unrelated distributions
to obtain a clean state. Keep secrets in the operator's protected environment.
Install no credentials in tasks or command lines.

## Lab contract

Place a reviewed copy of lab.ps1 and fixtures.ps1 in a private directory outside
Git beside plan.json and the bundled site.ps1. Protect all files from other
users. Use a separate directory for each run. The controller does not provision
Windows credentials, invent release pairs or select a destructive fault target.

Plan fields (JSON):

- Use one campaign ID of 32 lowercase hexadecimal characters across four
  approved plans and run directories. Run `platform` once per starting state.
  Run `upgrade` and `recover_upgrade` once each on `existing`.
  Keep platform checks from preview through cleanup on one deployment.
  Each upgrade track has its own running, independently provisioned source
  installation and its own before and after checks. No task changes or
  source removal are performed by an upgrade track.
- Keep services, versions, recovery, replicas, sites, routes and APIs
  identical within a profile. Use the same reviewed data markers and
  environment variable names. Never place the credentials in a plan.
- profile is clean or existing. host is the SHA-256 of the UTF-8 MachineGuid
  with no trailing newline. candidate, management, source and guide are full
  lowercase Git SHAs. The first three must be distinct. Keep candidate,
  source and guide fixed across the campaign. Pin management separately for
  each run, including any resumption. After a management change, review the
  affected scenarios and repeat those runs. Reuse an unaffected result only
  in its original campaign with matching configuration and valid evidence.
  Never edit an earlier report to make it match.
- Keep the candidate checkout for the controller, provisioning, installation
  and the expected active product. Prepare a clean sibling Windows checkout
  named `tsw-management-<management SHA>` from the independently reviewed
  management revision. Its release policy must explicitly admit the candidate
  for preview and execution. Plan approval cannot supply a missing release pin.
  Set management_repository to a fresh ext4 guest path under /home/tswoperator
  with an existing parent. During each upgrade baseline the controller stages that
  revision, installs hash-locked dependencies in its own virtual environment,
  prepares its own binding and verifies the checkout. Existing state blocks
  preparation. The isolated platform controller below uses the Windows
  management checkout without staging management in the guest.
  Each management handoff checks the approved plan, reservation, host,
  registration and pending run. Each phase is claimed once. After a failed
  handoff preserve the run and review the evidence before resetting the lab.
- user is tswoperator. repository is the guest checkout under its home.
  image is the approved local Ubuntu image path. image_sha256, lab_sha256,
  hooks_sha256 and site_sha256 pin the image, lab.ps1, fixtures.ps1 and site.ps1.
- services lists all exact Swarm service names, including the one-shot
  `pulsar_pulsar-manager-bootstrap`. replicas counts only long-running replicas.
  The bootstrap must settle at 0/1 with a uniquely latest completed task
  and exit code 0. An older success cannot satisfy a failed or pending retry.
  versions and recovery are nonsecret environment and recovery metadata.
  routes maps service labels under tsw.local to expected HTTP status numbers.
  After WSL restart, logon or reboot, allow up to 300 seconds for all routes
  to match in one sweep. Retry HTTP 502, 503 or 504 after ten seconds.
  DNS, TLS, transport and other unexpected status failures stop the check.
- sites lists login definitions with name, path, user, password, submit, signed_in,
  user_env and password_env. Use CSS selectors for the four UI fields and
  environment variable names for the last two. Only same-origin traffic is allowed.
- apis lists protected stable data markers with name, path, header, env and sha256.
  The unauthenticated GET must return 401 or 403. The authenticated body must
  match the approved digest. Supply the entire header value via the named variable.

### Fresh Portainer installation

For a platform run with the internal Portainer test account, set
`portainer_auth` to `internal-test` and `candidate_directory` to the clean
product checkout's sibling directory name relative to the management parent.
Use one Portainer login and one protected Portainer API with the Authorization
header. Keep the existing site and API definitions for campaign comparison.
Approve the new management SHA, site hash and plan bytes. Start
`modules/tsw_windows_wsl/resume_acceptance.ps1` from the pinned management
checkout, including for continuation. Do not run a pre-reset login script.
The same Windows user needs Python and Playwright available after sign-in.

The controller verifies both clean checkouts and runs product setup and
session commands from the candidate. The management controller and scenario
runner share the same reservation. Each process resolves the internal test
account locally. Startup needs no running Portainer. After browser readiness
and anonymous denial, each observation signs in over verified loopback HTTPS
and sends the returned bearer token directly to the protected GET. The token
never enters the plan, process environment or report. Omitting the mode
retains the original candidate controller and mandatory credential variables.

### Reproduce the RC11 controller checks

Use the [campaign matrix](../../documentation/handbook/07-evidence-release/results.md#windows-11-and-wsl2-rc11)
to select the original management commit for each run. The controller for
interrupted upgrades includes the lab-only RC11 release pins, sibling session
binding and interactive test credential setup. Keep it separate from the
product checkout. The regular installer rejects that transition.

For the mocked recovery checks, start from a full clone on Linux with an
unused sibling path. Use a separate virtual environment with the repository's
development dependencies. Install the editable package from the detached
checkout so the tests exercise the matching controller.

```sh
git worktree add --detach ../rc11-recovery 7e21db3d3c6aa638a130bd472cf13b4e19c9c2b3
cd ../rc11-recovery
python3 -m pip install --no-deps -e .
python3 -B -m unittest modules.tsw_windows_wsl.tests.test_rc11_lab \
  modules.tsw_core.tests.infrastructure.adapters.preflight.test_stdio_bridge
```

The tests mock authentication and listener inspection. They grant no live
approval. After review, leave the environment and remove the clean worktree
with `git worktree remove ../rc11-recovery` from the original checkout.

### Isolated upgrade diagnostics

For `upgrade` and `recover_upgrade`, set `candidate_directory` to the clean
product sibling name. For the disposable test guest with `disposable_guest: true`
and `remove_disposable_guest: false`, use `portainer_auth: internal-test` to obtain
a fresh Portainer login after anonymous denial on every observation, including
after an interruption. Keep the approved marker and API definition unchanged.
Omitting the option requires the approved process credentials throughout.
Run inspection and execution from the pinned management checkout
with its matching `site.ps1`. Approve the updated site hash and plan bytes.
The controller, reservation and scenario runner use management. Product
preflight and setup retain the approved candidate and source checks.
Omitting both options keeps the original candidate controller.

On an action or observation exception, inspect `plan.report.diagnostic`
beside the signed report. It records a bounded error category, code location,
operation and phase duration in milliseconds. It contains no exception text.
It is optional and cannot change the signed verdict.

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

- disposable_guest must be true. The platform run must have no TSW-Ubuntu, previous
  guest receipt, install checkpoint or TSW session task. protected_markers is
  a nonempty list of absolute paths to stable Windows test files. Include an
  unrelated distribution's exported data marker for the existing profile.
  settings_files lists any additional configuration files to compare.
- For a fresh Noble guest without the access runtime, explicitly approve
  `install_access_runtime: true` in the platform plan and refresh `hooks_sha256`.
  After staging the checkout, the fixture verifies the receipt and pinned
  Windows installer. The guest owner downloads the four locked wheels.
  The root installer verifies their hashes before offline installation.
  Binding preview and application run as the guest owner. Omit the field for
  a guest with a prepared runtime. This step does not authorize Incus changes.
- When a fresh guest needs additional approved prerequisites, set
  `guest_prerequisites` to `operator` in the platform plan. After binding,
  the controller keeps its reservation while the WSL agent checks the new
  registration and follows the service-access guide for the guest packages,
  Incus, container image, bridge and private configuration. Record the steps
  separately. The controller polls the registered guest every ten seconds
  for up to twenty minutes. Supply Linux Node, Windows Node interop, Incus,
  the approved local `ubuntu-24.04` image and the nonempty owner-only
  `.tiny-swarm-world/local/live-installation.env` under a private directory.
  Supply the file last. No console acknowledgement is needed for this handoff.
  Only missing assets (exit 20) allow another probe. Identity changes stop the run.
  The controller runs Linux preview and preparation with their normal prompts.
  Preparation requires the checkout venv even if system imports succeed.
  Only then does the controller validate package origins and installer inputs
  before calling the site's environment confirmation. Its
  passive observer compares the complete returned preparation checkpoint
  with the verified registration, user, checkout and candidate.
- fault_service is an explicitly selected disposable Swarm service with one
  running manager-local container. The test stops only that container.
  Swarm must restore availability without manual intervention.
- On the platform track omit `fixture` and set remove_disposable_guest to
  true to permit cleanup. This removes the
  owned session task and permanently unregisters the disposable TSW-Ubuntu.
  The registration UUID and provisioning receipt must still match. No blanket
  WSL shutdown or deletion of other distributions is allowed.
- For a disposable platform test only, set `platform_service_recovery` to
  `true` in the approved plan to enroll the current installation after resume.
  The controller checks the service preview and pins the same checkout,
  journal and service digest before registering the owner task. The six
  approved services are Nexus, Traefik, Swagger UI, Service Access NGINX,
  Swagger NGINX and Jenkins.
  After a cold start, wait for the owner task and independently probe the
  cluster, routes, browser, API and data. A failed report remains final.
  Omit this option for observation-only startup and for both upgrade tracks.
- For each upgrade track set remove_disposable_guest to false. Before starting
  the controller, use an independently authorized disposable guest provisioned
  by the candidate with a verified receipt. Install the original reviewed
  source directly from the official repository on ext4. At `17807468` use the
  source checkout's own environment and host binding as tswoperator. Run
  `python -B -m modules.tsw_windows_wsl --check` and, only with separate live
  approval, `python -B -m modules.tsw_windows_wsl --live --approve-live`.
  This revision predates the Windows install and workspace staging wrappers.
  Retain the clean source checkout,
  creation journal, manifest and binding. Follow the
  [linked recovery procedure](../../documentation/handbook/04-operations/manuals/wsl2-service-access.md)
  with the separate approved session helper, live stdio proof and explicit
  service approval. Keep the task running. Do not copy a deployment or
  reuse the platform guest.
- Prepare a private draft outside Git with the intended plan fields and only
  the independently authorized registration digest in `fixture.guest`.
  Obtain separate approval for read-only inspection of these exact draft bytes.
  From the candidate checkout run
  `./modules/tsw_windows_wsl/resume_acceptance.ps1 -InspectSource -Plan $draft -Approval $approvedDraftSha256`
  in PowerShell. This requires an unreserved host, matching verified candidate
  receipt, approved release pair, running guest and linked recovery task.
  The only successful output is a new owner-only directory name under
  `$env:LOCALAPPDATA`. Review its `fixture.json` against the original records.
  Copy the object into the final plan and obtain a new approval for that plan.
  Inspection neither reserves the host nor registers a task. The final launch
  rechecks the full fixture before reserving the host.
- The protected upgrade plan's `fixture` object contains six lowercase SHA-256
  values. Hash each canonical lowercase UUID separately as UTF-8 without a
  newline. Use `guest` for the WSL registration, `installation` for the manifest
  installation ID, `manager` for the Incus manager and `worker1` and `worker2`
  for the two Incus workers sorted by node name. Set `creation` to the SHA-256
  of the original private `profile-operation.json` bytes. It must match
  the authorized session correlation. Verify against original
  enrollment and creation records. Keep these records private. The controller
  checks the active node UUIDs and installation on both sides of the upgrade.
  The audit rejects reuse across source deployments.
- upgrades contains upgrade and recover_upgrade. Each object names a different
  prepared installation checkout, its active checkout, product journal path,
  and normally an overrides file and selection file as absolute guest paths under
  /home/tswoperator. For a schema 2 installation without external overrides
  or separate selection files, set `markers` to `manifest-v2` and omit both
  file keys. The probe requires empty configuration references and compares
  selection and all other non-product manifest fields after apply and repeat.
  Use the reviewed source and frozen candidate. An unsupported
  or preview-only transition is blocked in #579. Never substitute a historical
  revision. Set active to `<installation>/.tiny-swarm-world/product/active/code`.
  First apply and recovery must report `completed` for the candidate.
  The final repeat result must report `no_op` for the candidate and the
  active checkout must still match. For recovery start with no
  `<installation>/.tiny-swarm-world/installation/product-upgrade.json`.
  The guest uses `/usr/bin/python3` to check a private nonterminal checkpoint
  and compare its plan and service identities across interruption.
  Declare four separate, non-overlapping guest checkout paths under
  `/home/tswoperator`. Only the selected installation must exist on each
  upgrade guest. The recovery helper needs its own separate path.
  Before creating a reservation the Windows launcher
  checks the clean candidate, both release approvals and the active and
  journal paths. An unsupported upgrade exits with code 2 before creating
  a reservation or report. This check grants no session or Linux authorization.
  Each installation needs its own authorized running recovery task. The
  controller binds the installation, task snapshot, creation commitment and
  service identity to a private per-scenario digest. It checks the binding
  before each handoff, after successful execution and during observation.
  The ordinary node-start task does not qualify. The lab cannot transfer
  session permission between installations.
  Before interrupting the upgrade, the controller rechecks the task and
  requires a fresh nonterminal journal with the same plan and no stage
  regression. It checks the running distribution list before guest reads.
  After the upgrade interruption, the controller must observe the named
  guest stopped and then running independently. It waits up to five minutes
  for recovery, checking task ownership and the bridge before cluster probes.
  Only after nodes, replicas, networks and the binding are verified again
  can it read the journal and release recovery. Missing evidence blocks the
  run. A logon trigger alone does not guarantee restart after termination.
  If the controller times out, inspect the task and journal before any
  further action. Exiting PowerShell cannot prove the guest operation ended.
  Run apply, recovery and repeat in a protected interactive console. Linux prompts
  on stderr for each live request. The controller reads the JSON result on
  stdout. No console, EOF or refusal blocks the operation.

Refresh the protected site.ps1 copy and its approved digest after a runner
change. Action progress goes to the console. Only the matching result file
supplies observations. A blocked or failed child cannot supply a pass.

The bridge holds loopback port 443, checks the preflight warning and bridge
conflict, then releases the listener in a finally block. The interruption
scenario waits for a new started checkpoint before stopping only the selected
guest. This checkpoint proves the Windows handoff. Linux may still have no
creation intent.

For the isolated platform controller, approve `resume_pre_intent: true`
along with `guest_prerequisites: operator`, the internal Portainer profile
and the new management revision.
The single claimed session action verifies the registration, returned
preparation checkpoint and started installation checkpoint. It reads the
candidate's Linux creation decision under the installation lease.

- If absent, run `-PrepareLinux` interactively to review pending changes
  such as the managed hosts block after a WSL restart. Confirm continued
  absence, run `-PreviewLinux`, check for absence again, then run
  `-Install` once with its interactive approvals. Require a returned
  Windows checkpoint and a committed Linux decision.
- If already committed, skip installation. In both paths run `-Resume`
  and verify commitment and the returned handoff before session enrollment.
- Stop on pending work, failed checks or changed identity. Never infer
  absence from an exit code or run `-Repair` automatically. With the option
  omitted the original `-Resume` path remains in effect.

A failed session action closes that run. Preserve its report and record
any later manual repair separately. For a replacement platform run, use
a fresh approved plan and directory, then repeat from the owned reset.
When the candidate changes, start a new campaign and keep its reports
separate from the previous candidate's results.

Keep the run's `resume-*` decision and exit-code files. Distinguish an
explicit installation after early interruption from recovery of pending
Linux work. Logon and reboot observation cannot re-run setup. Record any manual
intervention by placing a manual-intervention marker in the run directory.
Step results are claimed before execution and only boolean observations are
retained. A missing, stale or already claimed result cannot be replayed.

Local probes supply preview, provision, prepare, cluster, routes, browser and API
checks. For cleanup the adapter must independently compare user data, unrelated
distributions and settings. The controller also compares WSL inventory and
.wslconfig. Keep per-run event logs at the site, stripped of raw credentials.
Do not enable transcript capture for interactive prompts. Manual repairs fail
automatic recovery. Review any failure through RCA and Three Amigos before retest.

Follow the project-wide [disposable test system policy](../../documentation/handbook/05-development/process/verification-state-policy.md#disposable-test-systems)
for restarts, service maintenance and fresh deployments.

## Runner trust and evidence

Install the `cryptography` package with Ed25519 support in the Python
environments used by the Windows controller, scenario suite and offline
auditor. Provision an Ed25519 key pair through the operator's trusted key
management process before the first reservation. Use the same signer across
the campaign. The controller checks the key pair before reserving the host.

Under `~/.config/tiny-swarm-world/` use these files in raw binary format.

- `acceptance.key` is the 32-byte private seed on the runner only. Restrict
  read access to the trusted runner identity. Keep it outside plans, checkouts,
  task arguments, reports and exported evidence.
- `acceptance.pub` is the matching 32-byte public key. Pin it independently
  on the runner and auditor and protect it from replacement. Never obtain a
  trust anchor from a report or its author-supplied bundle.

The trusted controller signs the entire state at every checkpoint, including
the run, approval, campaign, revisions, configuration, observations and verdict.
Each scenario records its run ID and UTC interval. Its artifact points to
`observations/<sha256>.json` beside the report. The controller creates each
observation once and refuses conflicting bytes. The file reader checks the
exact observation bytes against the signed content. Preserve the directory
with its report. An in-memory audit verifies the embedded observations only.

A valid prefix is incomplete. Only the controller and scenario dispatcher
may use an authenticated pending checkpoint. A pending action cannot qualify.
Unsigned historical reports remain historical evidence. Start a new campaign
for signed qualification. Do not sign an imported report retroactively.
The signature authenticates the runner's statement. It cannot detect a
compromised runner or private key. The operator must select the intended
campaign and retain its trusted public key.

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
unregister the task.
Never delete a checkpoint to force a retry. Preserve the first result.

Each plan produces .report.json and .report.md. The signed JSON is authoritative.
Both files are staged before publication. If the final JSON replacement fails,
the controller attempts to restore the prior Markdown. A process or machine
crash between replacements can leave a stale view. Audit the signed JSON with
its observations and disregard inconsistent Markdown.
Exit 3 means awaiting sign-in,
2 means blocked, 1 means unsuccessful and 0 means the requested check passed.
Audit the four reports independently from the reviewed checkout. A single
successful report covers only its own track. Older reports without track
and campaign cannot qualify.

~~~powershell
python.exe -B -m modules.tsw_windows_wsl.acceptance --audit $cleanPlatform $existingPlatform $existingUpgrade $existingRecovery
~~~

The auditor also accepts a complete six-report campaign with both additional
clean upgrade tracks. It rejects duplicates and partial sets of five.
Missing or altered observations, an unknown signer or an invalid signature
prevent qualification.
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
