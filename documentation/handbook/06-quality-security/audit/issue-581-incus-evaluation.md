# IAC-01 · Incus provisioning candidates

**Shortlist both engines for an isolated native Linux comparison.** Both registries advertise the same provider archive. The useful comparison is whether each engine can preserve Classic identity and recover safely, and what it costs to protect state. OpenTofu adds configurable plan and state encryption. Terraform provides the provider author's documented integration path. Neither combination has passed a runtime trial.

[Issue #581](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/581) · [Epic #554](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/554) · [Classic inventory and writers](issue-555-classic-baseline.md#writers) · [Ownership follow-up #582](https://github.com/MatthiasBurger-Coder/Tiny-Swarm-World/issues/582)

This recommendation changes no defaults. Keep Classic available without either CLI. Defer live work until ownership, consent and fixture isolation are established. Exclude production, migration of operator resources, WSL2 and cross-engine state reuse.

## Reviewed inputs

Snapshot on 2026-12-21. Release dates indicate upstream activity. They provide no guarantee of patch coverage for a pin. Use independently installed tools for the experiment. No redistribution is proposed.

| Component and source | Reviewed commit and maintenance evidence | Distribution considerations |
|---|---|---|
| C · [Terraform 1.17.3 Linux AMD64](https://releases.hashicorp.com/terraform/1.17.3/) | [ae1d170d0a48b0b5f70666c43d6d190c9ca49b55](https://github.com/hashicorp/terraform/blob/ae1d170d0a48b0b5f70666c43d6d190c9ca49b55/LICENSE), released Dec 2, 2026 | BSL 1.1 permits non-production use and redistribution subject to terms. Display the license conspicuously on each copy. Review the competitive hosted or embedded offering restriction before production or bundling. |
| D · [OpenTofu 1.13.12 Linux AMD64](https://github.com/opentofu/opentofu/releases/tag/v1.13.12) | [a8c66aa9a311848e96a078ef0f6b7d65df149a0e](https://github.com/opentofu/opentofu/blob/a8c66aa9a311848e96a078ef0f6b7d65df149a0e/LICENSE), released Dec 17, 2026 | MPL 2.0. Preserve notices and make covered source including covered modifications available to binary recipients. |
| C/D · [lxc/incus 1.2.1](https://github.com/lxc/terraform-provider-incus/releases/tag/v1.2.1) | [6eae66b977982b0bc5ffbe55281153bc39703838](https://github.com/lxc/terraform-provider-incus/blob/6eae66b977982b0bc5ffbe55281153bc39703838/LICENSE.md), released Oct 14, 2026 | Same MPL obligations. [Upstream instructions](https://github.com/lxc/terraform-provider-incus/blob/v1.2.1/README.md) target Terraform. OpenTofu registry presence alone cannot establish compatibility. |
| All · [Incus 6.0.5 client and daemon source](https://github.com/lxc/incus/releases/tag/v6.0.5) | [a87f49a2491fa3a0e74896c1f2322bd356c59ddc](https://github.com/lxc/incus/blob/a87f49a2491fa3a0e74896c1f2322bd356c59ddc/COPYING), [6.0 security maintenance until June 2029](https://linuxcontainers.org/incus/docs/main/support/) | Apache 2.0. Include license and applicable notices, identify changed files. Check packaged dependencies separately. |

Use the [Classic capability pair](../../../../modules/tsw_core/infra/config/incus-profile-capabilities.json) as a reference for scoped manager profiles only. Require a reviewed, patched Ubuntu package snapshot with matching client/server versions and recorded build IDs before execution. Exact package availability and patch level remain unverified. If unavailable, block and rebaseline all arms together.

## Static capability review

Both candidates use the same documented resources. The last column describes predictions to verify independently against Incus in each arm.

| Classic surface | Provider evidence at 1.2.1 | Trial question |
|---|---|---|
| Ubuntu container | [instance](https://github.com/lxc/terraform-provider-incus/blob/v1.2.1/docs/resources/instance.md) supports profiles, devices, configuration and stopped creation. Running defaults to true. | Can an explicit stopped create preserve the local image fingerprint, ownership markers, limits and ordered attachments before start? Compare effective devices separately since generated image and volatile keys can be omitted from state. |
| docker-swarm and manager exposure | [profile](https://github.com/lxc/terraform-provider-incus/blob/v1.2.1/docs/resources/profile.md) models configuration and devices. | Compare nesting, interception, root disk, NIC and proxy bindings. Reject concurrent preparation, lifecycle or proxy repair writers. |
| incusbr0 | [network](https://github.com/lxc/terraform-provider-incus/blob/v1.2.1/docs/resources/network.md) models a managed bridge and configuration. | Compare subnet, DHCP, NAT and disabled IPv6. Verify actual connectivity separately. Host forwarding and firewall policy remain outside the engine. |
| default dir pool and disks | [pool](https://github.com/lxc/terraform-provider-incus/blob/v1.2.1/docs/resources/storage_pool.md) and [volume](https://github.com/lxc/terraform-provider-incus/blob/v1.2.1/docs/resources/storage_volume.md) have separate bindings. | Verify pool identity and root device size. Do not separately claim instance-created root volumes. Custom volumes are outside this trial. |

All five references describe import IDs. In a disposable copy only, compare project, name, image, ownership and observed configuration before separately approved import. For example, the instance ID takes the form `default/swarm-manager,image=<original-image>`. Omitting the image triggers replacement on the next apply. Reject this import before writing state. Require a no-change plan after import. Block a name-only match, missing image or second binding before any write.

[Terraform plans](https://developer.hashicorp.com/terraform/cli/commands/plan) and [OpenTofu plans](https://opentofu.org/docs/cli/commands/plan/) support refresh-only inspection and normal reconciliation previews. Compare both against independent inventory. A refresh-only preview cannot show every corrective action. Reject unexpected replacement, deletion, unknown identity or stale inputs. Bind approval to the reviewed saved plan, validated input, revision and refreshed observations. Guest package effects, host routing and Swarm health require separate checks.

## Protection and recovery

- Give each run its own host clone, local backend, data directory and lock file for dependencies. Require backend locking plus the TSW installation lease across inspection and mutation. A dependency lock pins packages only. Test contention from a second process.
- Keep state, backups and saved plans on encrypted local storage with owner-only access. [Terraform sensitive markings](https://developer.hashicorp.com/terraform/language/state/sensitive-data) can leave values in files. For D also require [OpenTofu encryption](https://opentofu.org/docs/language/state/encryption/) for state and plans with separately recoverable keys. Test a missing key and restore in isolation. Keep credentials outside inputs and use pre-authorized local daemon access. Export only allowlisted counts and outcomes.
- After interruption freeze writers. Preserve the [Classic journal and lease](issue-555-classic-baseline.md), protected state and last known backup. Compare lineage, serial, bindings, pending daemon operations and actual resources under the lease. Rehearse backup recovery on a copy. Escalate ambiguous effects or missing ownership. Never force unlock, blindly replay or overwrite newer state. Require a fresh plan and consent after reconciliation. Fall back to Classic on a clean clone only.

## Matched trial and decision rule

1. Prepare three independent clones per arm from one native Ubuntu AMD64 snapshot. Fix daemon readiness, project default, cached Ubuntu 24.04 fingerprint, available CPU, RAM, disk, subnet and validated input. Record digests. Start without managed resources. Compare Classic, C and D at the infrastructure boundary before guest configuration. Keep host preparation in TSW. If Classic preparation cannot exclude competing writes in C/D, stop before provisioning.
2. Create the bridge, pool, profiles and manager plus two workers using [#555 sizing](issue-555-classic-baseline.md#writers). Compare observed limits, expanded devices, identity, running state and reachability. Repeat unchanged twice. Record elapsed seconds per phase, action counts, manual interventions and median duration per arm. Report unavailable Classic predictions explicitly.
3. On separate restored copies change one worker CPU limit, introduce a foreign profile collision, contend for the lock and interrupt after Incus creates the instance but before the engine persists its binding. Inspect before retry. Exercise the import and backup cases above on separate copies. Keep fixture fault injection separately authorized.
4. Advance an engine only with 3/3 matching fresh inventories, 6/6 zero-write repeats, detection of every injected drift, zero writes on conflict or contention, and 3/3 recoveries without duplicate resources or identity loss per recovery case. Require zero unexpected destructive actions, secret disclosures or unapproved retries. Any violation disqualifies that combination. Missing observations block qualification. Timing ranks passing candidates only. Record baseline failures independently.

## Reproduce the desk review

From the repository root inspect the baseline and compare provider metadata. Requires Git, curl, jq and network access. No infrastructure access required.

```sh
rev=2ecda4f5bf71a70319a4732da2965bfb3bd2d209
git show "$rev:documentation/handbook/06-quality-security/audit/issue-555-classic-baseline.md"
git show "$rev:modules/tsw_core/infra/config/incus-profile-capabilities.json"
for registry in registry.terraform.io registry.opentofu.org; do
  curl -fsSL "https://$registry/v1/providers/lxc/incus/1.2.1/download/linux/amd64" |
    jq '{filename,protocols,shasum}'
done
```

Compare release tags with the linked license commits using the GitHub API `repos/{owner}/{repo}/commits/{tag}` field `sha`. Read the five resource pages at that provider revision and inspect their import sections. Both registries returned protocol 5.0 and `terraform-provider-incus_1.2.1_linux_amd64.zip` with advertised SHA-256 `d70b27247cafd2b9be6e904733a7cdf681e5a1222ccfc6a9646401f518d277fe`. This compares metadata only.

For offline runs stage verified CLI and provider archives, signed checksum material, platform-specific dependency locks, local modules, OS packages and the image by fingerprint. Configure only a filesystem mirror for the corresponding registry address ([Terraform](https://developer.hashicorp.com/terraform/cli/config/config-file), [OpenTofu](https://opentofu.org/docs/cli/config/config-file/)). Disable update checks and deny egress. Require clean initialization and planning without network fetches. No binary verification, offline initialization, engine execution, live Incus or service qualification was performed.
