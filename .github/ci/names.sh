#!/bin/bash
# Can a container look up a host name on this machine while the grader's network rules are on?
# On some GitHub machines it cannot ("Temporary failure in name resolution"), and then every grading of the
# job fails after the harness has spent its calls. This asks first, in the grader's own network helper.
#   names.sh probe     0 when names resolve; prints one notice with the machine's name-server setup
#   names.sh ensure    probe; if it fails, print details, try three repairs, probe after each; 1 when none helps
HOST=${NAMES_HOST:-generativelanguage.googleapis.com}
SIDE=$(find ~/.local/share/uv/tools/harbor -type d -name harbor-docker-egress-control-sidecar 2>/dev/null | head -1)
say() { local t=$1 b; b=$(cat); b=${b:0:3800}; b=${b//'%'/%25}; b=${b//$'\n'/%0A}; echo "::notice title=names $t::$b"; }

up() {
  docker image inspect names-probe >/dev/null 2>&1 || docker build -q -t names-probe "$SIDE" >/dev/null || return 9
  docker rm -f names-probe >/dev/null 2>&1; docker network rm names-probe >/dev/null 2>&1
  docker network create names-probe >/dev/null &&
  docker run -d --name names-probe --network names-probe --cap-add NET_ADMIN --cap-add NET_RAW \
    -e EGRESS_CONTROL_INITIAL_NETWORK_MODE=allowlist -e EGRESS_CONTROL_INITIAL_ALLOWED_HOSTS="$HOST" \
    --entrypoint /opt/egress-sidecar/entrypoint.sh names-probe >/dev/null || return 9
  for _ in $(seq 40); do docker exec names-probe test -f /tmp/harbor-docker-egress-control-sidecar.ready 2>/dev/null && return 0; sleep 0.5; done
  return 9
}
down() { docker rm -f names-probe >/dev/null 2>&1; docker network rm names-probe >/dev/null 2>&1; }
ask() { docker exec names-probe timeout 12 nslookup "$1" >/dev/null 2>&1; }

probe() {
  up || { echo "the probe itself did not start" | say "$1"; down; return 0; }   # no verdict: do not stop the job for it
  local good=0
  for _ in 1 2 3; do ask "$HOST" && good=$((good + 1)); done
  { echo "$HOST: $good of 3 lookups, network rules on"
    docker exec names-probe cat /etc/resolv.conf | grep -i 'nameserver\|ExtServers\|options'
    echo "host: $(readlink -f /etc/resolv.conf): $(grep -v '^#' /etc/resolv.conf | tr '\n' ';')"
    echo "docker $(docker version -f '{{.Server.Version}}'), $(docker info -f '{{json .FirewallBackend}}'), kernel $(uname -r)"; } 2>&1 | say "$1"
  [ "$good" -ge 2 ]; local rc=$?
  [ $rc -eq 0 ] && down
  return $rc
}

details() {
  { echo "--- with the rules on"; docker exec names-probe timeout 12 nslookup "$HOST" 2>&1 | tail -4
    docker exec names-probe network-policy rules 2>&1 | head -30
    docker exec names-probe network-policy allow-all >/dev/null 2>&1
    echo "--- with the rules off"; docker exec names-probe timeout 12 nslookup "$HOST" 2>&1 | tail -4
    echo "--- on the host"; getent hosts "$HOST" | head -2; resolvectl status 2>&1 | head -14
    cat /run/systemd/resolve/resolv.conf 2>/dev/null | grep -v '^#'; cat /etc/docker/daemon.json 2>/dev/null
    echo "--- docker"; sudo journalctl -u docker --no-pager -n 400 2>/dev/null | grep -i 'resolver\|dns\|error' | tail -8 | cut -c1-260; } 2>&1 | say details
}

ensure() {
  probe "at the start" && return 0
  details; down
  sudo systemctl restart docker; sleep 3
  probe "after a restart of docker" && return 0; down
  printf 'nameserver 127.0.0.53\nnameserver 168.63.129.16\n' | sudo tee /tmp/rc >/dev/null; sudo rm -f /etc/resolv.conf; sudo cp /tmp/rc /etc/resolv.conf
  sudo systemctl restart docker; sleep 3
  probe "after naming both servers" && return 0; down
  printf 'nameserver 8.8.8.8\nnameserver 1.1.1.1\n' | sudo tee /etc/resolv.conf >/dev/null
  sudo systemctl restart docker; sleep 3
  probe "after naming public servers" && return 0; down
  return 1
}

case "${1:-probe}" in probe) probe "${2:-now}"; rc=$?; down; exit $rc ;; ensure) ensure ;; esac
