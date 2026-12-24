"""Running a service from its entry (ADR-021).

``workload`` puts together what the catalog knows of an application and what only
the entry says: its version, where it answers and the name it has. The rest hands
that to the platform and waits until the service is well.
"""

from __future__ import annotations

import ipaddress
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from pydantic import ValidationError

from astrocyte.platform import Container, Platform, Published, ServiceState, Workload
from astrocyte.registry.apps import (
    App,
    AskedSecret,
    HowToRun,
    Known,
    MadeSecret,
    catalog,
    in_place,
)
from astrocyte.registry.entries import Deployment, FrontDoorAddress, Service
from astrocyte.registry.parts import PageHealth
from astrocyte.registry.render import upstream


class CannotRun(ValueError):
    """The entry does not say enough to run the service, or says otherwise."""


def _service(deployment: Deployment, id_: str) -> Service:
    if service := deployment.services.get(id_):
        return service
    raise CannotRun(f"{id_}: not one of `services`")


def how_to_run(deployment: Deployment, id_: str) -> tuple[App, HowToRun]:
    """What the catalog says about running the service's application."""
    service = _service(deployment, id_)
    if service.run_by != "astrocyte":
        raise CannotRun(f"{id_}: its entry says `run_by: {service.run_by}`")
    if service.app is None:
        raise CannotRun(f"{id_}: Astrocyte runs applications from the catalog only")
    app = catalog()[service.app]
    return app, app.run


def secret_name(id_: str, secret: str) -> str:
    """What the platform keeps a service's secret under."""
    return f"{id_}-{secret}"


def address(deployment: Deployment, id_: str) -> str:
    """Where a person opens the service."""
    at = _service(deployment, id_).address
    if not isinstance(at, FrontDoorAddress):
        raise CannotRun(f"{id_}.address: it needs one the front door serves")
    return f"https://{at.name}.{deployment.domain}"


def workload(deployment: Deployment, id_: str, folder: Path) -> Workload:
    """What to run for a service, from its entry and the catalog.

    ``folder`` is where the deployment's file is, and the files its entries name.
    """
    app, run = how_to_run(deployment, id_)
    service = deployment.services[id_]
    if service.version is None:
        raise CannotRun(
            f"{id_}.version: missing: say which {app.name} to run; "
            f"{app.checked} was tried"
        )
    url, at = address(deployment, id_), service.address
    assert isinstance(at, FrontDoorAddress)
    if at.scheme != "http":
        raise CannotRun(f"{id_}.address.scheme: {app.name} answers over http")
    host = at.host or deployment.machines[service.machine].address
    on_the_machine = run.containers[run.opens].network == "machine"
    if on_the_machine and at.port != app.port:
        raise CannotRun(
            f"{id_}.address.port: {app.name} is on the machine's own network, and "
            f"answers at {app.port}"
        )
    if not on_the_machine and not _is_ip_address(host):
        raise CannotRun(
            f"{id_}.address.host: give the IP address of {service.machine} that "
            f"{app.name} is to answer at: '{host}' is a name"
        )

    known: dict[Known, str] = {
        "version": service.version,
        "url": url,
        "host": url.removeprefix("https://"),
        "address": host,
    }
    containers = {}
    for name, container in run.containers.items():
        said: dict[str, Any] = {
            "image": in_place(container.image, known),
            "environment": {
                variable: in_place(value, known)
                for variable, value in container.environment.items()
            },
            "secrets": {
                variable: secret_name(id_, secret)
                for variable, secret in container.secrets.items()
            },
        }
        if name == run.opens:
            said["files"] = container.files | _own_files(id_, service, folder)
            if not on_the_machine:
                said["ports"] = (
                    Published(inside=app.port, outside=at.port, address=host),
                )
        try:
            containers[name] = Container.model_validate(container.model_dump() | said)
        except ValidationError as exc:
            raise CannotRun(f"{id_}.files: {exc.errors()[0]['msg']}") from None
    return Workload(name=id_, containers=containers)


def _is_ip_address(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def _own_files(id_: str, service: Service, folder: Path) -> dict[str, str]:
    """What is in the files an entry names, and in every file of a folder."""
    found = {}
    for inside, beside in service.files.items():
        path = folder / beside
        files = {inside: path}
        if path.is_dir():
            files = {
                f"{inside}/{file.relative_to(path).as_posix()}": file
                for file in sorted(path.rglob("*"))
                if file.is_file()
            }
        for where, file in files.items():
            try:
                found[where] = file.read_text(encoding="utf-8")
            except OSError as exc:
                raise CannotRun(f"{id_}.files: {file}: {exc.strerror}") from None
            except UnicodeDecodeError:
                raise CannotRun(f"{id_}.files: {file} is not a text") from None
    return found


def start(
    platform: Platform, deployment: Deployment, id_: str, machine: str, folder: Path
) -> None:
    """Start a service, or change it to what its entry says now."""
    wanted = workload(deployment, id_, folder)
    if (its := deployment.services[id_].machine) != machine:
        raise CannotRun(f"{id_}: it runs on {its}, and this is {machine}")
    _, run = how_to_run(deployment, id_)
    _have_secrets(platform, id_, run)
    platform.apply(wanted)


def _have_secrets(platform: Platform, id_: str, run: HowToRun) -> None:
    kept = platform.secrets()
    for name, secret in run.secrets.items():
        if isinstance(secret, AskedSecret) and secret_name(id_, name) not in kept:
            raise CannotRun(
                f"{id_}: it needs {secret.what}. "
                f"Give it with `aios services secret {id_} {name}`"
            )
    for name, secret in run.secrets.items():
        if isinstance(secret, MadeSecret) and secret_name(id_, name) not in kept:
            # Letters and digits: some applications take nothing else.
            made = secrets.token_hex(32)
            for other, text in secret.also.items():
                platform.keep_secret(
                    secret_name(id_, other), text.replace("{secret}", made)
                )
            # Last: where it is kept, the others are too.
            platform.keep_secret(secret_name(id_, name), made)


def give_secret(
    platform: Platform, deployment: Deployment, id_: str, name: str, value: str
) -> None:
    """Keep a secret that a person gives."""
    asked(deployment, id_, name)
    platform.keep_secret(secret_name(id_, name), value)


def asked(deployment: Deployment, id_: str, name: str) -> AskedSecret:
    """The secret of that name, when it is one a person gives."""
    app, run = how_to_run(deployment, id_)
    secret = run.secrets.get(name)
    if isinstance(secret, AskedSecret):
        return secret
    names = [n for n, s in run.secrets.items() if isinstance(s, AskedSecret)]
    raise CannotRun(
        f"{id_}: {app.name} asks a person for "
        + (f"no '{name}', only: {', '.join(names)}" if names else "no secret")
    )


@dataclass(frozen=True)
class Found:
    """How a service was in the end."""

    state: ServiceState
    # What is wrong with its health page, if it has one and it does not answer.
    page: str = ""

    @property
    def well(self) -> bool:
        return self.state.condition == "well" and not self.page


def wait_until_well(
    platform: Platform,
    deployment: Deployment,
    id_: str,
    seconds: float = 600,
    patience: float = 60,
) -> Found:
    """Wait until everything runs and the health page answers.

    Gives up on what stays unwell for longer than ``patience``: some applications
    restart once or twice before their database is there.
    """
    start = time.monotonic()
    unwell_since: float | None = None
    while True:
        found = Found(platform.state(id_), _page(deployment, id_))
        now = time.monotonic()
        if found.state.condition != "unwell":
            unwell_since = None
        elif unwell_since is None:
            unwell_since = now
        gone_on = unwell_since is not None and now - unwell_since >= patience
        if found.well or gone_on or now - start >= seconds:
            return found
        time.sleep(min(1.0, seconds, patience))


def _page(deployment: Deployment, id_: str) -> str:
    """What is wrong with the health page; nothing when it answers or there is none."""
    service = deployment.services[id_]
    if not isinstance(service.health, PageHealth):
        return ""
    page = service.health.page
    if page.startswith("/"):
        assert isinstance(service.address, FrontDoorAddress)
        page = f"{upstream(deployment, service, service.address)}{page}"
    try:
        answer = httpx.get(page, timeout=5)
    except httpx.HTTPError as exc:
        return f"{page}: {exc or type(exc).__name__}"
    return "" if answer.is_success else f"{page}: answers {answer.status_code}"
