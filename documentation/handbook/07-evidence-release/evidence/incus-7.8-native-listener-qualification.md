# Incus 7.8 native Linux listener qualification

The independently reviewed run on 2026-12-20 qualified the exact Incus client
and server pair `7.8/7.8` for the scoped manager profile on native Linux.
The isolated KVM guest used Ubuntu 26.04, the Zabbly build
`1:7.8-ubuntu26.04-202612181627` and an Alpine 3.21 container image with
fingerprint `bb8bbef5b81dbbc7f665eb12172f06d54aef055327f1b4381767bf8c7b18fe66`.

The fixture observed no listener before container start. The running container
had one attributable TCP listener on `127.0.0.1:61578`, with no IPv6 or wildcard
listener. The production process probe proved the listener executable,
credentials and namespace relationship. The HTTP response matched the run
nonce. After stop and deletion, no watched listener remained and the project,
profile, instance, network, storage pool, image identity and routing inventories
matched the baseline. The native Linux run did not cover WSL2 or full Swarm
deployment.

- Fixture source is [incus_78_listener_fixture.sh](../../../../modules/tsw_core/tools/linux/qualification/incus_78_listener_fixture.sh)
  at commit `b4eab50a76c3d44ef416f20a43e3b408a80950c8`.
- Fixture SHA-256 is `e47958d35dce872985778a4a1017a21a508dadbb4b0a6b5214a370afb5394878`.
- The protected rerun manifest SHA-256 is `0c20d7422824a10d7ecec6a7718bba3310bf22377f7f4c1f7ba4bf4f3ca90c94`.
- The separate read-only reviewer verified the fixture, exact version pair,
  listener and cleanup evidence, and the native Linux restriction.

The [profile capability matrix](../../../../modules/tsw_core/infra/config/incus-profile-capabilities.json)
keeps this evidence scoped to native Linux. A subsequent
[Ubuntu 24.04 amd64 WSL2 trial](incus-7.8-wsl-listener-qualification.md)
has a separate host entry and fixture.
