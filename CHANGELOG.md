# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Package versions are derived from `v*` git tags (see
[ADR-008](docs/adr/ADR-008-dev-tooling-cicd.md)).

## [Unreleased]

## [0.3.10] — 2026-12-24

A small release for a node that moves its Home Assistant out of the coach stack and runs
it from its service entry. Nobody else has anything to do.

### Added

- **The coach stack can leave out its Home Assistant** (#45): `HA_REPLICAS=0` in `.env`,
  for a node that runs it from its service entry. Its volume stays. Left alone, nothing
  changes.

## [0.3.9] — 2026-12-24

Astrocyte can now run applications, not only describe them. A catalog knows six, with
what to back up and how to tell that each is well: Home Assistant, Immich, Miniflux,
Nextcloud, SilverBullet and Vaultwarden. An entry names one and its version, and `aios
services start` brings it up with its database, on the machine it belongs to.

Upgrading starts nothing and moves nothing: the coach stack's own Home Assistant stays
as it is. **One thing to do before upgrading**: the front door no longer has Grafana and
Home Assistant built in, so a node without service entries needs one for each (see
*Changed*).

### Added

- **A catalog of applications** (#15, ADR-019): an entry that says `app: vaultwarden`
  leaves out its name, port, backup, health page and icon, and still says which machine,
  who can reach it and who signs people in. `aios services catalog` lists them, and
  `aios services check` refuses a sign-in that an application does not offer. Entries
  that name no application are unchanged.
- **Astrocyte runs applications from the catalog** (#129, ADR-021), each with its
  database and whatever else it needs. The entry says which `version`; there is no
  default, so an update of Astrocyte never updates an application. `aios services start`
  starts one on the machine it runs on and waits until its health page answers; `stop`,
  `remove`, `status` and `logs` do what they say, and removing keeps the data. Passwords
  between containers are made, and one that a person needs is asked for with `aios
  services secret`.
- **An entry can give an application files of its own** (#45, ADR-021): `files` says where
  the application looks for one and where it is beside the entries, for configuration that
  is kept under version control. Home Assistant is on the machine's own network, and a new
  installation of it trusts the front door from its first start.
- **The platform interface** (#129, ADR-020): one place in the code that runs a service,
  runs a job at its time and keeps a secret, on Linux with Docker Compose and the user's
  own systemd, and in memory for tests. Both pass the same tests, and Ruff refuses
  anything else that starts a program.

### Changed

- **The front door publishes only the portal by itself** (#16). Grafana and Home
  Assistant are no longer built in: each is published by its service entry, with the
  entry's own client ranges, and is gone when the entry is. **Before upgrading** a node
  that has no entries, write those two and set `ASTROCYTE_PROXY_SITES`
  (`docs/runbooks/coach-node-provisioning.md`, §8.7), or `grafana.<domain>` and
  `ha.<domain>` answer 404. The example portal no longer links to them.

## [0.3.8] — 2026-12-23

A deployment can now describe its services in one file. Each entry says where a
service is, who can reach it, who signs people in, what is backed up and how to tell
that it is well. `aios services check` refuses an entry that leaves a decision out, and
`aios services render` writes the front door's sites and the portal's list from the same
file. This is the first part of v0.4; the sign-in and the catalog of applications
follow.

Both images carry the security updates since 0.3.7, and the audits that look for such
advisories now read what ships. Development has moved to the maintainer's GitLab;
releases and images stay on GitHub.

Upgrading changes nothing by itself. A front door site that a deployment supplies now
comes before the built-in Grafana and Home Assistant names.

### Added

- **Service entries: one description per service** (#15, first part): a deployment
  writes one file with its machines and, for each service, its address, sign-in,
  tunnels, backup and health check (ADR-018, `docs/service-entries.md`).
  `aios services check` refuses an entry with no sign-in decision, no backup decision
  or an unknown machine, and lists every problem in plain words; `aios services
  schema` prints the JSON Schema. The example deployment
  (`deploy/coach/config/services.example.yaml`) is checked in CI.
- **The front door's sites and the portal's list, rendered from the service entries**
  (#15, #16): `aios services render front-door` and `aios services render portal`. A
  site answers only the clients of its entry's `reach`. A page that needs the front
  door's sign-in stays closed (503) until that exists (#132). A tile shows whether the
  service's health page answers, on whichever machine it runs. CI runs the rendered
  sites in a real Caddy.
- **`how: mongodb`** in an entry's backup, beside the other databases (#15).
- **A GitLab pipeline** (`.gitlab-ci.yml`), ahead of development moving to
  the maintainer's GitLab: the six checks `ci.yml` runs on GitHub, on
  self-hosted runners, with every tool pinned by SHA-256, and the coach-sim
  e2e as a nightly schedule. The `rvc-vcan` job there fails if its tests
  skip. Releases and images stay on GitHub (`release.yml` unchanged).

### Changed

- **A deployment's own sites come before the front door's built-in names** (#16), so
  that an entry for Grafana or Home Assistant, with its own client ranges, is the one
  that counts.
- **A new direction and order for the project** (#128): Astrocyte is a closed
  bubble for self-hosted services with named tunnels out, and takes in what its
  reference deployment has proven (ADR-016). The milestones from v0.4 on are now
  service entries and sign-in, backups proven by restore, the Ops Agent, unified
  search, and a clean install. Sign-in will be Authelia beside the front door
  (ADR-017). ADR-001, ADR-005, ADR-010 and ADR-013 are amended: Linux first but
  built for other platforms, the tailnet a deployment's choice. The README is
  rewritten to match, and no longer calls comparable projects launchers.

- **Releases are cut on GitLab and pushed to GitHub**
  (`docs/runbooks/release.md`): the release merge request and the signed tag
  here, then `main` and the tag pushed to GitHub as a fast-forward, where
  `release.yml` publishes the images and the release as before.

- **Planning moved to GitLab with the code** (pm-framework's GitLab edition):
  `.gitlab/project.yml`, `.gitlab/labeler.yml` and the issue and merge request
  templates replace the GitHub board's spec and automation. Kinds of work are
  labels, an epic's children are linked issues, and the board is GitLab's.
  ADR-009 is amended; `docs/project-management.md`, CONTRIBUTING and CLAUDE.md
  describe the GitLab process.

- **The checks run on Python 3.14, the Python the image ships**: the lint, type
  check, tests and audits ran on 3.12 while `docker/Dockerfile` builds on 3.14,
  so they did not exercise what ships. `.python-version`, `UV_PYTHON` in
  `.gitlab-ci.yml` and the `python-version` lines in `.github/workflows/ci.yml`
  now say 3.14. The package still supports Python 3.12 and later
  (`requires-python`, ruff's and mypy's targets unchanged). ADR-008 is amended.

### Removed

- **GitHub's project automation**: `.github/project.yml`, `.github/labeler.yml`,
  `.github/labels.md`, the `labeler` and `project-sync` workflows,
  `scripts/project-sync.sh`, the one-off `scripts/triage-backlog.sh` and the
  GitHub board runbook. The GitHub issue and pull request templates stay, for
  issues filed there.
- **Dependabot** (`.github/dependabot.yml`): development moves to the
  maintainer's GitLab, where Renovate opens the dependency updates. ADR-008 is
  amended to say so; `SECURITY.md` and the development guide name Renovate.

### Fixed

- **The example `.env` pins the images of its own release**: the API image was still
  pinned to 0.3.6. A test now holds both pins to the changelog's newest release.
- Docs and comments that had fallen behind the code, each checked against it:
  the bridge does not open the CAN interface listen-only (the host's `can0`
  unit does); the instance map and the coach dashboard are mounted from
  `RVC_INSTANCE_MAP` and `HA_DASHBOARD`, with the example files as defaults;
  vmagent does the scraping and re-reads `scrape.yml` every 60 s; the GPU node
  also holds the coach's long-term metrics store; the fixture-mapping procedure
  is §6a of the CAN tap runbook; the project reconciler does not manage the
  Effort options; and the coach stack's profile list is complete.

### Security

- **The Python audit audits Astrocyte's packages** (#119): `uvx pip-audit` had been
  checking pip-audit's own environment, and passed without reading `uv.lock`.
  `make security` and both pipelines now run `scripts/audit_python.py`, which audits
  every locked package with its hashes and fails when it audits nothing. An advisory
  with no fixed release can be accepted there, with a reason, until a fix exists.
- **The advisories that audit found are fixed**: `fastmcp` 3.4.17 (a policy check a
  transform could bypass, GHSA-7xgj-8392-5q4r), `multidict`, `opentelemetry-api`,
  `banks` and `tinytag`, which are in the image, and `filelock`, `pip` and
  `virtualenv`, which are development tools. FastMCP is held below 4, a major change
  of its own. One is accepted: pillow's ImageMath crash (CVE-2026-137940) has no
  fixed release, and nothing here uses ImageMath.
- **`parse5` in the web development tools is updated** (GHSA-wp8c-jm64-5g84, denial
  of service), which had begun failing the `security` job on every merge request.
  `semver` moves with it (GHSA-rfgr-cjwv-66j6). Neither is in the built web UI.
- **A release ships the system packages of its own day**: both images upgrade
  theirs in the final stage, and a cached build reused that layer. The scan found
  the Caddy image behind a BusyBox fix that way (CVE-2026-124747). The scan and
  `release.yml` now build that stage without the cache.
- **The Caddy image builds with fixed Go libraries** (#109):
  `klauspost/compress` v1.20.2 (CVE-2026-116591, zstd) and `golang.org/x/net`
  v0.64.0 (CVE-2026-97044, CVE-2026-97047), both HIGH, raised past what Caddy
  2.11.9 pins. The Security scan failed on every pull request without them.
- **A web development dependency updated past a critical advisory**
  (cross-spawn, GHSA-ghv9-86vm-4v8m: command injection when spawning batch
  files on Windows), which had begun failing the required `security` job on
  every pull request. It comes in through eslint and is not part of the built
  web UI. Lockfile only; the web UI's lint, type check, tests and build are
  unchanged.
- **The Caddy image takes Alpine's security updates when it is built**
  (`apk upgrade` in its final stage, as the API image does with apt). The
  stock `caddy:2.11.9` image is behind fixes for BusyBox (CVE-2026-140044)
  and OpenSSL (CVE-2026-107494, CVE-2026-124709), which failed the same job's
  image scan one step after the audit. Caddy itself is unchanged. The
  compile is still a cross-build; only that upgrade runs on the target
  architecture, so an arm64 build off an amd64 machine now needs QEMU for it
  (CI and the release workflow already set it up).

## [0.3.7] — 2026-11-27

### Added

- **The coach node has a front door you can reach (`--profile proxy`, #91,
  ADR-015).** The portal existed, but only on `127.0.0.1`, behind an SSH tunnel,
  with links that pointed back at `127.0.0.1` and so worked on one machine.
  Caddy now publishes the node's three human-facing pages over HTTPS: the portal
  at `<domain>`, Grafana at `grafana.<domain>` and Home Assistant at
  `ha.<domain>` (its `:8123` listener is unchanged). It is the only service in
  the stack that listens beyond loopback, and each limit on it defaults to the
  narrow side: it listens only on the addresses `ASTROCYTE_PROXY_BIND` names
  (default loopback), answers only clients inside `ASTROCYTE_PROXY_ALLOW`
  (everyone else gets 403, and an empty list refuses everyone rather than no
  one), and refuses to start on a TLS mode it does not know. Two TLS modes:
  Caddy's own CA, which needs nothing, and Let's Encrypt by DNS-01 through
  Cloudflare, which is what makes a trusted certificate possible for a name that
  resolves to a private address. The API and VictoriaMetrics are deliberately
  not published. Runbook §8 has the steps, including the one host setting a
  late-appearing listen address needs.
- **A Caddy image with the Cloudflare DNS module**, built for amd64 and arm64,
  scanned in CI and published by the release workflow as
  `ghcr.io/astrocyte-project/astrocyte-caddy`. Stock Caddy carries no DNS
  provider modules.
- **CI validates the coach compose file for every profile**, with only the
  variables the default profile requires. Compose interpolates every service
  whatever profile is active, so a hard guard on one profile's variable breaks
  all the others; this is the check that would have caught it the first time.

### Changed

- **The portal's content comes from the deployment.** Its five config files
  mount from `ASTROCYTE_PORTAL_CONFIG`, the way the Home Assistant files already
  do, so a site's page can list everything it runs without that list entering
  this repository. The shipped page is now an example: its links follow the
  proxy's domain, and tiles for things the proxy does not publish carry no link.
- **Homepage 1.6.0 → 2.8.0.** Two upstream changes matter here and are now
  pinned by tests: the image no longer carries a health check, so compose
  defines one (a container with no health state passes any check for "nothing
  unhealthy"), and an unset `HOSTNAME` now binds every interface, which makes
  the existing `HOSTNAME=127.0.0.1` load-bearing.
- **Homepage answers only for the proxy's domain.** `HOMEPAGE_ALLOWED_HOSTS` was
  `*`, which it could afford only while nothing could reach it.
- **Grafana's public address is configurable** (`GRAFANA_ROOT_URL`); the default
  is Grafana's own.

### Fixed

- **`.env.example` named an image tag that does not exist.**
  `ghcr.io/astrocyte-project/astrocyte:0.3.0` was never published under this
  organisation (0.3.6 is the first), so a node set up from the example could not
  pull. It names 0.3.6.
- **The example portal carried a deployment's hostname** in its title and
  greeting.
- **`pre-commit run --all-files` failed on Home Assistant's configuration.** The
  YAML check loaded files strictly and rejected Home Assistant's own tags
  (`!include`, `!env_var`); it now checks syntax only.
- **The vcan integration job no longer depends on the runner's kernel having a
  published `linux-modules-extra` package.** It tries the module first and
  installs the package only if the module is missing, and when neither works it
  fails naming the kernel instead of with a bare apt error.

### Security

- **Homepage no longer runs as root (#73).** It runs as the image's `node` user
  with a tmpfs for the scratch files it insists on writing, and the five managed
  files mounted read-only on top.
- **Homepage no longer holds the Docker socket.** The mount was read-only, which
  protects the socket file, not the API behind it: anything that could make
  Homepage issue Docker API calls had root on the node. A socket proxy on
  loopback now answers container reads and refuses everything else, and is the
  only container that mounts the socket. Tolerable while the page was
  loopback-only; not once other machines can reach it.
- **Caddy runs with a single capability** (`NET_BIND_SERVICE`) and
  `no-new-privileges`.
- **Web dependencies updated past six high-severity advisories** (vite, undici,
  zod), which had begun failing the required `security` job on every pull
  request. Lockfile only; the web UI's lint, type check, tests and build are
  unchanged.
- **The API image's Python dependencies updated past 93 high and critical
  findings** (aiohttp, Authlib, cryptography, mcp, pillow, PyJWT, urllib3 and
  others), all with fixed releases, by upgrading only the flagged packages in
  `uv.lock`. `pyproject.toml` is unchanged.
- **The API image's runtime stage no longer ships the interpreter's own pip**,
  nor the wheel `ensurepip` installs it from. The app runs from its venv, which
  has no pip; the system copy vendored older urllib3, msgpack and setuptools
  that scanners rightly count against the image. The stage also applies
  Debian's pending security updates (a patched `libpam-modules`).

## [0.3.6] — 2026-07-28

### Security

- **The RV-C bridge's generic command path is now default-deny** (ADR-014
  amended). `handle_command` gated only on `listen_only`: its mapped-light
  branch refuses instances absent from the coach map, but its generic branch,
  `rvc/cmd/<dgn_name>/<instance>`, would encode **any** of the spec's 69 command
  DGNs from raw fields — including `GENERATOR_COMMAND`, `SLIDE_COMMAND`,
  `LEVELING_CONTROL_COMMAND`, `CHASSIS_MOBILITY_COMMAND` and
  `DC_DISCONNECT_COMMAND` — reachable by anything on the node, since the broker
  is anonymous on loopback. Clearing `listen_only` to enable light control would
  therefore have exposed generator start/stop, which ADR-014 places in `deny`.
  The path is now allowlisted by DGN name via `ASTROCYTE_RVC_COMMAND_ALLOWLIST`,
  **empty by default**, with refusals counted and logged. Mapped-light control
  is unaffected.

### Added

- **System Health surfaces config drift.** Three panels report whether the node
  still matches what config management converged it to: `Config drift`,
  `Checks unavailable`, and `Drift check age`. The second two exist because the
  interesting failures are not "it drifted" — they are "the check could not run"
  and "the check stopped running". A drift gauge keeps its last value forever if
  its producer dies, so a green *In sync* is only meaningful while the age panel
  beside it is fresh; separating those three states is what stops a broken check
  from reading as a passing one. Fed by the checker in `jomkz/infra` (#13);
  panels show an explanatory empty state on deployments that do not run one.

- **The System Health dashboard graphs its host metrics over time.** The CPU,
  RAM, root-disk and SoC-temp tiles answered "what is it now" but not "how did
  it get there". A history row under them plots the same four queries — CPU,
  RAM and disk share one percent axis, SoC temp gets its own panel with the
  warn/critical thresholds drawn in.

- **Engine Preheat is decoded.** `1FE99` is promoted from `internal` to `data`
  as `AQUAHOT_HEAT_SOURCE_STATUS`, carrying burner-enabled, electric-enabled and
  engine-preheat-active. It is the only frame on the bus that reports preheat —
  nothing in `WATERHEATER_STATUS` carries it, which is why earlier decode passes
  could not find it. Decoded from a 74,713-frame capture taken while each switch
  was thrown one at a time; the frame's own byte 1 reproduces
  `WATERHEATER_STATUS` `operating modes` at every transition, which is what
  makes the preheat bit a reading rather than a guess.

### Fixed

- **Homepage no longer writes into the deploy tree.** Its config directory was
  bind-mounted, and Homepage creates any config file it does not find —
  `kubernetes.yaml`, `proxmox.yaml`, `custom.css`, `custom.js` and a `logs/`
  directory — **as root**, on first start. Those writes landed in
  `deploy/coach/config/homepage/`, leaving the deploy tree permanently dirty and
  partly not owned by the deploying user. Harmless while the node's copy was an
  scp'd snapshot; disqualifying now that it should be a git checkout, since it
  makes `git status` useless as a drift signal. The five managed files are now
  mounted individually and read-only, so Homepage's scratch files go to the
  container's own filesystem, where they are regenerated each start and nothing
  reads them back. Verified against `homepage:v1.6.0`: serves 200, no restarts,
  generated files land inside the container, host tree stays clean.

- **`deploy/coach/` no longer carries a deployment's identity, so the shipped
  files are deployable as-is.** Four files hardcoded a site's hostname, address
  or coach id, which meant every deployment edited them on the node and the two
  copies could never be reconciled — a hand-merge in both directions forever.
  The router's address is now substituted into `scrape.yml` from
  `COACH_ROUTER_ADDR`, and vmagent's long-term write target from
  `VM_LONGTERM_ADDR`. **The `host="coach-router"` label deliberately does not
  move**: the scrape config pins it whatever the router is called locally, and
  the WAN dashboard queries it, so the dashboard is now identical everywhere
  instead of only working where the label happened to match. Verified with
  vmagent: an injected address resolves as the target while the label stays
  canonical, and an unset variable is a **fatal startup error naming the
  variable** rather than a silently empty scrape.

- **Two defects the hand-scrubbing had already introduced.** The gateway
  poller's systemd unit documented `github.com/astrocyte-project/infra`, a repo
  that does not exist. And the poller's router flag had drifted to three
  different spellings across the script, its unit and the runbook, so following
  the runbook produced an unrecognised-argument error. There is now one flag,
  `--router`, which takes its value from `COACH_ROUTER_URL` and exits non-zero
  naming the variable when neither is supplied — a skipped setup step fails
  visibly instead of polling nothing.

- **Per-container metrics went missing on Docker 29.x, and the dashboard showed
  it as an empty panel rather than an error.** Docker 29 defaults to the
  containerd image store (`Storage Driver: overlayfs`), which retired the
  `/var/lib/docker/image/<driver>/layerdb` path cAdvisor used to resolve a
  container's read-write layer. cAdvisor v0.49.1 fails that lookup for every
  container and registers none of them, yet the scrape still returns 200 and
  `up` stays 1 — it just emits bare cgroups with no `name=`/`image=` label, so
  the System Health container panels matched nothing and read as "no data".
  cAdvisor moves to `ghcr.io/google/cadvisor:v0.60.5`, which carries the
  upstream fix (google/cadvisor#3643 / #3709, released in v0.56.0). Verified on
  the reference coach: all 11 stack containers now report by name. Deploy note:
  the image is on ghcr.io because gcr.io stopped publishing after v0.49.x.

- **cAdvisor's healthcheck probed another service's port.** The image's built-in
  healthcheck targets `:8080`, which this deployment reassigns to UniFi's inform
  port; UniFi answered 404 and the container reported `unhealthy` indefinitely
  while collecting normally. It now probes `:8081/healthz`, where cAdvisor
  actually listens.

- **cAdvisor no longer scans the eMMC for filesystem metrics.** Per-container
  disk accounting walks every overlayfs layer on a timer — 1.1-4.6 s per pass on
  coach-node's card, which the rest of this stack goes out of its way to spare.
  Disabled via `-disable_metrics=disk`; host filesystems come from node-exporter
  and the cheap blkio counters are unaffected. `-store_container_labels=false`
  drops a further ~660 series of mostly-empty label strings, and
  `-docker_only=true` skips the systemd service cgroups no panel queries.

- **`WATERHEATER_STATUS` `burner status` was mislabelled.** The vendored table
  names its active value "ac element is active", on a field that tracks the
  diesel burner: it went active on the same timestamp as `operating modes` →
  combustion, cleared with it, and stayed off through every electric-only
  period. Read literally the old label invites building an "electric element on"
  indicator out of a burner field — and nothing anywhere reports the electric
  element's run state, since `ac element status` is a *fault* field. Corrected
  via a supplement override, leaving the vendored table byte-identical for
  re-vendoring.

- **A light's level no longer renders as fact before the bridge has seen it.**
  Light state topics are retained and the bus carries no state broadcast, so on
  restart HA replayed a level from a previous session indistinguishably from a
  live reading — and a switch thrown while the bridge was down was missed for
  good. Observed on the reference coach: 19 of 25 fixtures reported the bridge's
  own start time as their last change, 11 of them claiming `on` while physically
  off. Each fixture now carries a second availability gate and starts
  **unobserved**, clearing itself the first time a command for it is seen, so
  "not known" is distinguishable from "off".

- **Brightness no longer collapses two different levels onto 255.** The light
  discovery template scaled by `* 2.55`, i.e. against 100%, but the decoder
  yields RV-C percent where a fully-on interior fixture reports **125%**. That
  produced 318 for an interior fixture and 255 for a 100% exterior one, both
  clamped by HA to 255. It now scales against `_FULL_SCALE_PCT` — the same
  constant the colour-fixture path already used — so 125% → 255 and 100% → 204.

## [0.3.5] — 2026-07-27

The coach's RV-C device map, rebuilt from the bus rather than from notes. A full
on-bus pass — one narrated press per fixture — found the previous map wrong for
**10 of its 20 entries**: ordered narration had shifted by one position when a
fixture that was already on produced no first-ON transition, and three exterior
*scene buttons* had been published as lights. The same pass established that a
colour fixture is a switch instance plus an R/G/B triplet, which the bridge now
publishes as one Home Assistant entity apiece.

Migrating to a corrected map turned out to need real tooling, built across three
fixes here: HA restores entity_ids from a deleted-entity cache, applies
`suggested_area` only at first creation, and permutes ids when rooms change.

Per-coach data also leaves the repo in this release: the instance map, dashboard,
automations and energy-prefs entity ids are now supplied by the operator's own
inventory and mounted by path, with `*.example.*` counterparts shipped as the
defaults. Still listen-only; the transmit path stays gated (#128).

### Fixed

- **`rename_entities.py` handles re-mapped rooms and id rotations** (#160). Correcting an
  instance map moves fixtures between rooms and permutes their ids, and neither case worked:
  the tool repaired only *missing* device areas, so a fixture re-mapped to another room kept
  the room it was first filed under (HA never re-applies `suggested_area` to an existing
  device) and derived a wrong entity_id from it; and it refused outright when a target id was
  held by another entity that was itself moving. It now repairs wrong areas as well as absent
  ones, and resolves rotations by parking every affected entity on a temporary id before
  releasing any — one at a time collides mid-cycle. A target held by an entity that is *not*
  moving is still a hard refusal. Found by deploying the corrected coach map, which permuted
  seven ids.

### Added

- **RGB colour fixtures** (#122). A Firefly colour fixture is four consecutive
  `DC_DIMMER_COMMAND_2` instances — a switch plus its red/green/blue channels — and the
  bridge now publishes each as **one** Home Assistant entity using the JSON light schema
  rather than four opaque dimmers. State is assembled from all four instances; a colour
  command expands back into up to four writes. `rgb_fixtures` in the instance map gains
  `command_instance` + `channels`, and entries missing either are skipped so an unmapped
  fixture can sit in the map as a placeholder. `handle_command` now returns a *list* of
  frames, since one HA command can be several bus writes.

- **`config/homeassistant/rename_entities.py`** — moves RV-C entity_ids onto the names
  the coach instance map gives them, through HA's entity registry. Needed because
  `--reset-discovery` alone does not move them: HA keeps a `deleted_entities` record
  keyed by `unique_id` and restores the *old* entity_id when that unique_id reappears,
  so entities come back under their previous names however many times discovery is
  republished. Targets are derived from HA's own area/device/entity registries rather
  than a second copy of the map, so the tool cannot drift out of sync with it. Dry-run by
  default; `--show` audits what every RV-C entity resolves to; `--apply` performs the
  moves, refusing outright on a target-id collision.

  Device areas are repaired first, from the retained discovery payloads on the broker
  (#156). HA applies `suggested_area` only when it *first* creates a device, so devices
  restored from `deleted_devices` after a reset come back area-less if they were first
  registered before the map named their zone — and since the area is part of the
  generated entity_id, renaming without repairing it yields `sensor.mid_ac_*` where the
  map means `sensor.galley_mid_ac_*`.

### Fixed

- **Corrected the v0.3.4 rename procedure** in ADR-012 and the coach runbook, which
  claimed a discovery reset was sufficient on its own. Verified on the coach during the
  v0.3.4 deploy: after a clean reset the lights re-registered as
  `light.living_room_living_room_ceiling_living_room_ceiling` with `original_name: None`
  — the new payload had applied, but HA restored the id from its deleted-entity cache.
  The runbook now documents the two-step reset-then-rename, and that a reset only
  rebuilds what the bus re-announces: on a sleeping coach bus, sensor devices stay
  missing until it next wakes (the deploy went from 690 entities to 257 for this reason;
  retained `rvc/state/#` topics are preserved, so values return with the entities).

## [0.3.4] — 2026-07-27

The coach node's observability and operator surface, filled in. Home Assistant
gains a rebuilt six-view dashboard covering what the bridge actually publishes —
lights, interior climate, the AquaHot, and the RV-C side of the AC power system —
and the entity naming behind it is corrected, which needed a supported way to
retire stale discovery. Off the coach, WAN monitoring and long-term metric
storage on the GPU node close the gap left by coach-node's eMMC retention, and the last
UNKNOWN DGNs from the July captures are recognized, so the bus now decodes clean.
Still listen-only; the transmit path stays gated (#128).

### Added

- **Coach dashboards rebuilt on live entities** (#151). The curated HA dashboard gains
  **Home**, **Lights** and **Climate** views and a much deeper **Power** view: the 20
  mapped light fixtures by area, interior temperatures, cooling zones and AC units, the
  AquaHot (water temperature, burner, element, circulation pump), transfer-switch
  qualification, inverter legs, charger state, generator, and the four AC load channels.
  Its System view no longer points at a bench-sim light that no longer exists.

- **`astro-rvc-bridge --reset-discovery`** clears this coach's retained HA discovery and
  exits, so renaming a fixture or zone actually takes effect. HA assigns an entity_id at
  first registration and keeps it even when the name changes; clearing the retained
  config deletes the device and its entities so the next start re-registers them under
  current names. Replaces the manual `mosquitto_pub -r -n` cleanup the v0.3.3 deploy
  needed.

- **Long-term metrics on the GPU node.** `vmagent` on the coach now scrapes every target
  and fans samples out to **both** the local store and a new VictoriaMetrics instance on
  gpu-node (`deploy/gpu/quadlet/coach-metrics-lt.container`). coach-node's rootfs is eMMC, so its
  local retention drops from 24 months to 1 and history lives on gpu-node's NVMe.
  Because gpu-node is the sheddable load when boondocking, the two destinations get
  **independent queues** — an gpu-node outage backs up only its own queue while local
  monitoring continues — and the queue is **capped at 512 MB** so it cannot fill the card
  it exists to protect (~85 days of outage tolerance at current volumes).

- **Coach WAN monitoring.** VictoriaMetrics now scrapes `coach-router`'s node_exporter
  (`192.0.2.1:9100`), and a provisioned Grafana dashboard **"Coach WAN & Segments"**
  graphs metered-cellular usage, gateway up/down, latency, loss, per-WAN and per-VLAN
  throughput, and interface errors. Gateway-quality panels are fed by the
  `coach-gw-metrics` poller on coach-node and stay empty until it is scheduled.

- **Gateway-quality poller in the repo.** `deploy/coach/bin/coach-gw-metrics.py` (plus
  systemd user units in `deploy/coach/systemd/`) polls the router's dpinger results over
  the OPNsense API — authenticating as a dedicated account holding only
  `page-system-gateways` — and pushes `coach_gateway_{delay_ms,stddev_ms,loss_ratio,up}`
  into VictoriaMetrics. Previously it lived only on the deployed node. Install steps:
  `docs/runbooks/coach-node-provisioning.md` §7 (note `loginctl enable-linger`, without
  which the timer silently dies at logout).

- **RV-C decode gaps closed** (#123): the 14 remaining UNKNOWN DGN kinds from the
  2026-07-21 coach captures (~49k frames, the last ~10%) are now recognized. None were
  standard RV-C DGNs missing from the vendored table — all are vendor-proprietary
  (J1939 Proprietary-B PGNs and manufacturer DGNs), so they are classified `internal`
  in `rvc-supplement.yml`: recognized and suppressed rather than logged as UNKNOWN, which
  restores clean-decode soak evidence for the TX-enable gate (ADR-014). Includes
  `DC_DIMMER_CHANNEL_STATUS` (15FCE) — the lighting controller's per-channel state, whose
  channel space still needs the RGB on-bus reconcile (#122) before it can be promoted to
  published `data`. The real-capture fixture is extended to cover every newly-classified
  DGN and now decodes with zero UNKNOWN frames.

### Changed

- **Per-coach data now lives with the deployment, not in this repo.** The instance map,
  curated dashboard, automations and energy-prefs entity ids are mounted via
  `RVC_INSTANCE_MAP`, `HA_DASHBOARD`, `HA_AUTOMATIONS`, `HA_PACKAGES` and
  `ASTROCYTE_ENERGY_PREFS`; this repo ships `*.example.*` counterparts which are also the
  compose defaults, so a fresh checkout still starts. HA's `time_zone` now reads
  `!env_var TZ` — it had drifted to a value that existed only on the deployed node and was
  tracked nowhere.

### Fixed

- **Doubled light entity names** (#151). Light discovery published the fixture name as
  both the device name and the entity name, which HA renders as "Living Room Ceiling
  Living Room Ceiling" and turns into
  `light.living_room_living_room_ceiling_living_room_ceiling`. A single-entity device now
  publishes `"name": null` (omitting the key falls back to "MQTT LightEntity" — verified
  on a live HA 2026.6), and because HA prefixes the device's area into the entity_id,
  coach-map names are area-relative: `Ceiling` in area `Bedroom` → `light.bedroom_ceiling`.
  `THERMOSTAT_AMBIENT_STATUS` also picks up the map's zone names — it is the same zone.
  **Deploy step:** run `--reset-discovery` before restarting the bridge, or HA keeps the
  old ids and the dashboard's light cards stay empty.

- **cadvisor port collisions.** cadvisor moves from `:8080` (UniFi's inform port) to
  `:8081` everywhere — compose, the VictoriaMetrics scrape target, and homepage — and
  Nextcloud's host port moves to `:8082` so enabling the `apps` profile can no longer
  collide with cadvisor. Deploy note: VictoriaMetrics reloads its scrape config only on
  restart, not `SIGHUP`; a stale in-memory config left the cadvisor target down for 13 h.

- **npm audit highs in web dev tooling.** GHSA-mh99-v99m-4gvg (brace-expansion DoS,
  patched only in 5.0.8) reached eslint through minimatch@3, so the old
  `brace-expansion@^1.1.16` override became vulnerable itself; replaced with overrides
  forcing `minimatch@^10` + `brace-expansion@^5.0.8` across the tree (eslint verified
  working against minimatch 10). Also bumps postcss past GHSA-r28c-9q8g-f849.

## [0.3.3] — 2026-07-23

A same-day follow-up from the coach's first **on-bus reconcile session**, which
found that this coach's `DC_DIMMER_STATUS_1` is inert — it broadcasts a fixed
config pattern every ~2 minutes and never reflects live light state. HA lights
are re-based on the signal that does work, `DC_DIMMER_COMMAND_2` (the wall
switches broadcast it on every toggle), keyed on the validated per-fixture
instance map. Still listen-only; the transmit path stays gated.

### Changed

- **RV-C lights are now built from `DC_DIMMER_COMMAND_2`, not `DC_DIMMER_STATUS_1`**
  (#122): the 2026-07-23 on-bus session found this coach's STATUS_1 broadcasts a
  fixed config pattern and never reflects live light state. HA lights are now
  built from the coach instance map keyed on each fixture's command instance
  (named + area'd), with state tracked from observed command traffic and control
  on the same instance — no second instance space, no translation. Discovery for
  all mapped lights publishes at bridge startup and on HA birth. `DC_DIMMER_STATUS_1`
  is reclassified `internal` so its 36 static-config instances stay out of HA.
  The map's command instances were re-validated live (18/20 exact). ADR-012 amended.

## [0.3.2] — 2026-07-23

This release deepens RV-C decode fidelity from the coach's first real-bus
captures (2026-07-21) — all **listen-only**, no actuation change. The decoder now
recognizes the J1939 protocol layer and the high-volume Firefly module↔module
node-sync, so real coach traffic decodes cleanly instead of drowning in
`UNKNOWN`; a per-coach instance map turns bare `Light <n>` entities into named,
area-placed Home Assistant devices and adds a safety guard that refuses to
transmit a light command through an unproven instance mapping. It also ships the
`astro-rvc-analyze` capture toolbox and commits a real-capture test fixture with
byte-exact command-encoder validation — the offline groundwork the future
TX-enable gate (#128) depends on.

### Added

- **Real-capture RV-C test fixture + encoder validation** (#91): a trimmed slice
  of the 2026-07-21 live-bus capture (`tests/fixtures/rvc/coach-reference-20260721.log`)
  with golden decode checks on real coach telemetry and a coverage assertion that
  the whole slice classifies cleanly (only the still-to-decode `15FCE` is
  allowlisted). Confirms our command encoder reproduces the coach's own
  `DC_DIMMER_COMMAND_2` frames byte-exact — the offline half of the TX-enable
  gate (ADR-014). The synthetic fixture and its tests are left untouched.
- **Classify Firefly node-sync DGNs** (#123): the supplement now recognizes the
  proprietary Firefly module↔module sync PGNs (`16F00`/`16300`/`16E00`/`16C00`,
  addressed to nodes 0x92/0x8E) as `internal` — the bulk of the remaining
  UNKNOWN frames (~32.7k in the 2026-07-21 walk-through). Keyed by
  destination-cleared base PGN, so one entry covers every destination.
- **RV-C instance→device naming + safe light-command translation** (#122): a
  coach instance map (`deploy/coach/config/rvc-instances.yml`, schema v1) the
  bridge loads to publish HA friendly names and `suggested_area` instead of bare
  `Light <n>`, and to translate an HA light's `DC_DIMMER_STATUS_1` instance to
  the `DC_DIMMER_COMMAND_2` instance the coach actually listens on. The two
  spaces differ, so a light with no **proven** `status_instance` is left
  bare-numbered and its commands are dropped rather than sent to a guessed
  instance — a hard prerequisite for enabling TX. Entity `object_id`/`unique_id`
  are unchanged, so naming applies in place with no HA duplicates.
- **`astro-rvc-analyze` capture-analysis CLI** (#123): an offline toolbox for
  reverse-engineering the coach's RV-C bus from `candump -L` logs — `summarize`
  (DGN histogram by decode category/source), `correlate` (per-instance first-ON
  timeline, the fixture-naming method from #122), `clusters` (channels that fire
  together, for RGB fixtures), `tp` (J1939 BAM multipacket reassembly), `slice`
  (trim a representative per-DGN test fixture), and `verify-encoder` (diff our
  command encoding against observed touchscreen frames — the offline half of the
  TX-enable gate). Every subcommand is a pure function under the CLI, unit tested
  without a live bus.
- **RV-C decode categories + J1939 protocol recognition** (#123): a local
  `rvc-supplement.yml` (merged over the untouched vendored table) classifies each
  DGN as `data`, `protocol`, or `internal`. The bridge publishes only `data`;
  recognized J1939 plumbing (transport protocol, address claim, request, ACK) and
  Firefly node-sync chatter are counted and suppressed instead of logged as
  `UNKNOWN`. The decoder resolves PDU1 (addressed) frames by their
  destination-cleared PGN and records `destination_address`. Per-category decode
  counters provide the clean-decode soak evidence the TX-enable gate needs.
  ADR-012 amended.
- **AI development governance** (#6): `AI_STRATEGY.md` and `CLAUDE.md` establish
  how AI-assisted development works in this repo, drawing the line between
  development personas (`.github/agents/`) and runtime product agents
  (`src/astrocyte/agents/`). Ships the `finisher` and `scanner` personas and the
  `/pickup-issue`, `/triage-issue`, and `/explain-strategy` commands, mirrored
  into `.claude/` by symlink. The full runtime-persona and skill library, and the
  automated scan→record→fix loop, are deferred to a follow-up.

## [0.3.1] — 2026-07-21

This release brings **time-series observability** to the coach node: energy
telemetry from the Victron system now flows through Home Assistant into
VictoriaMetrics and is graphed in Grafana, with a Homepage portal serving as the
node's front door. It also hardens the deploy path — fixing the image and
Compose issues that surfaced bringing the physical coach online, and turning the
long-red coach-sim E2E green again. All observability services are opt-in
(`--profile observability` / `--profile portal`) and bind loopback only, so the
default coach stack is unchanged.

### Added

- **Observability stack** (`--profile observability`, #117): VictoriaMetrics as
  the time-series store with cAdvisor, node-exporter, and Grafana (provisioned
  **Coach Energy** and **System Health** dashboards). The API now exposes
  `/metrics` (request rate/latency), and Home Assistant's `prometheus:` exporter
  feeds the Victron battery/solar/tank telemetry in. Implements #33 with
  VictoriaMetrics — the TSDB revisit ADR-012 deferred (#94); ADR-012 amended.
- **Homepage portal** (`--profile portal`, #117): the coach node's front-door
  link aggregator with live Home Assistant, Grafana, and Docker widgets.
- Coach actuation policy and tank-level alerts derived from a live bus pull
  (#115).

### Fixed

- Bundle `msgpack` in the image so python-can's `udp_multicast` sim bus works —
  the cause of the long-red coach-sim E2E — and create `/app/state` owned by the
  runtime user so the API can open its approvals database on a fresh volume
  (#116).
- Unbreak `docker compose --profile sim` interpolation: observability-only
  variables no longer hard-fail the sim / E2E path (#118).
- Wire the tank alerts to the live Cerbo GX entity ids, drop the spurious LPG
  alert (AquaHot coach, no propane), and mount `automations.yaml` into Home
  Assistant so its configuration loads cleanly (#119).
- Floor `nltk` to >=3.10.0 to clear CVE-2026-54293 (HIGH) (#114).

### Dependencies

- Routine Dependabot bumps across Python, web, GitHub Actions, and Docker
  (including the base image python 3.12 → 3.14) (#43–#56, #102, #113).

## [0.3.0] — 2026-07-02

The first release: the RV coach node. The reference coach is the
reference deployment for Astrocyte 1.0 (ADR-010); this release carries
everything the coach's always-on node runs, plus the Phase-0 foundation
(scaffold, CI/CD, project management) that preceded it.

### Added

- RV reference-deployment architecture (ADR-010…ADR-014): the reference coach
  becomes the Astrocyte 1.0 reference deployment — Home Assistant as the
  hardware abstraction layer, RV-C telemetry via a SocketCAN→MQTT bridge,
  multi-node topology (coach Pi / GPU workstation / VPS Headscale) with model
  routing, and a tiered agent-actuation safety policy.
- PM restructure per ADR-010: new `v0.3 — RV coach node` milestone (Ops Agent
  → v0.4, RAG → v0.5, renamed in place via new milestone `from:` support in
  `scripts/project-sync.sh`); new `component:rvc` / `component:ha` /
  `rv-deployment` labels with labeler routing.
- `astrocyte.core`: actuation policy engine with tiered rules, rate limits,
  two-phase persisted approvals and a JSONL audit log (ADR-014); `ModelRouter`
  with health-probe fallback across coach/GPU nodes (ADR-013); `DataConnector`
  ABC; `/v1/approvals` API + `aios approve`.
- `astrocyte.rvc`: typed RV-C decoder/encoder over the vendored community
  spec table (Apache-2.0, see NOTICE), and the `astro-rvc-bridge` SocketCAN↔
  MQTT daemon with HA device discovery, listen-only default, and an HA-birth
  discovery replay; vcan-based integration job in CI (ADR-012).
- `astrocyte.ha`: Home Assistant client (REST + WebSocket statistics), the
  first shipped MCP server (`/mcp/ha`) with the policy-gated `call_service`
  write tool and approval mirroring into HA notifications, the first real
  `DataConnector`, and `aios rv status` (ADR-011).
- `astrocyte.agents.coach`: the CoachAgent agents-over-MCP vertical slice —
  LlamaIndex FunctionAgent over the HA MCP tools with ModelRouter-selected
  Ollama providers; `aios rv ask "<question>"`.
- `deploy/`: coach (HA + Mosquitto + Postgres + rvc-bridge + API, with
  `sim`/`local-llm`/`apps` profiles incl. NextCloud), gpu (Ollama on the
  RTX 5080), and vps (Headscale) compose stacks; multi-arch (amd64+arm64)
  release images with an arm64 CI canary; nightly coach-sim e2e workflow.
- Runbooks for the physical install path: coach node provisioning, RV-C CAN
  tap (listen-only + gated TX enablement), GX Tank 140 fuel monitoring, GPU
  node setup, and the Headscale VPS (ADR-010).

- Phase 0 foundational scaffold: `src/astrocyte` Python package (FastAPI app
  factory with `/health` and `/ready`, `aios` CLI stub, agent/MCP placeholders).
- `web/` frontend scaffold (React 19 + Vite + TypeScript) with ESLint, Prettier,
  and Vitest.
- CI/CD: lint, type-check, test (+PR coverage comment), web checks, Docker build,
  and dependency/image security scanning; release workflow publishing images to
  GHCR on tags.
- Tooling: uv project + lockfile, ruff, mypy (strict), pre-commit, Dependabot,
  a `Makefile` task runner, and editor/attribute config.
- Docs: ADR-008 (dev tooling & CI/CD) and `docs/development.md`.
- Project management: declarative `.github/project.yml` reconciled by
  `scripts/project-sync.sh` and a `project-sync` workflow; `component:*` labels
  with path-based auto-routing (`labeler`); release milestones (v0.2–v1.0);
  Epic/Feature/Task/Spike/Bug issue-form templates; PM docs
  (`docs/project-management.md`, `.github/labels.md`, project-setup runbook) and
  ADR-009; full triage of the existing backlog onto the "Astrocyte 1.0" board.

[Unreleased]: https://github.com/astrocyte-project/astrocyte/compare/v0.3.10...HEAD
[0.3.10]: https://github.com/astrocyte-project/astrocyte/compare/v0.3.9...v0.3.10
[0.3.9]: https://github.com/astrocyte-project/astrocyte/compare/v0.3.8...v0.3.9
[0.3.8]: https://github.com/astrocyte-project/astrocyte/compare/v0.3.7...v0.3.8
[0.3.7]: https://github.com/astrocyte-project/astrocyte/compare/v0.3.6...v0.3.7
[0.3.6]: https://github.com/astrocyte-project/astrocyte/compare/v0.3.5...v0.3.6
[0.3.5]: https://github.com/astrocyte-project/astrocyte/compare/v0.3.4...v0.3.5
[0.3.4]: https://github.com/astrocyte-project/astrocyte/compare/v0.3.3...v0.3.4
[0.3.3]: https://github.com/astrocyte-project/astrocyte/compare/v0.3.2...v0.3.3
[0.3.2]: https://github.com/astrocyte-project/astrocyte/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/astrocyte-project/astrocyte/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/astrocyte-project/astrocyte/releases/tag/v0.3.0
