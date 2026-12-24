"""A Linux machine: Docker Compose, systemd timers and files (ADR-020).

Everything belongs to the user Astrocyte runs as, and nothing needs root: the
user's own systemd runs the jobs, and the files are under ``home``. A Compose
project and a systemd unit are both named ``aios-<name>``.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from astrocyte.platform.base import (
    At,
    Container,
    Job,
    JobState,
    Platform,
    PlatformError,
    Run,
    ServiceState,
    State,
    Workload,
    named,
)

_SECRETS_INSIDE = "/run/secrets"
# The first that lists its containers one per line (`ps --format json`).
_COMPOSE = (2, 21)
# Pulling the images of a service on a slow line, or waiting for it to end.
_LONG = 60 * 60

# Written after every run, however it ended. systemd forgets a run when the machine
# restarts, and a success when a failure follows it.
_RECORD = (
    'printf "%s %s %s %s\\n" '
    '"$(date +%s)" "$INVOCATION_ID" "$SERVICE_RESULT" "$EXIT_STATUS" >"$0.new" '
    '&& mv "$0.new" "$0" '
    '&& if [ "$SERVICE_RESULT" = success ]; then cp "$0" "$0-success"; fi'
)


class LinuxPlatform(Platform):
    # How a container's check is timed. Until `start_period` is over, a failure
    # means it is still starting.
    timing: Mapping[str, Any] = {
        "interval": "30s",
        "timeout": "10s",
        "retries": 3,
        "start_period": "60s",
        "start_interval": "2s",
    }

    def __init__(self, home: Path | None = None) -> None:
        data = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share"
        self._home = home or Path(data) / "astrocyte"
        # Where the user's systemd looks for units.
        self._units = Path.home() / ".config/systemd/user"

    def missing(self) -> list[str]:
        lacks = []
        try:
            _run("docker", "version", "--format", "{{.Server.Version}}")
            version = _run("docker", "compose", "version", "--short").strip()
            found = re.search(r"(\d+)\.(\d+)", version)
            if not found or (int(found[1]), int(found[2])) < _COMPOSE:
                wanted = ".".join(map(str, _COMPOSE))
                lacks.append(f"Docker Compose is {version}, and has to be {wanted}")
        except PlatformError as exc:
            lacks.append(f"Docker with Compose: {exc}")
        try:
            _systemctl("show", "--property=Version")
        except PlatformError as exc:
            lacks.append(f"systemd for this user: {exc}")
        if not _lingers():
            lacks.append(_NO_LINGER)
        return lacks

    # --- services ------------------------------------------------------------

    def _apply(self, workload: Workload) -> None:
        at = self._at("services", workload.name)
        at.mkdir(mode=0o700, parents=True, exist_ok=True)
        files = {
            self._file(workload.name, text): text
            for container in workload.containers.values()
            for text in container.files.values()
        }
        for file, text in files.items():
            file.parent.mkdir(mode=0o700, exist_ok=True)
            _write(file, text, mode=0o555)
        _write(at / "workload.json", workload.model_dump_json(indent=2))
        _write(at / "compose.yaml", self._compose_file(workload))
        (at / "stopped").unlink(missing_ok=True)
        self._compose(
            workload.name, "up", "--detach", "--remove-orphans", seconds=_LONG
        )
        for file in (at / "files").glob("*"):
            if file not in files:
                file.unlink()

    def _file(self, service: str, text: str) -> Path:
        """Named after what is in it, so Compose sees a change and starts anew."""
        name = hashlib.sha256(text.encode()).hexdigest()
        return self._at("services", service) / "files" / name

    def _compose_file(self, workload: Workload) -> str:
        volumes = {n for c in workload.containers.values() for n in c.data.values()}
        document = {
            "name": f"aios-{workload.name}",
            "services": {
                id_: self._service(workload, container)
                for id_, container in workload.containers.items()
            },
            "volumes": {name: {} for name in sorted(volumes)},
        }
        return yaml.safe_dump(document, sort_keys=False, allow_unicode=True)

    def _service(self, workload: Workload, container: Container) -> dict[str, Any]:
        used = sorted(set(container.secrets.values()))
        paths = {v: f"{_SECRETS_INSIDE}/{s}" for v, s in container.secrets.items()}
        service: dict[str, Any] = {
            "image": _literal(container.image),
            "restart": "unless-stopped",
            "environment": {
                name: _literal(value)
                for name, value in {**container.environment, **paths}.items()
            },
            "ports": [
                {
                    "target": port.inside,
                    "published": str(port.outside),
                    "host_ip": port.address,
                }
                for port in container.ports
            ],
            "volumes": [
                *(
                    {"type": "volume", "source": name, "target": folder}
                    for folder, name in container.data.items()
                ),
                *(
                    _mount(self._file(workload.name, text), path)
                    for path, text in container.files.items()
                ),
                *(
                    _mount(self._at("secrets", name), f"{_SECRETS_INSIDE}/{name}")
                    for name in used
                ),
            ],
            # A changed secret changes this, so Compose starts the container anew.
            "labels": {
                "astrocyte.secrets": " ".join(
                    str(self._at("secrets", name).stat().st_mtime_ns) for name in used
                )
            },
            "logging": {
                "driver": "json-file",
                "options": {"max-size": "10m", "max-file": "3"},
            },
            "depends_on": {
                need: {
                    "condition": "service_healthy"
                    if workload.containers[need].check
                    else "service_started"
                }
                for need in container.needs
            },
        }
        if container.command:
            service["command"] = [_literal(word) for word in container.command]
        if container.network == "machine":
            service["network_mode"] = "host"
        if container.seconds_to_stop:
            service["stop_grace_period"] = f"{container.seconds_to_stop}s"
        if container.shared_memory_mb:
            service["shm_size"] = f"{container.shared_memory_mb}m"
        if container.check:
            check = ["CMD", *map(_literal, container.check)]
            service["healthcheck"] = {"test": check, **self.timing}
        return service

    def _compose(self, service: str, *words: str, seconds: float = 120) -> str:
        file = self._at("services", service) / "compose.yaml"
        return _run("docker", "compose", "--file", str(file), *words, seconds=seconds)

    def workload(self, service: str) -> Workload | None:
        text = _read(self._at("services", service) / "workload.json")
        return Workload.model_validate_json(text) if text else None

    def services(self) -> list[str]:
        return sorted(
            p.parent.name for p in self._home.glob("services/*/workload.json")
        )

    def stop(self, service: str) -> None:
        if self.workload(service):
            _write(self._at("services", service) / "stopped", "on purpose\n")
            self._compose(service, "stop", seconds=_LONG)

    def remove(self, service: str) -> None:
        if self.workload(service) is None:
            return
        # Without `--volumes`: the data stays.
        self._compose(service, "down", "--remove-orphans", seconds=_LONG)
        at = self._at("services", service)
        for file in at.glob("files/*"):
            file.unlink()
        for name in ("stopped", "compose.yaml", "workload.json"):
            (at / name).unlink(missing_ok=True)
        with contextlib.suppress(FileNotFoundError):
            (at / "files").rmdir()
        at.rmdir()

    def state(self, service: str) -> ServiceState:
        workload = self.workload(service)
        if workload is None:
            return ServiceState()
        rows = self._compose(service, "ps", "--all", "--format", "json").splitlines()
        on_purpose = (self._at("services", service) / "stopped").exists()
        found = {
            row["Service"]: _state(row, on_purpose) for row in map(json.loads, rows)
        }
        return ServiceState(
            {id_: found.get(id_, State("absent")) for id_ in workload.containers}
        )

    def logs(self, service: str, container: str, lines: int = 100) -> str:
        workload = self.workload(service)
        if workload is None or container not in workload.containers:
            raise PlatformError(f"there is no {container} of {service}")
        how = ("--no-color", "--no-log-prefix", "--tail", str(lines))
        return self._compose(service, "logs", *how, container)

    # --- jobs ----------------------------------------------------------------

    def _schedule(self, job: Job) -> None:
        program = shutil.which(job.command[0])
        if program is None:
            raise PlatformError(f"there is no program '{job.command[0]}' here")
        if not _lingers():
            raise PlatformError(_NO_LINGER)
        at = self._at("jobs", job.name)
        at.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._units.mkdir(parents=True, exist_ok=True)
        unit = f"aios-{job.name}"
        wrote_service = _write(
            self._units / f"{unit}.service", self._unit(job, program)
        )
        wrote_timer = _write(self._units / f"{unit}.timer", _timer(job))
        _write(at / "job.json", job.model_dump_json(indent=2))
        if wrote_service or wrote_timer:
            _systemctl("daemon-reload")
        _systemctl("enable", f"{unit}.timer")
        # A timer that already runs goes on counting, unless its times changed.
        _systemctl("restart" if wrote_timer else "start", f"{unit}.timer")

    def _unit(self, job: Job, program: str) -> str:
        at = self._at("jobs", job.name)
        paths = {v: str(self._at("secrets", s)) for v, s in job.secrets.items()}
        environment = "".join(
            f"Environment={_quoted(f'{name}={value}')}\n"
            for name, value in {**job.environment, **paths}.items()
        )
        # The output is a file: a user's journal is not kept on every machine. It is
        # opened again for each line below, so it is emptied by its removal.
        return (
            f"[Unit]\nDescription=Astrocyte job {job.name}\n\n"
            "[Service]\nType=oneshot\n"
            f"{environment}"
            f"ExecStartPre={_command('/bin/rm', '-f', str(at / 'output'))}\n"
            f"ExecStart={_command(program, *job.command[1:])}\n"
            f"ExecStopPost={_command('/bin/sh', '-c', _RECORD, str(at / 'run'))}\n"
            f"StandardOutput=append:{_percent(str(at / 'output'))}\n"
            "StandardError=inherit\n"
            f"TimeoutStartSec={job.stop_after_minutes}min\n"
        )

    def job(self, name: str) -> Job | None:
        text = _read(self._at("jobs", name) / "job.json")
        return Job.model_validate_json(text) if text else None

    def jobs(self) -> list[str]:
        return sorted(p.parent.name for p in self._home.glob("jobs/*/job.json"))

    def unschedule(self, name: str) -> None:
        if self.job(name) is None:
            return
        unit = f"aios-{name}"
        _systemctl("disable", "--now", f"{unit}.timer")
        _systemctl("stop", f"{unit}.service")
        # When it last ran: a job of the same name must not make up for old runs.
        # Fails when there is nothing to clean, as for a job that is not `At`.
        with contextlib.suppress(PlatformError):
            _systemctl("clean", "--what=state", f"{unit}.timer")
        # systemd lists a unit that failed until it is told to forget that.
        with contextlib.suppress(PlatformError):
            _systemctl("reset-failed", f"{unit}.service")
        for kind in ("service", "timer"):
            (self._units / f"{unit}.{kind}").unlink(missing_ok=True)
        _systemctl("daemon-reload")
        at = self._at("jobs", name)
        for file in ("output", "run.new", "run", "run-success", "job.json"):
            (at / file).unlink(missing_ok=True)
        at.rmdir()

    def run_now(self, name: str) -> Run:
        job = self.job(name)
        if job is None:
            raise PlatformError(f"there is no job '{name}'")
        record = self._at("jobs", name) / "run"
        unit = f"aios-{name}.service"
        before = _read(record)
        trouble = ""
        try:
            _systemctl("start", unit, seconds=job.stop_after_minutes * 60 + 120)
        except PlatformError as exc:
            trouble = str(exc)  # a job that fails, too: the record says which
        # systemd is done with the start before it has written the record.
        until = time.monotonic() + 30
        while (text := _read(record)) == before:
            if time.monotonic() > until:
                raise PlatformError(trouble or f"{name} left no record of its run")
            time.sleep(0.1)
        return _ended(text, job)

    def job_state(self, name: str) -> JobState:
        job = self.job(name)
        if job is None:
            return JobState()
        last = _read(self._at("jobs", name) / "run")
        success = _read(self._at("jobs", name) / "run-success")
        timer = _systemctl(
            "show", "--property=ActiveState", "--value", f"aios-{name}.timer"
        )
        return JobState(
            scheduled=timer.strip() == "active",
            last=_ended(last, job) if last else None,
            last_success=_ended(success, job).ended if success else None,
        )

    def job_output(self, name: str, lines: int = 100) -> str:
        text = _read(self._at("jobs", name) / "output")
        return "".join(text.splitlines(keepends=True)[-lines:])

    # --- secrets -------------------------------------------------------------

    def _keep_secret(self, name: str, value: str) -> None:
        file = self._at("secrets", name)
        file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Readable for all, in a folder that only its owner can enter: a container
        # may read it as any user, and on the machine nobody else gets this far.
        _write(file, value, mode=0o444, always=True)

    def _forget_secret(self, name: str) -> None:
        self._at("secrets", name).unlink(missing_ok=True)

    def secrets(self) -> list[str]:
        found = self._home.glob("secrets/*")
        return sorted(p.name for p in found if not p.name.startswith("."))

    # --- files ---------------------------------------------------------------

    def _at(self, kind: str, name: str) -> Path:
        """Where something is kept."""
        return self._home / kind / named(name)


_NO_LINGER = "jobs end when nobody is signed in, until you run `loginctl enable-linger`"


# --- programs ----------------------------------------------------------------


def _run(*command: str, seconds: float = 60) -> str:
    """Run a program and return what it wrote; ``PlatformError`` when it fails."""
    # A stray COMPOSE_FILE or COMPOSE_PROFILES would change what Compose does.
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("COMPOSE_")
    }
    # Not set in a cron job or a plain SSH command, and the user's systemd needs it.
    environment.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    try:
        done = subprocess.run(
            command,
            env=environment,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=seconds,
        )
    except FileNotFoundError:
        raise PlatformError(f"there is no program '{command[0]}' here") from None
    except subprocess.TimeoutExpired:
        raise PlatformError(
            f"{command[0]} did not finish in {seconds:.0f} seconds"
        ) from None
    if done.returncode:
        said = " / ".join((done.stderr or done.stdout).strip().splitlines()[-5:])
        raise PlatformError(f"{command[0]}: {said or f'exit code {done.returncode}'}")
    return done.stdout


def _systemctl(*words: str, seconds: float = 60) -> str:
    return _run("systemctl", "--user", *words, seconds=seconds)


def _lingers() -> bool:
    """Whether the user's systemd runs while the user is not signed in."""
    try:
        return "yes" in _run(
            "loginctl", "show-user", str(os.getuid()), "--property=Linger"
        )
    except PlatformError:
        return False  # not signed in and not lingering: it does not know the user


# --- reading and writing -----------------------------------------------------


def _read(file: Path) -> str:
    try:
        return file.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return ""


def _write(file: Path, text: str, mode: int = 0o600, always: bool = False) -> bool:
    """Write a file whole or not at all; says whether it was changed."""
    if not always and _read(file) == text:
        return False
    new = file.with_name(f".{file.name}.new")
    new.unlink(missing_ok=True)
    with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as to:
        to.write(text.encode())
        os.fchmod(to.fileno(), mode)
        to.flush()
        os.fsync(to.fileno())
    new.replace(file)
    return True


def _mount(file: Path, inside: str) -> dict[str, Any]:
    """A file of the machine, to be read in a container."""
    return {
        "type": "bind",
        "source": _literal(str(file)),
        "target": _literal(inside),
        "read_only": True,
        # Compose's own `secrets` sets no SELinux label. Neither does a mount
        # with `create_host_path: false`: that one drops the label unsaid.
        "bind": {"selinux": "z"},
    }


def _literal(text: str) -> str:
    """Compose puts variables in where it sees a `$`."""
    return text.replace("$", "$$")


def _percent(text: str) -> str:
    return text.replace("%", "%%")


def _quoted(text: str) -> str:
    """One word of a unit file, as it is."""
    for character, written in (("\\", "\\\\"), ('"', '\\"'), ("\n", "\\n")):
        text = text.replace(character, written)
    return f'"{_percent(text)}"'


def _command(*words: str) -> str:
    return " ".join(_quoted(word).replace("$", "$$") for word in words)


# --- what the machine says ---------------------------------------------------


def _state(row: Mapping[str, Any], on_purpose: bool) -> State:
    """One line of `docker compose ps`."""
    says, health = row["State"], row.get("Health", "")
    detail = row.get("Status", "")
    if says == "running":
        if health == "unhealthy":
            return State("unwell", detail)
        return State("starting" if health == "starting" else "well", detail)
    # Docker says `exited` of a container that was stopped and of one that broke.
    stopped = says == "exited" and on_purpose
    return State("stopped" if stopped else "unwell", detail or says)


def _timer(job: Job) -> str:
    if isinstance(job.when, At):
        day = f"{job.when.weekday.capitalize()} " if job.when.weekday else ""
        times = f"OnCalendar={day}*-*-* {job.when.time}:00\nPersistent=true\n"
    else:
        times = f"OnActiveSec=1min\nOnUnitActiveSec={job.when.minutes}min\n"
    return (
        f"[Unit]\nDescription=Astrocyte job {job.name}\n\n"
        f"[Timer]\n{times}AccuracySec=10s\n\n"
        "[Install]\nWantedBy=timers.target\n"
    )


def _ended(record: str, job: Job) -> Run:
    """One line that ``_RECORD`` wrote."""
    epoch, _, result, status = [*record.split(), "?"][:4]
    why = {
        "success": "",
        "exit-code": f"ended with exit code {status}",
        "signal": f"ended by the signal {status}",
        "timeout": f"stopped after {job.stop_after_minutes} minutes",
    }.get(result, result)
    return Run(datetime.fromtimestamp(int(epoch), UTC), result == "success", why)
