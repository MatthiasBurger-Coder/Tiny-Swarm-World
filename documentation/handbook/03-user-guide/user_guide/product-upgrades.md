# Product release upgrades

The controller contains separate prepared-Git transitions for Classic.
**0.5.0 (RC-5) → 0.6.3 (RC-6 follow-up)** is implemented for direct native
Linux installations. [Issue #516](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/516)
records live apply, repeat and recovery for the tagged target `a0b89db7`.
That result is specific to the prepared native installation and tested revisions.
The existing `0.6.0` and `0.6.1` targets remain available for their original operations.
The historical **0.4.0 → 0.5.0 (RC-5)** path retains its pinned release policy.

## Select and resume a product update

Use the CLI from a trusted management checkout. Keep the installation
and management checkouts separate. On native Linux, activate the management
environment, then run `tsw` from the directory containing the installed
`.tiny-swarm-world/installation/manifest.json`. To run from the management
checkout instead, set `TSW_REPOSITORY_ROOT` to the absolute path of the
installation. Preserve the original infrastructure settings.

```bash
tsw update --check --json
tsw update --preview
```

With a single eligible target, `tsw update` previews that target.
If multiple releases are listed, select the exact reviewed tag. For
example, on a directly installed native RC-5 system use
`tsw update --to 0.6.3 --preview`. Inspect the current and target revisions,
service impact, migration steps, backup requirements and recovery limits.
Only for an approved execution, use `tsw update --to 0.6.3 --live`
and confirm the plan. Management access can be interrupted. No automated
data backup or restore is included.

A product journal pins the original target. After an interruption,
preserve both checkouts, the profile, journal and active links. Inspect
`tsw update --recover --preview` before `tsw update --recover --live`.
An inconsistent checkpoint or changed release requires investigation.
After completion, preview reports `verification_required`. Repeating
the approved live command verifies the active installation, runtime
and service identities before reporting `no_op`.
For Windows, follow the [registered guest procedure](../../04-operations/manuals/wsl2-service-access.md#on-demand-updates-from-windows).

## Publishing reviewed successors

Native Linux and WSL2 have different source identities for package
`0.6.3`. Native Linux uses the direct installation of tag `0.6.3` at
`a0b89db716e96b088a1d7405df738a92c02384aa`. WSL2 uses the
[Beta-1 source](#wsl2-successor-review-on-the-beta-1-line). A package
version alone cannot identify the installation.

The release owner publishes reviewed metadata through the management
checkout in `modules/tsw_core/src/product-successors.json` (schema 2).
The core package includes this file and the immutable RC-5 record in
`modules/tsw_core/infra/config/product-releases.json`. Keep the original
infrastructure tree intact for WSL provenance. Each `wsl_successors`
entry pins a published `tag`, full
`revision`, `package_version`, SHA-256 `dependency_lock` and manifest
`readers` (`[2]` or `[1, 2]`). Use a unique tag and commit, a canonical
three-part package version at least as high as the source, forward
ancestry and unchanged infrastructure assets. A reviewed descendant can
retain the same package version.

The array name also covers native-only entries. Record each platform's
decision as `none`, `preview` or `execute`. Preview permits inspection only.
Execution still requires operator consent.

| Field | Admission |
|---|---|
| `native_linux` | Optional, defaults to `none`. Applies only to the native source. |
| `wsl2` | Required. Use `none` for native-only entries. |
| `windows` | Required. Windows preview requires at least a WSL2 preview grant. Execution requires both grants at `execute`. |

For a native-only entry, set both `wsl2` and `windows` to `none`.
At least one Linux platform must allow the transition.

Missing or invalid metadata blocks resolution. If the official source
is unavailable, eligibility remains unverified. Keep the last reviewed
checkout and retry with the same target. Discovery never rewrites policy.

## WSL2 successor review on the Beta-1 line

No successor is currently approved. The controller recognizes the prepared
source `1780746861b9e09ed3abf4717ee63229a1819a15` by its revision, tree,
package and dependency lock. Its package version `0.6.3` also appears on
earlier commits. The Beta-1 draft precedes this source. Preserve the
installation, its original Git metadata and its profile journal.

The list is empty. A preview-only grant permits initial inspection with
`tsw update --to <reviewed-tag> --preview --json` or the explicit
`product upgrade` command from a separate management checkout. The controller requires a clean
direct WSL2 installation with a committed schema 2 profile, a matching
published tag and forward ancestry, and unchanged infrastructure assets.
The source normally requires the official repository. Changing the remote
URL alone cannot establish provenance.

Only the initial WSL2 successor preview accepts the reviewed Git bundle
for `17807468`. It must have exactly 11,646,287 bytes and SHA-256
`18f9553db6dcdc8da8f7e6de7252d39f0b836e80f0cd9d5eeb00ddec560cbdf4`.
The local, included and effective Git configuration must identify the
same single physical bundle on a Windows drive mounted under `/mnt`.
The controller checks file identity and contents before and after the
preview. A rebuilt bundle with different bytes, a link or an additional
origin URL blocks this path. Keep the original file and Git configuration
intact. The result reports `source_origin` as `verified-wsl-bundle` or
`official` and `activation_allowed` as false. This exception cannot
authorize an executable plan, recovery or a session start. It never
changes the requirement for an official published target.

The source check also compares the 1,788 tracked files and their Git
executable bits against the pinned tree independently of index flags.
Unexpected Python sources, standalone bytecode, shared objects, path
files or symlinks under `modules/` block preview. Preserve local changes
for review. A matching working tree
alone establishes neither the historical transfer route nor release approval.

### Execution approval and interrupted upgrades

No successor has execution approval. Execution through Windows requires
one exact reviewed revision with both platform grants set to `execute`. Publishing a tag alone grants no
permission. The published `beta-1` commit `e229c4ca` differs from the
prepared source above. Do not substitute one for the other.

For an execution-approved pair, use the official source throughout.
Before applying, Linux checks the original committed profile and clean
source, resolves the release again and requires live consent. Keep the
creation journal intact. After interruption preserve the product journal,
both checkouts and the active links. Recovery checks the recorded plan,
manifest and activation against the last durable stage. It can finish a
pending manifest commit without switching a second time. Repeating a
completed operation checks the active product, runtime and service identities
before returning `no_op`.

Session startup needs a separate decision and a compatible session helper.
The existing task binds the original creation manifest. A pending product
journal or activation prevents this helper from authorizing a new session.
Keep the original creation journal intact. A future session review must
verify the completed transition, target manifest, active code and private
configuration before authorizing a new binding. No Windows task change,
live switch, recovery or repeat is enabled by the preview policy.

## RC-6 upgrade candidate

Use a directly installed official RC-5 checkout with its verified manifest,
Python 3.12 and a healthy native Linux Classic installation. RC-5 manifests
recorded package version `0.2.0`; the controller checks that identity against
the exact RC-5 Git revision and dependency lock. Chained upgrades of an
existing managed activation are outside this transition.

The controller requires the official published target release or prerelease.
Set its GitHub release target to the full commit SHA. The controller compares
that SHA against the official tag, verifies ancestry and package metadata
and binds the result to the operation checkpoint. The draft cannot be used
as an upgrade target. See the [qualification matrix](../../07-evidence-release/release/classic-native-beta-candidate-matrix.md).

From a separate trusted management checkout with this controller installed,
set `TSW_REPOSITORY_ROOT` to the existing RC-5 installation checkout and use
`product upgrade --to 0.6.3 --preview --json` before the consented
`product upgrade --to 0.6.3 --live --json`. Use the same live command for
repeat verification after completion. For interruption, inspect
`product upgrade --to 0.6.3 --recover --preview --json`, then recover with
`--recover --live --json` from the same management checkout. Preserve both
checkouts and the operation journal.

The migration maps tracked paths from `infra/` to `modules/tsw_core/infra/`.
It preserves explicitly admitted node-memory overrides in the protected
configuration copy. The copy carries target defaults for nodes without an
override. Product activation leaves the live Incus resource limits in place.
Missing assets and unrelated overrides block migration. Existing service image
and manifest checks still apply. This candidate path remains subject to the
native fresh-install, upgrade, repeat and recovery acceptance.

## Historical RC-5 transition

The historical path was implemented for native Linux and WSL2 with Python 3.12.
The source revision is `346f4a43dbdc43380e7bc703ab185bc06746965b`;
the target revision is `b3de7fa16e24c5702d61f855851c6c3255871489`.
Both published revisions have package metadata version `0.2.0`. Release tag,
executed revision and lock hash identify the transition; the controller preserves
the package-version distinction instead of rewriting the published release.
Live cross-host qualification remains owned by W09; local tests are not live
upgrade evidence.

## Start from management tooling

Neither published release includes the new `product upgrade` command. Use a
separate trusted checkout containing this controller and its prepared Python
environment. Keep that checkout available throughout recovery and repeated
verification. Do not repoint or rewrite an existing release tag.

Set `TSW_REPOSITORY_ROOT` to the **existing 0.4.0 installation checkout**, not
the management checkout. The existing installation remains the state anchor.
Do not run setup, reconcile, deployment, component updates or other installation
writers concurrently. The controller acquires the installation operation lock before its dedicated
product journal lock. Current component/gateway writers acquire the same outer
lock. Older released programs cannot honor a guard they do not contain.

```bash
# Run inside the management checkout and its Python 3.12 environment.
export TSW_REPOSITORY_ROOT="$HOME/tsw-installed"
unset TSW_INFRA_ROOT
PYTHONPATH=. python3 -m tiny_swarm_world product upgrade --help
PYTHONPATH=. python3 -m tiny_swarm_world product upgrade --to 0.5.0 \
  --adoption-manifest "$HOME/tsw-inventory.json" --preview --json
```

The source checkout must be clean, including nonignored untracked files.
Ignored local state, environment files and credentials remain protected; never
commit them to satisfy the cleanliness guard. Dirty tracked overrides block
before mutation. Preserve them and resolve them explicitly rather than resetting.
Wheel-only installations, archives, arbitrary repositories/releases, future
schemas and downgrades are unsupported. Official release metadata/ref reads need
network access; staging needs at least 2 GiB free disk beyond the existing runtime.
The selected runtime must already pass its platform, endpoint and task checks.

## Bound effective infrastructure

For an installation using a private infrastructure copy, set `TSW_INFRA_ROOT`
to that original owned Linux-native directory before the first preview/apply.
Keep the official 0.4.0 code checkout clean. The external directory must contain
exactly its tracked `infra` file set, including unchanged executable scripts.
The initial `provider-memory-v1` policy permits only typed
`nodes[].resources.memory` changes in
`config/node-providers/provider_config.yaml`. CPU, disks, topology, security,
networking and other assets must match the official source. Additional files,
backups, links and special files are refused. Anchor-only protected local files
retain their existing behavior.

The external root must be owner-only; members must be owned and must not allow
group/other writes. The input is limited to 4096 members, depth 16, 64 MiB total
and 16 MiB per file. Admission reserves another 128 MiB beyond the existing
2 GiB staging floor. Existing capacity and runtime checks still apply: a
10/6/1 GiB configuration is not automatic proof that a host can run it.
Admission and resume apply the existing planned-container CPU/memory guard to
the actual host resources, including its effective cgroup memory ceiling.

Preview writes nothing and exposes only an opaque random input reference.
After accepted consent and the existing authenticated runtime verification,
execution persists a private binding before its admitted checkpoint, then
captures a private snapshot before target staging. Paths and physical identities
remain in private state; no credential fingerprints are recorded.

Recovery keeps this exact authority. Unsetting `TSW_INFRA_ROOT` continues the
original binding; explicitly repointing it, replacing its root, changing its
contents or losing private binding/snapshot state blocks. Old checkpoints without
a binding remain anchor-based and cannot acquire one from a later environment
setting. An orphan binding without its admitted checkpoint requires review;
the controller never adopts it as a new operation.

For the exact pinned transition, only Portainer compose and `ports.yaml` change.
Migration takes their target defaults when the effective source matches the
official source, retains the admitted memory override where the target leaves
the provider configuration unchanged, and refuses competing changes. Target
execution and repeat verification use the managed migrated snapshot. Interrupted
capture resumes only with a matching private operation/root identity and a
verified partial input; foreign or unverifiable artifacts are preserved and
block recovery. Keep the source and private state through completion.
Bound clone/migration retries retain proven owned interrupted directories and
recheck free space before rebuilding. Foreign, replaced or unrecorded pending
directories block without cleanup; final publication rechecks the operation's
recorded root identity and refuses an existing destination.

For a bound operation the controller runs the existing complete platform and
deployment verifier in a subprocess using its own Python environment and code,
with the validated infrastructure authority set only in that child's environment.
Before capture this is the admitted original input; after migration and during
repeat verification it is the managed snapshot. Service/task and authenticated
gateway observations use the same authority. The separate staged-target check
runs the pinned target's own interpreter/code. Unsetting the ambient override
does not change either verification authority or the parent process environment.

## Explicit legacy inventory

0.4.0 has no automatic installation manifest. Supply an independently inventoried
schema-1 JSON manifest using the [installation manifest contract](../../01-product/contracts/installation-manifest.md).
It must contain installation UUID, actual host, Classic preset, requested and
resolved services with dependency reasons, complete selected component inventory,
and symbolic configuration/credential-source references. Its product fields are
release `0.4.0`, the exact source revision above, the SHA-256 of the source
`requirements.lock`, configuration schema 1 and installation model `prepared-git`.
Component IDs and image identities come from the existing installation and native
catalog. Incus and Portainer are mandatory. Do not supply passwords, tokens,
credential fingerprints or arbitrary configuration maps.

The controller rejects absent, malformed, incomplete or inconsistent inventories.
It verifies the actual selected runtime before recording any progress, then records
adoption only after the product switch is verified. A supplied file is not runtime
proof. An existing valid manifest is used directly; omit `--adoption-manifest` in
that case. There is no automatic reset or inference that directories prove an
installation.

## Preview and apply

Preview performs bounded read-only Git, metadata, manifest, host and resource
checks. It writes no journal, environment, configuration or runtime state. It
separates product revisions, dependency locks, infrastructure changes, state
migrations and component changes. This release transition preserves installed
component images; it does not invoke the component or Portainer upgrade engines.

```bash
PYTHONPATH=. python3 -m tiny_swarm_world product upgrade --to 0.5.0 \
  --adoption-manifest "$HOME/tsw-inventory.json" --live --approve-live --json
```

Without `--approve-live`, `--live` uses the existing interactive confirmation.
Preview and live flags are mutually exclusive. Selection overrides and image
update flags are rejected: a product upgrade verifies the entire installed set.

Execution records a private durable checkpoint, stages the official pinned
checkout and a new environment, installs hash-locked dependencies and checks their
actual versions. It copies protected infrastructure into a private snapshot,
updates changed release defaults and preserves local files/references. Unsupported
asset removals or new paths colliding with overrides block. It does not modify the
original checkout, old environment, identities, service data or credentials.

The staged target runs its own selection-aware platform/deployment verification.
The controller also checks fresh service identities, desired and task images,
replicated/global task state, completed Pulsar bootstrap and authenticated
Portainer endpoint access. Reachability or a healthy old image alone cannot
complete the upgrade. After verification an atomic pointer activates target
code/configuration; the final manifest records the target revision and lock.

Use the resulting installation launcher for normal target commands:

```bash
"$TSW_REPOSITORY_ROOT/.tiny-swarm-world/product/tiny-swarm-world" product version --json
```

The original checkout remains the anchor. The launcher uses staged target code
and environment with the migrated infrastructure snapshot. Keep original assets
and the private product directory; neither is disposable cache. The published
target launcher does **not** gain the newer controller: use the management
checkout commands above for recovery and repeated upgrades.

## Interruption and recovery

```bash
# Always run these from the preserved management checkout/environment.
PYTHONPATH=. python3 -m tiny_swarm_world product upgrade --to 0.5.0 --recover --preview --json
PYTHONPATH=. python3 -m tiny_swarm_world product upgrade --to 0.5.0 --recover --live --approve-live --json
```

Recovery uses the original pinned inventory, revisions, locks and per-stage
journal; omit the adoption file. Staging/migration resume idempotently. Only the
operation's incomplete private configuration copy may be rebuilt. A moved tag,
source change, unrelated activation, modified migrated snapshot or changed
manifest/runtime identity blocks for inspection. Preserve all files and correct
the reported drift; do not delete checkpoints or reset the checkout.

After a switch or manifest-write interruption, recovery re-verifies and completes
the same target. Retaining old code/environment is not whole-host rollback or
persistent-data restore. Automatic downgrade/reverse migration is unsupported.
Repeating a completed operation through management tooling is a no-op only after
fresh product, active configuration, manifest and whole-selection verification.
Recovery preview reports durable stage without executing runtime commands.

Checkpoint authority: `.tiny-swarm-world/installation/product-upgrade.json`.
Private code/configuration/activation: `.tiny-swarm-world/product/`.
Do not publish those directories; they contain protected configuration and may
contain runtime credentials. Evidence must remain redacted and separate from
credential sources, and W09 must identify the exact management SHA and source/
target release, host/profile, selection, commands, exits and before/after results.

### Manifest reader compatibility

Release metadata explicitly declares `supported_manifest_schemas`; legacy metadata
without it means schema 1 only. Both pinned releases above support schema 1 only.
The controller checks that contract before runtime verification, staging or
activation and again when resuming the original checkpoint. A schema 1 upgrade
therefore remains schema 1 at product completion. A schema 2 source cannot activate
these targets. No read-only projection, guessed version capability, or implicit
schema downgrade makes an incompatible target safe. A future schema 2 target
requires separate qualification of its actual reader.
