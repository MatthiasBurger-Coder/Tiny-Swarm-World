#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
exec </dev/null
export LC_ALL=C

# The fixture mutates only the dedicated, disposable qualification guest.
test "$(systemd-detect-virt --vm)" = kvm
test "$(hostname)" = tsw-incus78-qualification
test "$(id -u)" = 0
test -d evidence
exec > >(tee evidence/transcript.log) 2>&1
trap 'rc=$?; set +x; printf "fixture exit=%s\n" "$rc"; exit "$rc"' EXIT
set -x

port=61578
project=default
manager=tsw-78-fixture
profile=tsw-78-listener
base=docker-swarm
image=bb8bbef5b81dbbc7f665eb12172f06d54aef055327f1b4381767bf8c7b18fe66
watch='( sport = :61578 or sport = :10001 or sport = :80 or sport = :443 or sport = :16080 or sport = :16081 )'

query() { incus --force-local query "$1"; }
save_inventory() {
  local stage="$1" path
  for path in projects profiles instances networks storage-pools images; do
    query "/1.0/$path?recursion=1&project=$project" | jq -S 'map(del(.last_used_at)) | sort_by(.name // .fingerprint)' > "evidence/$stage-$path.json"
  done
}
read_listeners() {
  local stage="$1"
  ss -H -O -4 -ltnp "$watch" > "evidence/$stage-IPv4.txt"
  ss -H -O -6 -ltnp "$watch" > "evidence/$stage-IPv6.txt"
  ip -j route show table all | jq -S 'map(del(.expires)) | sort_by(.dst, .dev, .table)' > "evidence/$stage-routes4.json"
  ip -j -6 route show table all | jq -S 'map(del(.expires)) | sort_by(.dst, .dev, .table)' > "evidence/$stage-routes6.json"
  sha256sum "evidence/$stage-IPv4.txt" "evidence/$stage-IPv6.txt"
}
assert_clear() {
  test ! -s "evidence/$1-IPv4.txt"
  test ! -s "evidence/$1-IPv6.txt"
}
save_container() {
  query "/1.0/instances/$manager?project=$project" > "evidence/$1-container.json"
}

uname -r > evidence/kernel.txt
incus --force-local version | tee evidence/incus-version.txt
diff -u <(printf 'Client version: 7.8\nServer version: 7.8\n') evidence/incus-version.txt
test "$(dpkg-query -W -f='${Version}' incus)" = 1:7.8-ubuntu26.04-202612181627
query /1.0 | jq '{api_version, auth, public, environment:(.environment|{server,server_version,server_clustered,project})}' > evidence/incus-server.json
jq -e '.auth=="trusted" and .public==false and .environment.server_clustered==false' evidence/incus-server.json
incus --force-local image info "$image" > evidence/image.txt

save_inventory before
jq -e 'length == 0' evidence/before-instances.json
read_listeners before
assert_clear before

incus --force-local profile create "$profile" --project "$project"
incus --force-local profile device add "$profile" fixture-proxy proxy bind=host \
  listen="tcp:127.0.0.1:$port" connect=tcp:127.0.0.1:8080 nat=false proxy_protocol=false --project "$project"
query "/1.0/profiles/$profile?project=$project" > evidence/profile-created.json
jq -e --arg port "$port" '.used_by == [] and .devices == {"fixture-proxy":{"bind":"host","connect":"tcp:127.0.0.1:8080","listen":("tcp:127.0.0.1:"+$port),"nat":"false","proxy_protocol":"false","type":"proxy"}}' evidence/profile-created.json
read_listeners profile-created
assert_clear profile-created

incus --force-local init "$image" "$manager" --project "$project" --profile "$base" --profile "$profile" \
  --storage default --network tsw-78-bridge
save_container initialized
jq -e --arg base "$base" --arg profile "$profile" --arg image "$image" \
  '.status=="Stopped" and .status_code==102 and .profiles==[$base,$profile] and .config["volatile.base_image"]==$image and (.config["volatile.uuid"]|length)==36' evidence/initialized-container.json
jq -e --slurpfile profile evidence/profile-created.json \
  '.expanded_devices == (.devices + $profile[0].devices)' evidence/initialized-container.json
fixture_uuid=$(jq -er '.config["volatile.uuid"]' evidence/initialized-container.json)
read_listeners initialized
assert_clear initialized

incus --force-local start "$manager" --project "$project"
save_container started
jq -e --arg uuid "$fixture_uuid" '.status=="Running" and .status_code==103 and .config["volatile.uuid"]==$uuid' evidence/started-container.json
diff -u <(jq -S '.expanded_devices' evidence/initialized-container.json) <(jq -S '.expanded_devices' evidence/started-container.json)
query "/1.0/instances/$manager/state?project=$project" | jq '{status,status_code,pid}' > evidence/started-state.json
read_listeners started
test ! -s evidence/started-IPv6.txt
listener_pid=$(python3 - evidence/started-IPv4.txt "$port" <<'PY'
import re
import sys
from pathlib import Path
lines = Path(sys.argv[1]).read_text().splitlines()
assert len(lines) == 1
assert lines[0].split()[3] == '127.0.0.1:' + sys.argv[2]
pids = set(re.findall(r'pid=([0-9]+)', lines[0]))
assert len(pids) == 1
print(pids.pop())
PY
)
daemon_pid=$(systemctl show incus.service -p MainPID --value)
container_pid=$(jq -er .pid evidence/started-state.json)
python3 -I -B listener-process-probe.py "$listener_pid" "$daemon_pid" "$container_pid" > evidence/listener-process.json
jq -e --argjson proxy "$listener_pid" --argjson daemon "$daemon_pid" --argjson container "$container_pid" \
  'keys==["daemon","listener","manager"] and .listener.pid==$proxy and .daemon.pid==$daemon and .manager.pid==$container' evidence/listener-process.json

incus --force-local exec "$manager" --project "$project" -- sh -ec "$(cat responder.sh)"
curl --noproxy '*' -fsS --max-time 6 "http://127.0.0.1:$port/" > evidence/http-response.txt
cmp expected-response.txt evidence/http-response.txt

incus --force-local stop "$manager" --project "$project" --timeout 20
save_container stopped
jq -e --arg uuid "$fixture_uuid" '.status=="Stopped" and .status_code==102 and .config["volatile.uuid"]==$uuid' evidence/stopped-container.json
read_listeners stopped
assert_clear stopped

incus --force-local delete "$manager" --project "$project"
query "/1.0/profiles/$profile?project=$project" > evidence/profile-before-deletion.json
jq -e '.used_by==[]' evidence/profile-before-deletion.json
diff -u <(jq -S .devices evidence/profile-created.json) <(jq -S .devices evidence/profile-before-deletion.json)
incus --force-local profile delete "$profile" --project "$project"
read_listeners cleaned
assert_clear cleaned
save_inventory after
for item in projects profiles instances networks storage-pools images; do
  diff -u "evidence/before-$item.json" "evidence/after-$item.json"
done
diff -u evidence/before-routes4.json evidence/cleaned-routes4.json
diff -u evidence/before-routes6.json evidence/cleaned-routes6.json
printf 'PASS isolated native Linux listener fixture\n'
