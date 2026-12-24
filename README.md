# Astrocyte

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)

**A self-hosted AI operating system: a closed bubble for the things you run
yourself, with tunnels to the outside world only where you need them.**

Your services, your data, your models and the agents that work with them live
inside. One front door and one sign-in guard them. What goes out, or comes in,
does so through a tunnel with a name.

Astrocytes are the star-shaped cells that support the brain's neurons and help
form the barrier that protects it. That is the job here too.

> **Early development.** Some of this works every day on the reference
> deployment, and some of it is a plan. [What works today](#what-works-today)
> says which is which.

## The bubble

| Part | What it means |
|------|---------------|
| **Inside** | Services, data, models, agents, and physical systems |
| **The wall** | One front door and one sign-in, closed by default |
| **Tunnels** | Each has a name, a direction, who or what may use it, and a way to close it |
| **The copy outside** | Encrypted, and proven by restoring it |

One entry per service describes it: its address, its sign-in, its tunnels, what
is backed up, how its health is judged, and which machine runs it. The front
door, the backups and the agents all read that entry.

## What it is for

- **Agents you can let near things that matter.** An agent proposes a change, a
  person approves it, and it is applied, checked, and undone if it fails. A
  safety policy decides what an agent may do alone, what needs a person, and
  what it may never do.
- **Backups you have restored.** A backup that nobody has restored is a hope. A
  restore that passed, with its date, is the thing to show.
- **Physical systems.** Lights, climate, tanks, batteries and solar, through
  Home Assistant and RV-C, under the same safety policy.
- **The machines you already have.** A small always-on computer, a workstation
  that sleeps, a server: each with a role.
- **One question, several services.** Ask once, and be answered from your files,
  your notes and your home.

## What works today

| | State |
|---|---|
| **Front door**: HTTPS for every page under one name, closed to outsiders ([ADR-015](docs/adr/ADR-015-ingress-and-tls.md)) | In daily use |
| **Home page** for the whole deployment, from a list it supplies | In daily use |
| **Telemetry**: RV-C over CAN, Home Assistant, history and dashboards ([ADR-012](docs/adr/ADR-012-rvc-telemetry-architecture.md)) | In daily use |
| **Safety policy** for agents: allow, ask a person, refuse ([ADR-014](docs/adr/ADR-014-actuation-safety-policy.md)) | Built; little real use yet |
| **Home Assistant for agents**, over MCP | Built; not published beyond the node |
| **Service entries and sign-in** ([ADR-018](docs/adr/ADR-018-service-entries.md), [ADR-017](docs/adr/ADR-017-sign-in.md)) | In progress: v0.4. The front door and the portal are rendered from the entries ([guide](docs/service-entries.md)) |
| **Backups, the Ops Agent, unified search, the installer** | Planned |

## Where it is going

| Milestone | Delivers |
|-----------|----------|
| **v0.4 — Service entries & sign-in** | One entry per service, one sign-in |
| **v0.5 — Backups proven by restore** | Backups that run on Astrocyte and have been restored |
| **v0.6 — Ops Agent** | Propose, approve, apply, check, undo |
| **v0.7 — Unified search** | One question answered from several services |
| **v1.0 — Clean install & polish** | Astrocyte on an empty machine |

The order is by what depends on what, not by date.
[ADR-016](docs/adr/ADR-016-direction-and-graduation.md) has the reasons.

### Proven first, then here

The reference deployment is a motor coach: live sensors, a hard power budget, an
internet connection that comes and goes, and machines that sleep
([ADR-010](docs/adr/ADR-010-rv-reference-deployment.md)). If it works there, a
house is easy. A capability may be built one-off on the coach first. Once it has
survived real use and a drill, its general part moves here and the one-off copy
is deleted.

### Platforms

Linux for now, and built so that macOS and Windows can follow. A machine of any
system can join a deployment, to be reached, watched and backed up, without
Astrocyte being installed on it.

## How it compares

Good systems exist, and they are more finished than this one:

- **[umbrelOS](https://umbrel.com/umbrelos)** is an elegant home server with a
  large app store, a search that understands descriptions, and an MCP server for
  agents.
- **[Olares](https://github.com/beclab/Olares)** is a personal cloud built on
  Kubernetes, with its own AI assistant and strong support for local models.

If you want one machine that does everything, with an app store, start there.
Astrocyte aims at what they leave open: agents allowed near backups and the
network because a policy and a person stand between, restores that are tested,
physical systems, and a mix of machines you already own.

**[Terrella](https://github.com/terrella-project/terrella)** is a sister
project: a personal AI stack with local models, a gateway to paid ones, and a
ledger of what they cost. Astrocyte is the operating system, and Terrella is a
service on it. Each works without the other.

## Development

```bash
make install        # set up Python (uv), web (npm), and git hooks
make check          # lint + type-check + tests (mirrors CI)
docker compose up   # run the API; then curl http://localhost:8000/health
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and the
[development guide](docs/development.md). Architecture decisions live in
[docs/adr/](docs/adr/), operator guides in [docs/runbooks/](docs/runbooks/), and
the way the project is planned in
[docs/project-management.md](docs/project-management.md).

## License

GNU Affero General Public License v3.0 (AGPL-3.0); see [LICENSE](LICENSE). It
keeps the project open: anyone who runs a modified version for others shares
their changes too.
