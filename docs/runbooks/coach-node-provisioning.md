# Coach Node Provisioning — Raspberry Pi 5

Brings up the always-on coach node (ADR-013): Raspberry Pi OS + Docker
running the `deploy/coach` stack (Home Assistant, Mosquitto, Postgres,
rvc-bridge, astrocyte API).

> **Superseded plan note:** the original §12A coach plan was Home Assistant
> OS + InfluxDB on this Pi. Both are superseded: the Pi also runs the
> astrocyte stack, so HA runs as a *container* (ADR-011), and time-series
> lives in Postgres + HA long-term statistics, not InfluxDB (ADR-012).

## Prerequisites — the coach network ⚠️ install-blocking

A coach LAN must exist before this runbook works. Requirements:

- A router in the coach (Starlink + cellular WAN); vendor/model is the
  owner's choice.
- **DHCP reservations or static IPs** for: the Pi, the **Victron Cerbo GX**
  (HA's `victron_gx` integration needs to reach it), and the i9 GPU
  workstation.
- The Pi and the i9 join the tailnet (below); the Cerbo only needs LAN.

## 1. Base OS

Pi 5 (8 GB) in the Argon NEO 5 case (thermal pads seated), Samsung PRO
Endurance SD. Flash **Raspberry Pi OS Lite (64-bit)** with Raspberry Pi
Imager (enable SSH, set user). Then:

```bash
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y can-utils curl git
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
```

> SD endurance: the recorder is tuned in the shipped HA config
> (`commit_interval: 30`, `purge_keep_days: 30`). If write wear becomes a
> problem, the Argon NEO 5 NVMe variant is the tracked hardware follow-up.

## 2. Tailscale (host-level, ADR-013)

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up            # a hosted tailnet: sign in when it asks
tailscale ip -4              # -> ASTROCYTE_API_HOST in .env
```

With your own control plane instead ([vps-headscale.md](vps-headscale.md)), join
with `sudo tailscale up --login-server https://<your-headscale-host> --authkey
<preauth-key>`. Either will do (ADR-005's amendment of 2026-12-17).

## 3. SocketCAN interface (systemd)

`/etc/systemd/system/can0.service` — listen-only until TX validation
([rv-can-tap-install.md](rv-can-tap-install.md)):

```ini
[Unit]
Description=RV-C CAN interface (listen-only)
BindsTo=sys-subsystem-net-devices-can0.device
After=sys-subsystem-net-devices-can0.device

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/sbin/ip link set can0 up type can bitrate 250000 listen-only on
ExecStop=/usr/sbin/ip link set can0 down

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now can0.service
```

## 4. The coach stack

```bash
git clone https://github.com/astrocyte-project/astrocyte.git && cd astrocyte/deploy/coach
cp .env.example .env   # fill in: see comments in the file
docker compose up -d
```

Fill `.env` in this order:

1. `POSTGRES_PASSWORD` (`openssl rand -hex 16`), `ASTROCYTE_API_TOKEN`
   (`openssl rand -hex 32`), `ASTROCYTE_API_HOST` (the tailnet IP from step 2).
2. Start the stack once with `ASTROCYTE_HA_TOKEN` blank → HA comes up →
   complete onboarding at `http://<pi>:8123`.
3. In HA: create a **long-lived access token** (profile → Security) → put it
   in `.env` → `docker compose up -d` again.

## 5. HA integrations (interactive, once)

- **MQTT**: Settings → Devices & Services → Add → MQTT → `127.0.0.1:1883`.
  RV-C devices appear as the bridge discovers them.
- **Victron GX**: Add → Victron GX → the Cerbo's LAN address. First enable
  MQTT on the Cerbo: GX device → Settings → Services → **MQTT on LAN (SSL +
  plaintext)**. Battery/solar (and the GX Tank 140 fuel sensor, see
  [rv-fuel-monitoring.md](rv-fuel-monitoring.md)) flow in automatically.
- **Companion app** on your phone (over the tailnet) — this is the delivery
  channel for alarms and pending-approval notifications (ADR-014).
- Harden Mosquitto: `config/mosquitto.conf` → `mosquitto_passwd`, set
  `allow_anonymous false`, fill `MQTT_USERNAME`/`MQTT_PASSWORD` in `.env`.
- **Deployment-specific config comes from your own inventory repo.** The stack ships
  `*.example.*` files and falls back to them, but a real coach supplies its own via
  `.env` — the instance map, dashboard, automations, HA packages and the energy-prefs
  entity ids:

  ```bash
  RVC_INSTANCE_MAP=/path/to/inventory/coach/rvc-instances.yml
  HA_DASHBOARD=/path/to/inventory/coach/homeassistant/coach-overview.yaml
  HA_AUTOMATIONS=/path/to/inventory/coach/homeassistant/automations.yaml
  HA_PACKAGES=/path/to/inventory/coach/homeassistant/packages
  ASTROCYTE_ENERGY_PREFS=/config/energy_prefs.json   # inside the api container
  ```

  Which instance drives which fixture, and which entity ids a dashboard addresses, are
  facts about *one coach* — they belong with that coach's records, not in this repo
  (ADR-012). The paths above are the only coupling.

  The same rule covers the scalar values that *address* a deployment, so no shipped
  file has to be edited on the node:

  ```bash
  COACH_ID=refcoach                  # this coach's identifier
  COACH_ROUTER_ADDR=192.0.2.1:9100   # substituted into scrape.yml
  VM_LONGTERM_ADDR=192.0.2.21:8428   # vmagent's second, independent write queue
  ```

  Note what is **not** here: the `host="coach-router"` label. The scrape config pins
  it regardless of what the router is called locally, and every WAN dashboard query
  keys on it. Localising that label is a silent break — the panels still render, they
  just match nothing.

- **Dashboards**: the curated **Coach** dashboard (home / lights / climate /
  power / tanks / system) is a YAML dashboard mounted from
  `HA_DASHBOARD` (default `config/homeassistant/coach-overview.example.yaml`) — it appears in the sidebar
  automatically. Its cards address entities by id, and HA derives those ids from
  the names in the instance map (`RVC_INSTANCE_MAP`), so **after editing a fixture or zone
  name in that map, retire the old entities before restarting the bridge** — HA
  freezes an entity_id at first registration and would otherwise keep it:

  ```bash
  # 1. retire the retained discovery, then bring the bridge back
  docker compose stop rvc-bridge
  docker compose run --rm rvc-bridge astro-rvc-bridge --reset-discovery
  docker compose up -d --force-recreate rvc-bridge

  # 2. move the ids HA restored from its deleted-entity cache (see below)
  docker compose exec -T api python - < config/homeassistant/rename_entities.py
  docker compose exec -T api python - < config/homeassistant/rename_entities.py --apply
  ```

  **Step 2 is not optional.** HA keeps a `deleted_entities` record keyed by
  `unique_id` and restores the *old* entity_id when that unique_id reappears, so
  after the reset the entities come back under their previous names however many
  times discovery is republished. `rename_entities.py` moves them through the
  entity registry; run it without `--apply` first to see the plan, and `--show`
  to audit what every RV-C entity currently resolves to.

  The reset clears only `homeassistant/device/rvc_<coach_id>_*` configs; the
  Victron and other integrations are untouched. Recorder history under the old
  ids is dropped, which is why it is a deliberate step and not automatic.

  **Reset while the coach bus is awake.** Sensor devices are rediscovered from
  observed frames, so on a sleeping bus they stay missing until it next wakes
  (the v0.3.4 deploy went from 690 entities to 257 this way). Retained
  `rvc/state/#` topics survive, so values return with the entities. Re-run
  `rename_entities.py --apply` after the bus wakes to move the ids of devices
  that re-registered late.

  The **native Energy dashboard** (`/energy`)
  is WebSocket-configured, so run it once after the Victron entities exist
  (energy prefs live in HA's `.storage`, not git):

  ```bash
  docker compose exec -T api python - < config/homeassistant/energy_prefs.py
  ```

  Edit the entity ids in that script if the Cerbo's device ids differ from the
  reference coach.

## 6. Verify

```bash
curl http://$(tailscale ip -4):8000/health           # {"status":"ok"}
docker compose exec mosquitto mosquitto_sub -t 'rvc/state/#' -v -W 10
uv run aios rv status   # or: docker compose exec api aios rv status
```

Optional profiles: `--profile apps` (NextCloud), `--profile local-llm`
(small Ollama — watch memory; 8 GB is tight with everything resident),
`--profile observability` (VictoriaMetrics + Grafana), and the front door,
`--profile proxy --profile portal` (§8).

**Home Assistant from its entry.** A node that runs Home Assistant with `aios services
start` ([service entries](../service-entries.md)) sets `HA_REPLICAS=0` in `.env`: the next
`docker compose up -d` stops and removes the stack's container, and never makes it again.
Do that first, because only one of the two can have port 8123. Its volume `ha_config` stays,
the rest of the stack goes on, and the bridge, the API and the front door find the other one
at the same address.

## 7. WAN gateway quality poller (systemd user timer)

The gateway panels on the **"Coach WAN & Segments"** Grafana dashboard
(`--profile observability`) are fed by
[`deploy/coach/bin/coach-gw-metrics.py`](../../deploy/coach/bin/coach-gw-metrics.py),
which polls the OPNsense router's dpinger results over its API and pushes
`coach_gateway_{delay_ms,stddev_ms,loss_ratio,up}` into VictoriaMetrics.
It runs on the Pi rather than the router to keep a second agent off the
firewall.

First create a dedicated OPNsense API user (e.g. `svc-metrics`) holding
**only** the `page-system-gateways` privilege — the poller must not carry
credentials that could reconfigure the firewall — and save its key/secret
to `~/.config/opnsense-metrics-apikey.txt` (mode 600, two lines: key then
secret; the downloaded `key=`/`secret=` prefixes are fine). Then:

```bash
cp deploy/coach/bin/coach-gw-metrics.py ~/bin/
cp deploy/coach/systemd/coach-gw-metrics.{service,timer} ~/.config/systemd/user/
# The router's address is an input, never baked into the script or the unit:
printf 'COACH_ROUTER_URL=https://<router mgmt addr>\n' > ~/.config/coach-gw-metrics.env
chmod 600 ~/.config/coach-gw-metrics.env
systemctl --user daemon-reload
systemctl --user enable --now coach-gw-metrics.timer
loginctl enable-linger $USER   # required — otherwise the timer dies at logout, silently
```

The poller exits non-zero with `pass --router or set COACH_ROUTER_URL` if that
file is missing, so a skipped step fails visibly rather than polling nothing.
To override per-invocation (e.g. for `--dry-run`), pass `--router https://<addr>`.

Verify with `--dry-run` before trusting the dashboard: it prints the exact
metric names, and a panel on a wrong name renders **empty, not an error**
(loss is `coach_gateway_loss_ratio`, a 0–1 ratio — there is no `_loss_pct`).
vmagent re-reads `scrape.yml` every 60 s (`-promscrape.configCheckInterval=60s`),
so a change to it needs no restart. One deployment trap: after any upstream
change on the WAN2 device,
restart dpinger on the router (`pluginctl -s dpinger restart`) or its pinned
ICMP flow can report a working path as 100 % loss.

## 8. The front door (optional: `--profile proxy --profile portal`)

One name for the node's pages, over HTTPS, from every trusted machine and over
the tailnet — no SSH tunnel. Decision and reasoning:
[ADR-015](../adr/ADR-015-ingress-and-tls.md).

`<domain>` is the portal (Homepage). Every other page, Grafana and Home Assistant
included, is `<name>.<domain>` once a service entry says who may reach it and who signs
people in (§8.7). Home Assistant's own `:8123` keeps working as before.

The API and VictoriaMetrics are **not** published, on purpose.

### 8.1 Try it on the node first

With nothing set in `.env` the front door is on `https://localhost`, for this
node alone, under Caddy's own certificate authority:

```bash
docker compose --profile proxy --profile portal up -d
curl -k https://localhost/ -o /dev/null -w '%{http_code}\n'   # 200
```

### 8.2 Choose the name and where it resolves

Pick a domain you control, say `portal.example.com`. Clients must resolve it,
and every name under it, to an address of this node:

- **On the tailnet:** a public DNS record for `portal.example.com` and
  `*.portal.example.com` pointing at the node's tailnet address
  (`tailscale ip -4`). The address is private, so the record leaks nothing
  reachable, and it works wherever the tailnet does.
- **On the LAN:** have the LAN's own resolver answer the same two names with the
  node's LAN address, so local clients do not depend on the tailnet.

DNS-only records: do not route them through a CDN proxy.

### 8.3 Choose the certificate mode

- **`internal`** — no account, no token. Every client has to trust Caddy's root:

  ```bash
  docker compose exec caddy cat /data/caddy/pki/authorities/local/root.crt
  ```

- **`cloudflare`** — Let's Encrypt by DNS-01, a certificate clients already
  trust. Create an API token limited to **Zone → Zone → Read** and
  **Zone → DNS → Edit** on that one zone, used for nothing else. Rehearse
  against staging first (`ASTROCYTE_PROXY_ACME_CA`, see `.env.example`): you
  should see `certificate obtained successfully` twice in `docker compose logs
  caddy`, once for the name and once for the wildcard. Then remove the staging
  line and `docker compose --profile proxy up -d` again.

  Cloudflare cannot limit a token to one record, so this token can edit the
  whole zone. If that is too much, point `_acme-challenge.<domain>` at a
  throwaway zone with a CNAME and scope the token to that zone.

### 8.4 Fill in `.env`

```bash
ASTROCYTE_PROXY_DOMAIN=portal.example.com
ASTROCYTE_PROXY_BIND="192.0.2.10 100.64.0.10"     # LAN address, tailnet address
ASTROCYTE_PROXY_ALLOW="192.0.2.0/24 100.64.0.0/10"
ASTROCYTE_PROXY_TLS=cloudflare
ASTROCYTE_PROXY_DNS_TOKEN=...
ASTROCYTE_CADDY_IMAGE=ghcr.io/astrocyte-project/astrocyte-caddy:<release>
GRAFANA_ROOT_URL=https://grafana.portal.example.com/
```

- **`ASTROCYTE_PROXY_BIND` is never `0.0.0.0`.** Name the addresses. Leave the
  management network's address out unless you mean to publish there.
- **`ASTROCYTE_PROXY_ALLOW`** is the second lock: a client outside it gets 403
  even if a firewall rule is later loosened. Unset, it is every private, tailnet
  and unique-local range; narrowing it to your own is better.

### 8.5 ⚠️ A listen address that comes up late

**If any address in `ASTROCYTE_PROXY_BIND` is absent when Caddy starts, Caddy
does not start at all** — not on that address, and not on the others. A tailnet
address is absent for the first seconds of every boot, and for good if the
tailnet is ever down. Without the setting below, the tailnet being down takes
the LAN side of the front door down with it.

Allow binding an address before it exists:

```bash
echo 'net.ipv4.ip_nonlocal_bind = 1' | sudo tee /etc/sysctl.d/90-astrocyte-proxy.conf
sudo sysctl --system
```

Caddy then starts regardless, serves each address as soon as it appears, and
keeps serving the others when one goes away. This is a host setting: compose
cannot apply it to a host-networked container.

### 8.6 Start and verify

```bash
docker compose --profile observability --profile proxy --profile portal up -d

curl -s -o /dev/null -w '%{http_code}\n' https://portal.example.com/     # 200
curl -s -o /dev/null -w '%{http_code}\n' https://ha.portal.example.com/  # 404 until §8.7
```

Then check what must **not** answer:

- from a machine outside `ASTROCYTE_PROXY_ALLOW` (a guest network): 403, or no
  connection at all if the firewall is already in the way;
- `curl -k https://<node address>/` by address: a TLS error, no site;
- `curl -s -o /dev/null -w '%{http_code}' -X POST
  http://127.0.0.1:2375/containers/x/stop` on the node: 403 — the socket proxy
  answers container reads and nothing else.

### 8.7 Publish the pages, and make the portal yours

The shipped portal describes one node and links to nothing. Yours can list everything
the site runs: put the five files (`bookmarks.yaml`, `docker.yaml`, `services.yaml`,
`settings.yaml`, `widgets.yaml`) with the rest of your site's configuration and
set `ASTROCYTE_PORTAL_CONFIG` to that directory. Do not edit the copies in this
checkout — the node's tree should stay clean, so that `git status` there means
something.

A link on the page is opened by someone's browser on another machine, so it has
to be a name that machine resolves: never `127.0.0.1`.

**From the service entries** (`docs/service-entries.md`): describe what the site runs
in one file, and render both the portal's `services.yaml` and the front door's sites
from it. Start from
[`services.example.yaml`](../../deploy/coach/config/services.example.yaml): keep
`home-assistant` and `grafana`, the two pages this stack brings, delete the rest, and
set `domain` to `ASTROCYTE_PROXY_DOMAIN` and `networks` to your own ranges. Say what is
true today: until Grafana signs people in through OpenID Connect, its entry says
`sign_in: {by: own}`.

Create a directory for the sites and set `ASTROCYTE_PROXY_SITES` to it. Run the `up -d`
of §8.6 once more, so that Caddy gets the directory. From then on, a change is:

```bash
aios services check services.yaml
aios services render front-door services.yaml --output caddy-sites/services.caddy
aios services render portal services.yaml --output homepage/services.yaml
docker compose exec caddy caddy validate --config /etc/caddy/Caddyfile
docker compose exec caddy caddy reload --config /etc/caddy/Caddyfile
```

Then `https://ha.<domain>/` answers 200 and `https://grafana.<domain>/` 200 or 302.

Validate first: Caddy refuses a wrong file and keeps what it is serving, but a
restart with that file in place would leave no front door at all. Homepage reads its
list again by itself.

A site written by hand goes in the same directory
(`config/caddy/sites.d/README.md`). The wildcard certificate already covers every
name.
