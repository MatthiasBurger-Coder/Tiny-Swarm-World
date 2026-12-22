#!/usr/bin/env bash
# Run only in a dedicated WSL2 guest, inside a transient private network and mount namespace.
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
exec </dev/null
trap 'printf "error line %s\n" "$LINENO"' ERR
test "$(id -u)" = 0
grep -qi microsoft-standard-wsl2 /proc/sys/kernel/osrelease
. /etc/os-release
test "$ID:$VERSION_ID" = ubuntu:24.04
test "$(stat -Lc %i /proc/self/ns/user)" = "$(stat -Lc %i /proc/1/ns/user)"
for ns in net mnt; do
    test "$(stat -Lc %i /proc/self/ns/$ns)" != "$(stat -Lc %i /proc/1/ns/$ns)"
done
test "$(ip -o link show | cut -d: -f2)" = ' lo'
test "$(stat -c %u:%a .)" = 0:700
test "$(pwd -P)" = "$PWD"
test "$(dirname "$PWD")" = /root
test ! -S /var/lib/incus/unix.socket
test ! -e /run/incus/unix.socket
test -z "$(pgrep -x incusd || :)"
# Cross-check the signed noble/stable index independently of the download step.
check_deb() {
    local package=$1 digest=$2
    local -a files=(debs/"${package}"_*_amd64.deb)
    test "${#files[@]}" -eq 1
    test "$(sha256sum "${files[0]}" | cut -d' ' -f1)" = "$digest"
    test "$(dpkg-deb -f "${files[0]}" Version)" = 1:7.8-ubuntu24.04-202612181622
}
check_deb incus 358eb7f9174319846c704ff3ce8f6777e46158dd3a5e3e986de4cd9953537a6a
check_deb incus-base 97fd9b2a0fd81b2e54380b0b8a33f961cd444e7b68a748ed6f450a4b03c00479
check_deb incus-client d852beec6a3d6947da8fc8c8e0273400c5531d0e439a67d9648e22baedf86dc7
image=bb8bbef5b81dbbc7f665eb12172f06d54aef055327f1b4381767bf8c7b18fe66
test "$(cat incus.tar.xz rootfs.squashfs | sha256sum | cut -d' ' -f1)" = "$image"
echo 'a86923dda79b3375dd2aa7e5e291ffb2cdb61bac07d0564d1464faa5dea835c4  trusted_process.py' | sha256sum -c -
mount --make-rprivate /
run=$(mktemp -d "$PWD/trial.XXXXXXXX")
# The container's mapped root needs traversal. Never relax the evidence directory.
mount -t tmpfs -o mode=0711,size=1G tmpfs /mnt
export INCUS_DIR=/mnt/incus INCUS_CONF="$run/config"
mkdir -m 0711 "$INCUS_DIR"
mkdir "$INCUS_CONF"
exec >"$run/fixture.log" 2>&1
trap 'printf "error line %s\n" "$LINENO"; cp -n "$INCUS_DIR/logs/tsw-78-fixture/lxc.log" "$run/lxc.log" 2>/dev/null || :' ERR
for tree in usr opt; do
    mount -t overlay overlay -o "lowerdir=$PWD/packages/$tree:/$tree" "/$tree"
done
# Keep root's client cache and the daemon's transient paths inside the trial.
export HOME="$run"
ip link set lo up
cli() { incus --force-local "$@"; }
query() { cli query "$1"; }
inventory() {
    local resource
    for resource in projects profiles instances networks storage-pools images; do
        query "/1.0/$resource?recursion=1&project=default" |
            jq -S 'map(del(.last_used_at)) | sort_by(.name // .fingerprint)' > "$run/$1-$resource"
    done
    for af in -4 -6; do
        ip -j "$af" route show table all | jq -S 'map(del(.expires)) | sort_by(.dst,.dev,.table)' > "$run/$1-$af"
    done
}
listeners() {
    local watch='( sport = :61578 or sport = :10001 or sport = :80 or sport = :443 or sport = :16080 or sport = :16081 )'
    ss -H -O -4 -ltnp "$watch" > "$run/$1-v4"
    ss -H -O -6 -ltnp "$watch" > "$run/$1-v6"
    test ! -s "$run/$1-v6"
    if [[ $1 != started ]]; then test ! -s "$run/$1-v4"; fi
}

# A container can use its own cgroup. Stop only the instance created by this trial.
cleanup() {
    if [[ -n ${uuid:-} && -S $INCUS_DIR/unix.socket ]] &&
       query "/1.0/instances/$name" | jq -e --arg uuid "$uuid" '.config["volatile.uuid"]==$uuid and .status=="Running"' >/dev/null; then
        cli stop "$name" --timeout 90
    fi
}
trap cleanup EXIT
# Use the packaged service's normal creation mask only for the isolated daemon.
(umask 022; exec env LD_LIBRARY_PATH=/opt/incus/lib PATH="/opt/incus/bin:$PATH" HOME="$INCUS_DIR" \
    INCUS_LXC_HOOK=/opt/incus/share/lxc/hooks INCUS_AGENT_PATH=/opt/incus/agent \
    /opt/incus/bin/incusd) > "$run/daemon.log" 2>&1 &
daemon=$!
for _ in {1..60}; do
    kill -0 "$daemon"
    if test -S "$INCUS_DIR/unix.socket" && cli version > "$run/version" 2>/dev/null; then break; fi
    sleep 1
done
test -S "$INCUS_DIR/unix.socket"
test "$(readlink /proc/$daemon/ns/net)" = "$(readlink /proc/self/ns/net)"
diff -u <(printf 'Client version: 7.8\nServer version: 7.8\n') "$run/version"
query /1.0 | jq -e '.auth=="trusted" and .public==false and .environment.server_clustered==false'
cli storage create default dir
cli network create tsw-78-bridge ipv4.address=none ipv6.address=none
cli profile create docker-swarm
cli image import incus.tar.xz rootfs.squashfs
cli image info "$image" > "$run/image"
inventory before
jq -e 'length == 0' "$run/before-instances"
listeners before
name=tsw-78-fixture
profile=tsw-78-listener
cli profile create "$profile"
cli profile device add "$profile" fixture-proxy proxy bind=host listen=tcp:127.0.0.1:61578 \
    connect=tcp:127.0.0.1:8080 nat=false proxy_protocol=false
query "/1.0/profiles/$profile" > "$run/profile"
jq -e '.used_by == [] and .devices == {"fixture-proxy":{"bind":"host","connect":"tcp:127.0.0.1:8080","listen":"tcp:127.0.0.1:61578","nat":"false","proxy_protocol":"false","type":"proxy"}}' "$run/profile"
listeners profile
cli init "$image" "$name" --profile docker-swarm --profile "$profile" --storage default --network tsw-78-bridge
query "/1.0/instances/$name" > "$run/initialized"
jq -e --arg image "$image" --slurpfile p "$run/profile" '
    .status=="Stopped" and .status_code==102 and .profiles==["docker-swarm","tsw-78-listener"] and
    .config["volatile.base_image"]==$image and (.config["volatile.uuid"]|length)==36 and
    .expanded_devices == (.devices + $p[0].devices)' "$run/initialized"
uuid=$(jq -er '.config["volatile.uuid"]' "$run/initialized")
listeners initialized
cli start "$name"
query "/1.0/instances/$name" | jq -e --arg uuid "$uuid" --slurpfile old "$run/initialized" '
    .status=="Running" and .status_code==103 and .config["volatile.uuid"]==$uuid and
    .expanded_devices==$old[0].expanded_devices'
manager=$(query "/1.0/instances/$name/state" | jq -er '.pid | select(.>0)')
listeners started
python3 -I -B - "$run" "$daemon" "$manager" <<'PY'
import ast, json, pathlib, re, sys
run = pathlib.Path(sys.argv[1])
lines = (run / 'started-v4').read_text().splitlines()
if len(lines) != 1 or lines[0].split()[3] != '127.0.0.1:61578':
    raise RuntimeError('Unexpected listener')
listener, = set(map(int, re.findall(r'pid=([0-9]+)', lines[0])))
source = ast.parse(pathlib.Path('trusted_process.py').read_bytes())
probe, = [ast.literal_eval(node.value) for node in source.body if isinstance(node, ast.Assign)
          and isinstance(node.targets[0], ast.Name) and node.targets[0].id == 'PROBE']
scope = {'__name__': 'fixture'}
exec(probe, scope)
pids = (listener, int(sys.argv[2]), int(sys.argv[3]))
proof = scope['prove'](*pids)
if {key: value['pid'] for key, value in proof.items()} != dict(zip(('listener', 'daemon', 'manager'), pids)):
    raise RuntimeError('Unexpected listener ownership')
(run / 'proof.json').write_text(json.dumps(proof))
PY
nonce=$(cat /proc/sys/kernel/random/uuid)
# Alpine minimal omits httpd. Serve a single request on the manager's actual loopback.
cli exec "$name" -- sh -ec 'test -e /sys/class/net/lo'
# Let OpenRC register its shutdown handler before requesting a graceful stop.
for _ in {1..45}; do
    if cli exec "$name" -- sh -ec 'test "$(rc-status -r)" = default'; then break; fi
    sleep 1
done
test "$(readlink /proc/$manager/ns/net)" != "$(readlink /proc/self/ns/net)"
nsenter --target "$manager" --net -- python3 -I -B - "$nonce" "$run/ready" <<'PY' &
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import sys

class Responder(BaseHTTPRequestHandler):
    def do_GET(self):
        data = sys.argv[1].encode('ascii')
        self.send_response(200)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

with HTTPServer(('127.0.0.1', 8080), Responder) as server:
    server.timeout = 10
    Path(sys.argv[2]).touch()
    server.handle_request()
PY
responder=$!
for _ in {1..50}; do
    test ! -f "$run/ready" || break
    sleep 0.1
done
test "$(readlink /proc/$responder/ns/net)" = "$(readlink /proc/$manager/ns/net)"
curl -q --noproxy '*' -fsS --max-time 6 http://127.0.0.1:61578/ > "$run/response"
wait "$responder"
cmp <(printf %s "$nonce") "$run/response"
nsenter --target 1 --net -- ss -H -ltn 'sport = :61578' > "$run/shared"
test ! -s "$run/shared"
cli stop "$name" --timeout 90
query "/1.0/instances/$name" | jq -e --arg uuid "$uuid" '
    .status=="Stopped" and .status_code==102 and .config["volatile.uuid"]==$uuid'
listeners stopped
cli delete "$name"
unset uuid
query "/1.0/profiles/$profile" | jq -e --slurpfile p "$run/profile" '.used_by==[] and .devices==$p[0].devices'
cli profile delete "$profile"
listeners cleaned
inventory after
for item in projects profiles instances networks storage-pools images -4 -6; do
    diff -u "$run/before-$item" "$run/after-$item"
done
cli admin shutdown
wait "$daemon"
printf 'PASS isolated WSL2 7.8 listener fixture\n'
