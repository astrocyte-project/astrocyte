# CLAUDE.md — Claude Code context for Astrocyte

This file orients Claude Code (and any AI coding assistant) working in this
repo. AI-assisted development is *governed* by [`AI_STRATEGY.md`](AI_STRATEGY.md);
this file is the practical map — architecture, commands, and conventions.

## What Astrocyte is

Astrocyte is a **Self-Hosted AI Operating System** (AGPL-3.0): a closed bubble for
the services a person runs themselves, with one front door, one sign-in, named
tunnels to the outside, backups proven by restoring them, and agents that act
under a safety policy. The vision is in [`README.md`](README.md); the direction is
[ADR-016](docs/adr/ADR-016-direction-and-graduation.md).

**Pieces graduate.** A capability may be proven one-off on the reference
deployment first. Its general part is then built here, the deployment switches to
Astrocyte's version, and the one-off copy is deleted. The deployment's own data
never moves here: this repository is public, so no real names, addresses, hosts
or people, in code, tests, docs or issues.

**The reference deployment is an RV.** Per [ADR-010](docs/adr/ADR-010-rv-reference-deployment.md)
the reference coach became the 1.0 reference deployment
mid-development, and the milestones were re-sequenced around it:

- **v0.3** (shipped, the `v0.3.x` releases) — the RV coach node: RV-C telemetry, Home
  Assistant integration, safe actuation, observability.
- **v0.4** (current) — service entries (#15) and sign-in
  ([ADR-017](docs/adr/ADR-017-sign-in.md)).
- **v0.5** — backups proven by restore.
- **v0.6** — the Ops Agent.
- **v0.7** — unified search.
- **v1.0** — clean install on an empty machine, polish.

Note the split between **milestones** (the *when* — release-versioned) and
**`phase-*` labels** (the *what* — thematic and unchanged since the pivot). Code,
issues, and ADRs after ADR-010 assume this deployment reality: nothing
coach-specific lives outside `deploy/coach/` and config; the core stays generic.

## Architecture map

Single installable package `astrocyte` (`src/` layout, [ADR-008](docs/adr/ADR-008-dev-tooling-cicd.md)):

| Path | Purpose |
|------|---------|
| `src/astrocyte/core/` | Shared primitives: `config.py` (`AstrocyteSettings`, `ASTROCYTE_` env prefix), `policy.py` (tiered actuation policy engine + two-phase approvals + JSONL audit, [ADR-014](docs/adr/ADR-014-actuation-safety-policy.md)), `connector.py` (`DataConnector` ABC), `llm/router.py` (`ModelRouter`, [ADR-013](docs/adr/ADR-013-multi-node-topology.md)) |
| `src/astrocyte/api/` | FastAPI app factory (`create_app()`): `/health` `/ready` `/metrics`, `/v1` router (approvals), conditional `/mcp/*` mounts + bearer middleware |
| `src/astrocyte/agents/` | **Runtime product agents** (LlamaIndex FunctionAgents), e.g. `coach.py`. Distinct from the dev personas in `.github/agents/` — see `AI_STRATEGY.md` |
| `src/astrocyte/mcp/` | `AstrocyteMCP` base class (FastMCP + policy enforcement), [ADR-007](docs/adr/ADR-007-mcp-architecture.md) |
| `src/astrocyte/ha/` | Home Assistant client + MCP server (`/mcp/ha`); HA is the hardware abstraction layer, [ADR-011](docs/adr/ADR-011-home-assistant-hardware-layer.md) |
| `src/astrocyte/registry/` | Service entries: the models and checks of a deployment's file, [ADR-018](docs/adr/ADR-018-service-entries.md) ([guide](docs/service-entries.md)); the catalog of applications in `catalog/`, [ADR-019](docs/adr/ADR-019-application-catalog.md), and running one from its entry in `run.py`, [ADR-021](docs/adr/ADR-021-running-an-application.md) |
| `src/astrocyte/platform/` | The one place that touches the machine: runs services and jobs, keeps secrets. The interface, Linux (Docker Compose, the user's systemd) and one in memory for tests, [ADR-020](docs/adr/ADR-020-platform-interface.md). Nothing else in `src/` starts a program; Ruff refuses it |
| `src/astrocyte/rvc/` | RV-C CAN telemetry: typed decoder + `astro-rvc-bridge` (SocketCAN↔MQTT), [ADR-012](docs/adr/ADR-012-rvc-telemetry-architecture.md) |
| `src/astrocyte/cli/` | The `aios` CLI (argparse; talks to the API over HTTP, and `aios services` to the machine it runs on) |
| `web/` | React 19 + Vite + TypeScript + Zustand SPA (Node 24) |
| `deploy/{coach,gpu,vps}/` | Per-node Compose stacks (the coach is the reference deployment) |
| `docs/adr/`, `docs/runbooks/` | Decision records and operator runbooks |

## Everyday commands

All commands live in the [`Makefile`](Makefile) so local and CI never drift
(full guide: [`docs/development.md`](docs/development.md)).

| Command | What it does |
|---------|--------------|
| `make install` | `uv sync --all-extras` + `npm ci` + pre-commit install |
| `make check` | All gates: lint + type-check + tests (run before every push) |
| `make lint` | ruff (Python) + ESLint/Prettier (web) |
| `make typecheck` | mypy **strict** + `tsc --noEmit` |
| `make test` | pytest (+coverage, 80% floor) + Vitest |
| `make fmt` | Auto-format Python and web |
| `make security` | `pip-audit` + `npm audit` |
| `make docker-build` | Build the API image via compose |

Run the API: `uv run uvicorn astrocyte.api.app:create_app --factory`.
Run the CLI: `uv run aios --version`.

## Conventions

- **Commits:** [Conventional Commits](CONTRIBUTING.md) — `type(scope): summary`
  (e.g. `feat(ops): …`, `fix(coach): …`). Scopes track components.
- **Where:** day-to-day development is on the maintainer's GitLab (`origin`);
  GitHub (`github`) gets `main` and the tag at each release, where
  `release.yml` publishes the images and the release
  ([docs/runbooks/release.md](docs/runbooks/release.md)).
- **Branches:** one branch and one merge request per issue — `feat/`, `fix/`,
  `docs/`, `chore/`, `refactor/`, `test/` prefixes.
- **Merge requests:** target `main`, conventional title (the `mr-title` job),
  fill the template, link the tracking issue (`Closes #N`), component labels
  from `pm mr-labels`. **One signed commit**: the project fast-forwards the
  commit that was pushed; rebase a stale branch on a workstation, never with
  GitLab's Rebase button. Required jobs (`.gitlab-ci.yml`): `python-lint`,
  `python-test` (80% coverage), `rvc-vcan`, `platform`, `web-lint`, `docker-build`,
  `security`, plus `mr-title` and `changelog`.
- **CHANGELOG:** update `[Unreleased]` in the **same merge request** (Keep a Changelog).
  Release notes are extracted from it. **Never hand-edit a version** — versions
  derive from `v*` git tags (hatch-vcs).
- **Heavy dependencies** go in a per-phase optional-dependency **extra** in
  `pyproject.toml`, not the base install.
- **Multi-arch:** images build for `linux/amd64` **and** `linux/arm64` (the
  coach is a Pi 5) — don't break arm64.

## Decision records & project management

- **ADRs** (`docs/adr/`) are the decision-record format for significant
  architectural changes. Copy `docs/adr/template.md`, use the next free number
  (**check the directory** — currently the next free is ADR-022), and land the
  ADR **inside the implementation PR** that realizes it (repo precedent).
  *Amend* an accepted ADR (as ADR-012 was) rather than rewriting it.
- **Project management** ([ADR-009](docs/adr/ADR-009-project-management.md),
  [`docs/project-management.md`](docs/project-management.md)):
  pm-framework's GitLab edition. [`.gitlab/project.yml`](.gitlab/project.yml)
  is the declarative source of truth for labels, milestones and the board,
  reconciled by the framework's `pm sync`. Triage checklist: kind label (`epic`
  or `type:*`) + milestone (or `backlog`) + `component:*` + `phase-*` + link to
  the parent epic + `effort:*` when planned. `pm mr-labels` gives a merge
  request its `component:*` labels from `.gitlab/labeler.yml`.

## AI governance

Development-time AI automation is governed by [`AI_STRATEGY.md`](AI_STRATEGY.md).
Dev personas live in [`.github/agents/`](.github/agents/) and slash-command
prompts in [`.github/prompts/`](.github/prompts/) (mirrored into `.claude/` by
symlink). Nothing in `.github/agents/` executes at product runtime — the runtime
agents are the Python ones in `src/astrocyte/agents/`.
