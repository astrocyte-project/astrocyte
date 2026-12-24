"""A machine that is nothing but memory (ADR-020).

For the tests of whatever uses a platform. It starts nothing: ``behaves`` says how
a command would have gone. Time does not pass here either, so a job runs only when
it is told to.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

from astrocyte.platform.base import (
    Command,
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


@dataclass(frozen=True)
class Program:
    """What a container or a job is started with, as it sees it."""

    command: Command
    environment: Mapping[str, str] = field(default_factory=dict)
    # By variable: what is in the file its path leads to.
    secrets: Mapping[str, str] = field(default_factory=dict)
    # By folder: the files in it, which the program may change.
    data: Mapping[str, dict[str, str]] = field(default_factory=dict)
    # By path: what is in a file it was given.
    files: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Outcome:
    """How a program went: what it wrote, and the exit code it ended with.

    Without a code it did as it should: a container runs on, and a job succeeded.
    """

    output: str = ""
    code: int | None = None


def _as_it_should(_: Program) -> Outcome:
    return Outcome()


@dataclass
class _Container:
    as_started: tuple[Container, Program]
    state: State
    output: str


class MemoryPlatform(Platform):
    def __init__(self, behaves: Callable[[Program], Outcome] = _as_it_should) -> None:
        self._behaves = behaves
        self._workloads: dict[str, Workload] = {}
        self._running: dict[str, dict[str, _Container]] = {}
        self._data: dict[tuple[str, str], dict[str, str]] = {}
        self._jobs: dict[str, Job] = {}
        self._runs: dict[str, JobState] = {}
        self._outputs: dict[str, str] = {}
        self._secrets: dict[str, str] = {}

    def missing(self) -> list[str]:
        return []

    # Services

    def _apply(self, workload: Workload) -> None:
        self._workloads[workload.name] = workload
        before = self._running.get(workload.name, {})
        now = self._running[workload.name] = {}
        waiting = dict(workload.containers)
        while waiting:
            id_ = next(i for i, c in waiting.items() if not waiting.keys() & c.needs)
            container = waiting.pop(id_)
            for need in container.needs:
                checked = workload.containers[need].check
                if checked and now[need].state.condition != "well":
                    raise PlatformError(f"{need} is not well, and {id_} needs it")
            now[id_] = self._start(workload.name, container, before.get(id_))

    def _start(
        self, service: str, container: Container, before: _Container | None
    ) -> _Container:
        program = Program(
            container.command,
            container.environment,
            {name: self._secrets[of] for name, of in container.secrets.items()},
            {
                folder: self._data.setdefault((service, name), {})
                for folder, name in container.data.items()
            },
            container.files,
        )
        as_started = (container, program)
        if (
            before
            and before.as_started == as_started
            and before.state.condition != "stopped"
        ):
            return before
        went = self._behaves(program)
        if went.code is not None:
            state = State("unwell", f"ended with exit code {went.code}")
        elif container.check and (
            code := self._behaves(replace(program, command=container.check)).code
        ):
            state = State("unwell", f"its check ended with exit code {code}")
        else:
            state = State("well")
        return _Container(as_started, state, went.output)

    def workload(self, service: str) -> Workload | None:
        return self._workloads.get(named(service))

    def services(self) -> list[str]:
        return sorted(self._workloads)

    def stop(self, service: str) -> None:
        for container in self._running.get(named(service), {}).values():
            container.state = State("stopped")

    def remove(self, service: str) -> None:
        self._workloads.pop(named(service), None)
        self._running.pop(service, None)

    def state(self, service: str) -> ServiceState:
        workload = self.workload(service)
        running = self._running.get(service, {})
        return ServiceState(
            {
                id_: running[id_].state if id_ in running else State("absent")
                for id_ in (workload.containers if workload else ())
            }
        )

    def logs(self, service: str, container: str, lines: int = 100) -> str:
        try:
            output = self._running[named(service)][container].output
        except KeyError:
            raise PlatformError(f"there is no {container} of {service}") from None
        return _last(output, lines)

    # Jobs

    def _schedule(self, job: Job) -> None:
        self._jobs[job.name] = job
        self._runs.setdefault(job.name, JobState(scheduled=True))

    def job(self, name: str) -> Job | None:
        return self._jobs.get(named(name))

    def jobs(self) -> list[str]:
        return sorted(self._jobs)

    def unschedule(self, name: str) -> None:
        for known in (self._jobs, self._runs, self._outputs):
            known.pop(named(name), None)

    def run_now(self, name: str) -> Run:
        if (job := self.job(name)) is None:
            raise PlatformError(f"there is no job '{name}'")
        secrets = {name: self._secrets[of] for name, of in job.secrets.items()}
        went = self._behaves(Program(job.command, job.environment, secrets))
        ok = not went.code
        detail = "" if ok else f"ended with exit code {went.code}"
        run = Run(datetime.now(UTC), ok, detail)
        success = run.ended if ok else self._runs[name].last_success
        self._runs[name] = JobState(True, run, success)
        self._outputs[name] = went.output
        return run

    def job_state(self, name: str) -> JobState:
        return self._runs.get(named(name), JobState())

    def job_output(self, name: str, lines: int = 100) -> str:
        return _last(self._outputs.get(named(name), ""), lines)

    # Secrets

    def _keep_secret(self, name: str, value: str) -> None:
        self._secrets[named(name)] = value

    def _forget_secret(self, name: str) -> None:
        self._secrets.pop(named(name), None)

    def secrets(self) -> list[str]:
        return sorted(self._secrets)


def _last(text: str, lines: int) -> str:
    return "".join(text.splitlines(keepends=True)[-lines:])
