# Development Guide

How to set up Astrocyte locally, what CI enforces, and how to fix common
failures. The tooling decisions behind this are recorded in
[ADR-008](adr/ADR-008-dev-tooling-cicd.md).

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (manages Python; it will fetch Python 3.14
  for you — no system Python 3.14 required)
- Node.js 24 (see `web/.nvmrc`)
- Docker / Docker Compose (Podman works via its Docker CLI shim)

## One-time setup

```bash
make install      # uv sync + npm ci + pre-commit install
```

This installs Python and web dependencies and the git pre-commit hooks.

## Everyday commands

All commands are defined in the [`Makefile`](../Makefile) so local and CI runs
never drift:

| Command          | What it does                                        |
| ---------------- | --------------------------------------------------- |
| `make check`     | Run all gates: lint + type-check + tests            |
| `make lint`      | ruff (Python) + ESLint/Prettier (web)               |
| `make typecheck` | mypy (strict) + `tsc --noEmit`                      |
| `make test`      | pytest (+coverage) + Vitest                         |
| `make fmt`       | Auto-format Python and web                          |
| `make build`     | Build the web bundle                                |
| `make docker-build` | Build the API image via compose                  |
| `make security`  | `pip-audit` on `uv.lock` + `npm audit`              |

Run the API locally:

```bash
uv run uvicorn astrocyte.api.app:create_app --factory   # http://localhost:8000/health
uv run aios --version
```

Run the full stack in Docker:

```bash
docker compose up --build      # then: curl http://localhost:8000/health
```

Python extras (`rvc`, `ha`, `mcp`, `agents`) are always installed by
`make install` (`uv sync --all-extras`) and in CI — new subsystem code is not
optional at development time.

## RV subsystem specifics

- **SocketCAN is Linux-only** (by design — the bridge deploys to the coach
  Pi, ADR-012). Unit tests use python-can's in-process `virtual` bus, so
  `make test` passes on any OS.
- **vcan integration tests** (`pytest -m vcan`) need a `vcan0` interface and
  an MQTT broker; they auto-skip otherwise. Local setup (Linux):

  ```bash
  # Fedora needs the extra-modules package first:
  sudo dnf install kernel-modules-extra   # Ubuntu: linux-modules-extra-$(uname -r)
  sudo modprobe vcan
  sudo ip link add dev vcan0 type vcan && sudo ip link set up vcan0
  docker run -d -p 1883:1883 docker.io/library/eclipse-mosquitto:2 \
    mosquitto -c /mosquitto-no-auth.conf
  uv run pytest -m vcan --no-cov
  ```

- **The coach `sim` profile** (`deploy/coach/compose.yaml --profile sim`)
  runs the whole coach stack against a fixture replayer with no CAN hardware.
  It relies on host networking, so it is **Linux-only** (Docker Desktop on
  macOS/Windows can't do host networking). Compose bind mounts carry `:z`
  for SELinux hosts (Fedora).
- **Local arm64 image builds** (`docker buildx build --platform linux/arm64`)
  need QEMU binfmt handlers (`sudo dnf install qemu-user-static` on Fedora);
  CI covers this on every main push and release regardless.

## The platform interface's tests

`tests/test_platform.py` runs the same tests against every implementation of
[the platform interface](adr/ADR-020-platform-interface.md). `make test` uses only the
one in memory. To run them on your machine, with real containers and systemd timers:

```bash
loginctl enable-linger      # once: your timers then run while you are signed out
ASTROCYTE_TEST_PLATFORM=1 uv run pytest -m platform --no-cov
```

They need Docker with Compose 2.21 or later. Everything they make is named
`aios-test-…` and is removed again.

## What CI enforces

`.github/workflows/ci.yml` runs on every PR and push to `main`:

| Job          | Enforces                                                        |
| ------------ | --------------------------------------------------------------- |
| `python-lint`| `ruff check`, `ruff format --check`, `mypy src`                 |
| `python-test`| `pytest` with coverage; posts a coverage comment to the PR      |
| `web-lint`   | ESLint, Prettier, `tsc`, Vitest, and `vite build` in `web/`     |
| `docker-build`| Builds the API image from a clean context                      |
| `security`   | `pip-audit` on `uv.lock`, `npm audit --audit-level=high`, Trivy image scan |

Releases (`release.yml`) build and push images to GHCR and create a GitHub
Release when a `v*` tag is pushed.

Project management runs from `.gitlab/project.yml` with pm-framework's tools
(see [project-management.md](project-management.md)); nothing of it runs in CI.

### Where the checks run

Day-to-day development is moving to the maintainer's GitLab, where
`.gitlab-ci.yml` runs the same checks on self-hosted runners (Ubuntu 24.04
VMs, the shell executor): `python-lint`, `python-test`, `rvc-vcan`, `platform`,
`web-lint`, `docker-build` and `security` on every merge request and on
`main`, plus the pm-framework's two merge request rules (a Conventional
title, a `CHANGELOG.md` entry unless the `no-changelog` label is set). The
coach-sim e2e runs there on a nightly schedule, or by hand with `E2E=1`.

Every tool those jobs need (uv, Node, Docker's buildx and compose plugins,
Trivy, QEMU's binfmt image) is pinned in the file's `variables:` and checked
against its published SHA-256 or digest. The `rvc-vcan` job fails when its
tests skip themselves, so a missing `vcan0` or broker can't pass as green. So does
`platform`, which runs the platform interface's tests against the runner's own
Docker and systemd.

GitHub keeps the public source, the releases and the images: a `v*` tag
pushed to GitHub still runs `release.yml`, which publishes the amd64 and arm64
images to GHCR and the GitHub Release. How a release gets there:
[runbooks/release.md](runbooks/release.md).

## Troubleshooting CI failures

Reproduce almost everything locally with `make check` (and `make security` /
`make docker-build`).

- **`ruff check` failed** — run `make fmt` to auto-fix, then re-run `make lint`.
  Some lint rules (e.g. `B`, `SIM`) need a manual code change.
- **`ruff format --check` failed** — run `uv run ruff format .` (or `make fmt`).
- **`mypy` failed** — add/repair type annotations; mypy runs in `strict` mode.
  If a third-party import lacks stubs, add the package to the pre-commit mypy
  hook's `additional_dependencies` too.
- **Coverage below the floor** — add tests, or temporarily lower
  `--cov-fail-under` in `pyproject.toml` only as part of a deliberate change.
- **`web-lint` failed** — `cd web && npm run lint`/`format`/`typecheck`/`test`
  reproduce each step; `npm run format` fixes formatting.
- **`security` failed** — `make security` shows the advisory. Prefer bumping the
  affected dependency (Renovate usually has a merge request open). Trivy uses
  `ignore-unfixed`, so failures are fixable CVEs in the image.
- **`docker-build` failed** — `make docker-build` reproduces it. The build needs
  `pyproject.toml`, `uv.lock`, `src/`, and `README.md` in context; check
  `.dockerignore` if a needed file is missing.
- **Lockfile out of date** (`uv sync --frozen` errors in CI) — run `uv lock` and
  commit the updated `uv.lock`.
