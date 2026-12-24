#!/usr/bin/env bash
# Runs the sites rendered from service entries in a real Caddy (#16, ADR-018).
#
#   check_front_door_sites.sh <caddy image> <astrocyte image>
#
# The unit tests read the rendered text; this asks the front door. A page is
# passed on, a client outside an entry's network is refused, a page that waits
# for the front door's sign-in stays closed, and a redirect to the service's own
# address comes back as the front door's. Caddy and the pretend service share one
# container; only a loopback port of this machine is used.
#
# DOCKER=podman runs it against podman.
set -euo pipefail

usage="usage: check_front_door_sites.sh <caddy image> <astrocyte image>"
caddy_image="${1:?$usage}"
astrocyte_image="${2:?$usage}"
docker="${DOCKER:-docker}"
coach="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
domain=portal.example.com
work="$(mktemp -d)"
container=""

cleanup() {
  if [ -n "$container" ]; then "$docker" rm -f "$container" >/dev/null 2>&1 || true; fi
  rm -r -- "$work"
}
trap cleanup EXIT

fail() {
  echo "FAIL: $*" >&2
  if [ -n "$container" ]; then "$docker" logs "$container" 2>&1 | tail -5 >&2; fi
  exit 1
}
ok() { echo "ok    $*"; }

render() { # render <entries file> <directory for the sites>
  mkdir -p "$2"
  "$docker" run --rm -i "$astrocyte_image" aios services render front-door /dev/stdin \
    <"$1" >"$2/sites.caddy" 2>/dev/null || fail "$1 does not render"
  chmod -R a+rX "$2"
}

chmod a+rx "$work"
caddyfile=(-v "$coach/config/caddy/Caddyfile:/etc/caddy/Caddyfile:ro,z")

# --- the example of the guide, as Caddy reads it ------------------------------
render "$coach/config/services.example.yaml" "$work/example"
"$docker" run --rm "${caddyfile[@]}" -v "$work/example:/etc/caddy/sites.d:ro,z" \
  "$caddy_image" caddy validate --config /etc/caddy/Caddyfile >/dev/null 2>&1 \
  || fail "Caddy refuses the sites rendered from services.example.yaml"
ok "Caddy accepts the example's sites"
"$docker" run --rm -v "$work/example:/sites:ro,z" "$caddy_image" \
  caddy fmt /sites/sites.caddy | cmp -s - "$work/example/sites.caddy" \
  || fail "the rendered sites are not formatted as caddy fmt does"
ok "the rendered sites are formatted"

# --- a front door that answers ------------------------------------------------
# `grafana` is one of the names the Caddyfile serves by itself: the entry's own
# rule has to come first.
cat >"$work/entries.yaml" <<YAML
version: 1
domain: $domain
networks:
  here: [127.0.0.0/8, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 169.254.0.0/16]
  elsewhere: [192.0.2.0/24]
machines:
  node: {address: 127.0.0.1}
services:
$(entry() { # entry <name> <port> <reach> <sign-in>
  printf '  %s:\n    name: %s\n    machine: node\n    run_by: own-tool\n' "$1" "$1"
  printf '    address: {by: front-door, name: %s, port: %s, reach: %s}\n' "$1" "$2" "$3"
  printf '    sign_in: {by: %s}\n    backup: {by: none, reason: A test.}\n' "$4"
  printf '    health: {by: page, page: /}\n'
}
entry open 5001 here own
entry moved 5002 here own
entry waiting 5003 here front-door
entry grafana 5004 elsewhere own)
YAML
render "$work/entries.yaml" "$work/sites"

container="$("$docker" run -d -p 127.0.0.1::443 "${caddyfile[@]}" \
  -v "$work/sites:/etc/caddy/sites.d:ro,z" \
  -e "ASTROCYTE_PROXY_DOMAIN=$domain" -e ASTROCYTE_PROXY_BIND=0.0.0.0 \
  -e "ASTROCYTE_PROXY_ALLOW=0.0.0.0/0" "$caddy_image")"
for port in 5001 5003 5004; do
  "$docker" exec -d "$container" caddy respond --listen "127.0.0.1:$port" "the service on $port"
done
"$docker" exec -d "$container" caddy respond --listen 127.0.0.1:5002 --status 302 \
  --header "Location: http://192.0.2.7:5002/login?next=1"
port="$("$docker" port "$container" 443/tcp | head -1 | sed 's/.*://')"

get() { # get <name> <curl write-out format>
  curl -sk --max-time 5 --resolve "$1.$domain:$port:127.0.0.1" -w "$2" \
    "https://$1.$domain:$port/" || true
}
is() { # is <what> <expected> <got>
  [ "$3" = "$2" ] || fail "$1: expected '$2', got '$3'"
  ok "$1"
}

for _ in $(seq 1 40); do
  [ "$(get open '%{http_code}')" = "the service on 5001200" ] && break
  sleep 0.5
done
is "a page is passed on" "the service on 5001 200" "$(get open ' %{http_code}')"
is "a redirect to the service's own address comes back as the front door's" \
  "302 https://moved.$domain/login?next=1" "$(get moved '%{http_code} %header{location}')"
is "a client outside the entry's network is refused, on a built-in name too" \
  " 403" "$(get grafana ' %{http_code}')"
got="$(get waiting ' %{http_code}')"
case "$got" in
  *"the service on"*) fail "a page that waits for sign-in reached its service" ;;
  *" 503") ok "a page that waits for the front door's sign-in is closed" ;;
  *) fail "a page that waits for sign-in: expected 503, got '$got'" ;;
esac
is "a name without an entry is not there" " 404" "$(get nothing ' %{http_code}')"

echo "front door: rendered sites passed"
