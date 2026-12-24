"""What Astrocyte asks of a machine, whichever system it runs (ADR-020).

A description says *what* is wanted: containers, their data, a time of day. How a
machine does it stays in the implementation. The rules that hold on every machine
are here, in ``Platform``; an implementation only does what it is told.

An implementation acts on the machine it runs on, never on another one.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from graphlib import CycleError, TopologicalSorter
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, ValidationError, model_validator

from astrocyte.core.kinds import Host, Part, PathInside, Port, Slug, Text, matching


class PlatformError(RuntimeError):
    """The machine could not do what was asked. The message says why."""


_SLUG: TypeAdapter[str] = TypeAdapter(Slug)


def named(name: str) -> str:
    """A name as it was given, or ``PlatformError`` when it cannot be one.

    An implementation asks this of every name: it may become a part of a path.
    """
    try:
        return _SLUG.validate_python(name)
    except ValidationError as exc:
        raise PlatformError(exc.errors()[0]["msg"]) from None


# --- a service ---------------------------------------------------------------

Variable = Annotated[
    str, *matching(r"[A-Za-z_][A-Za-z0-9_]*", "a name for an environment variable")
]
Command = tuple[str, ...]


class Published(Part):
    """A port of a container, offered on the machine."""

    inside: Port
    outside: Port
    # Only the machine itself, unless it says otherwise.
    address: Host = "127.0.0.1"


class Container(Part):
    """One container of a service."""

    image: Text
    command: Command = ()
    environment: dict[Variable, str] = Field(default_factory=dict)
    # A variable that is given the path of a file, and the secret in that file.
    secrets: dict[Variable, Slug] = Field(default_factory=dict)
    # A folder inside, and the name of the data that is kept there.
    data: dict[PathInside, Slug] = Field(default_factory=dict)
    # A file inside, and what is in it. It can be read and run there, not changed.
    # Never a secret: it is part of the description.
    files: dict[PathInside, str] = Field(default_factory=dict)
    ports: tuple[Published, ...] = ()
    # `machine`: it finds and is found on the networks the machine is on, as a program
    # started there would be. It then answers at **every** address of the machine, and
    # the other containers do not find it by its name, nor it them.
    network: Literal["own", "machine"] = "own"
    # The containers that have to be well before this one starts.
    needs: tuple[Slug, ...] = ()
    # Run inside: it is well while this succeeds. Without one, the image's own.
    check: Command = ()
    # What its processes can share, when the platform's usual amount is too little.
    shared_memory_mb: Annotated[int, Field(ge=1)] | None = None
    # How long it may take to end, when that is longer than the platform waits.
    seconds_to_stop: Annotated[int, Field(ge=1)] | None = None


class Workload(Part):
    """Everything that runs for one service. The name is its entry's."""

    name: Slug
    containers: Annotated[dict[Slug, Container], Field(min_length=1)]

    @model_validator(mode="after")
    def _fits_together(self) -> Workload:
        taken: set[tuple[str, int]] = set()
        for id_, container in self.containers.items():
            for need in container.needs:
                if need not in self.containers:
                    raise ValueError(f"{id_} needs '{need}', which is not here")
            if both := container.secrets.keys() & container.environment.keys():
                raise ValueError(f"{id_}: {min(both)} is given twice")
            if both := container.data.keys() & container.files.keys():
                raise ValueError(f"{id_}: {min(both)} is given twice")
            if container.ports and container.network == "machine":
                raise ValueError(f"{id_}: it has the machine's ports already")
            for port in container.ports:
                if (port.address, port.outside) in taken:
                    raise ValueError(f"{id_}: port {port.outside} is already taken")
                taken.add((port.address, port.outside))
        try:
            TopologicalSorter(
                {id_: c.needs for id_, c in self.containers.items()}
            ).prepare()
        except CycleError as exc:
            raise ValueError(f"they need each other: {', '.join(exc.args[1])}") from exc
        return self

    def secrets(self) -> set[str]:
        return {name for c in self.containers.values() for name in c.secrets.values()}


Condition = Literal["absent", "stopped", "starting", "well", "unwell"]


@dataclass(frozen=True)
class State:
    """How one container is, and the machine's own words for it."""

    condition: Condition
    detail: str = ""


@dataclass(frozen=True)
class ServiceState:
    """How a service is: as well as the worst of its containers."""

    containers: Mapping[str, State] = field(default_factory=dict)

    @property
    def condition(self) -> Condition:
        found = {state.condition for state in self.containers.values()}
        if not found or found == {"absent"}:
            return "absent"
        if found == {"stopped"}:
            return "stopped"
        # One that is missing or stopped beside others that run is a fault.
        if found & {"unwell", "absent", "stopped"}:
            return "unwell"
        return "starting" if "starting" in found else "well"


# --- a job -------------------------------------------------------------------

Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class At(Part):
    """At a time of the machine's own clock, each day or on one day of the week.

    A run that was missed because the machine was off is made up for.
    """

    time: Annotated[str, *matching(r"(?:[01]\d|2[0-3]):[0-5]\d", "a time like 04:10")]
    weekday: Weekday | None = None


class Every(Part):
    """Again and again, the first time soon after it is scheduled."""

    minutes: Annotated[int, Field(ge=1)]


class Job(Part):
    """A command that runs by itself at some time, and ends."""

    name: Slug
    command: Annotated[Command, Field(min_length=1)]
    when: At | Every
    environment: dict[Variable, str] = Field(default_factory=dict)
    # As a container's: the variable is given the path of a file.
    secrets: dict[Variable, Slug] = Field(default_factory=dict)
    # One that hangs would keep every later run from starting.
    stop_after_minutes: Annotated[int, Field(ge=1)] = 60

    @model_validator(mode="after")
    def _once_each(self) -> Job:
        if both := self.secrets.keys() & self.environment.keys():
            raise ValueError(f"{min(both)} is given twice")
        return self


@dataclass(frozen=True)
class Run:
    """One run of a job that has ended."""

    ended: datetime
    ok: bool
    detail: str = ""


@dataclass(frozen=True)
class JobState:
    scheduled: bool = False
    last: Run | None = None
    # Kept through later failures: it is what a job's health is judged by.
    last_success: datetime | None = None


# --- the interface -----------------------------------------------------------


class Platform(ABC):
    """A machine that runs services and jobs, and keeps secrets."""

    # Whether a container can be on the machine's own network. It cannot where
    # containers run in a virtual machine.
    shares_its_network = True

    @abstractmethod
    def missing(self) -> list[str]:
        """What this machine lacks to do its part, one line for each thing."""

    # Services

    def apply(self, workload: Workload) -> None:
        """Make the service run as described, changing only what is different.

        Returns once it is started, which is before it is well.
        """
        for id_, container in workload.containers.items():
            if container.network == "machine" and not self.shares_its_network:
                raise PlatformError(
                    f"{workload.name}: {id_} needs the machine's own network, "
                    "which containers cannot have here"
                )
        self._have_secrets(workload.name, workload.secrets())
        self._apply(workload)

    @abstractmethod
    def _apply(self, workload: Workload) -> None: ...

    @abstractmethod
    def workload(self, service: str) -> Workload | None:
        """The service as it was last applied."""

    @abstractmethod
    def services(self) -> list[str]:
        """The services that were applied and not removed."""

    @abstractmethod
    def stop(self, service: str) -> None:
        """Stop it, also through a restart of the machine, until it is applied."""

    @abstractmethod
    def remove(self, service: str) -> None:
        """Forget the service. **Its data stays**, and is there if it comes back.

        Nothing here deletes data: that is for a person to do.
        """

    @abstractmethod
    def state(self, service: str) -> ServiceState:
        """How the service is right now."""

    @abstractmethod
    def logs(self, service: str, container: str, lines: int = 100) -> str:
        """The last lines one container wrote."""

    def wait_until_well(self, service: str, seconds: float = 300) -> ServiceState:
        """Wait for a service that is starting; returns how it is in the end."""
        until = time.monotonic() + seconds
        while (state := self.state(service)).condition == "starting":
            if time.monotonic() >= until:
                break
            time.sleep(min(1.0, seconds))
        return state

    # Jobs

    def schedule(self, job: Job) -> None:
        """Have the job run at its time from now on, also when nobody is signed in."""
        self._have_secrets(job.name, set(job.secrets.values()))
        self._schedule(job)

    @abstractmethod
    def _schedule(self, job: Job) -> None: ...

    @abstractmethod
    def job(self, name: str) -> Job | None:
        """The job as it was last scheduled."""

    @abstractmethod
    def jobs(self) -> list[str]:
        """The jobs that are scheduled."""

    @abstractmethod
    def unschedule(self, name: str) -> None:
        """Forget the job and what is known of its runs."""

    @abstractmethod
    def run_now(self, name: str) -> Run:
        """Run a scheduled job once, wait for it, and say how it went."""

    @abstractmethod
    def job_state(self, name: str) -> JobState:
        """When it last ran, and when it last succeeded."""

    @abstractmethod
    def job_output(self, name: str, lines: int = 100) -> str:
        """The last lines of the latest run."""

    # Secrets. None is ever read back: only what runs can open its file.

    def keep_secret(self, name: str, value: str) -> None:
        """Keep a secret, or change it. What uses it has the new one once applied."""
        if not value:
            raise PlatformError(f"the secret '{name}' is empty")
        self._keep_secret(name, value)

    @abstractmethod
    def _keep_secret(self, name: str, value: str) -> None: ...

    def forget_secret(self, name: str) -> None:
        """Delete a secret that nothing uses any more."""
        for service in self.services():
            workload = self.workload(service)
            if workload and name in workload.secrets():
                raise PlatformError(f"the secret '{name}' is still used by {service}")
        for id_ in self.jobs():
            job = self.job(id_)
            if job and name in job.secrets.values():
                raise PlatformError(f"the secret '{name}' is still used by {id_}")
        self._forget_secret(name)

    @abstractmethod
    def _forget_secret(self, name: str) -> None: ...

    @abstractmethod
    def secrets(self) -> list[str]:
        """The names of the secrets that are kept."""

    def _have_secrets(self, user: str, names: set[str]) -> None:
        if lacking := sorted(names - set(self.secrets())):
            raise PlatformError(
                f"{user} needs secrets that are not kept here: {', '.join(lacking)}"
            )
