"""Service entries: one description per service (ADR-018).

A deployment writes one file that names its machines and, for each service, the
address, sign-in, tunnels, backup and health check. What serves the front door,
the portal, the backups and the agents reads that file; none of them keeps a list
of its own. The guide is ``docs/service-entries.md``.

Two layers check it. The models below say what an entry may contain, and
``aios services schema`` publishes them as JSON Schema. ``_conflicts`` says what
no schema can: that names are unique and that what an entry points at exists.

An entry may name an application from the catalog (``apps.py``) and leave out what
the catalog knows. It is filled in before anything is checked, so what reads a
``Deployment`` finds every part there and never asks the catalog.

An entry says *what* a service needs, never how one platform does it, so nothing
here names a container runtime or an init system (ADR-016).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    ConfigDict,
    Field,
    IPvAnyNetwork,
    ValidationError,
)

from astrocyte.core.kinds import (
    Host,
    Part,
    PathInside,
    Port,
    Slug,
    Text,
    Url,
    UrlPath,
    Version,
)
from astrocyte.registry.apps import catalog, filled_in, nearest
from astrocyte.registry.parts import (
    Capture,
    Declined,
    DeploymentError,
    PageHealth,
    StateHealth,
    read_mapping,
)

# --- the parts of an entry ---------------------------------------------------


def _optional(part: str) -> Callable[[dict[str, Any]], None]:
    """For the published schema: ``_may_name_an_app`` says when it is required."""
    return lambda schema: schema["required"].remove(part)


class FrontDoorAddress(Part):
    """A name under the deployment's domain, served by the front door."""

    model_config = ConfigDict(json_schema_extra=_optional("port"))

    by: Literal["front-door"]
    name: Slug
    reach: Slug
    port: Port
    scheme: Literal["http", "https"] = "http"
    # Where the service answers, when that is not its machine's address.
    host: Host | None = None
    # The service's own certificate is one no authority signed.
    self_signed: bool = False
    # The page a person starts at, when it is not the root.
    path: UrlPath = "/"


class OwnAddress(Part):
    """An address the service serves itself, past the front door."""

    by: Literal["own"]
    url: Url
    reach: Slug


Address = Annotated[FrontDoorAddress | OwnAddress, Field(discriminator="by")]


class SignIn(Part):
    """Who signs a person in: the three ways of ADR-017."""

    by: Literal["openid-connect", "front-door", "own"]


class Tunnel(Part):
    """One way in or out of the deployment."""

    name: Slug
    direction: Literal["in", "out"]
    who: Text
    to: Text
    close: Text


class JobHealth(Part):
    """Healthy while a job's last success is recent enough."""

    by: Literal["job"]
    job: Text
    within_hours: Annotated[int, Field(ge=1)]


class Tile(Part):
    """How the service appears on the portal."""

    model_config = ConfigDict(json_schema_extra=_optional("description"))

    group: Text
    description: Annotated[Text, Field(max_length=80)]
    icon: Text | None = None
    # A page to open for a service that has no address of its own.
    link: Url | None = None


# What an entry with an `app` may leave out, besides the port and a tile's words.
_FROM_THE_CATALOG = ("name", "run_by", "backup", "health")


def _may_name_an_app(schema: dict[str, Any]) -> None:
    """For the published schema: those parts are required without an ``app`` only.

    The model describes an entry that is filled in, where nothing is missing.
    """
    schema["required"] = [
        part for part in schema["required"] if part not in _FROM_THE_CATALOG
    ]
    schema["if"] = {"required": ["app"], "properties": {"app": {"type": "string"}}}
    schema["else"] = {
        "required": list(_FROM_THE_CATALOG),
        "properties": {
            "address": {
                "if": {"properties": {"by": {"const": "front-door"}}},
                "then": {"required": ["port"]},
            },
            "tile": {"required": ["description"]},
        },
    }


def _beside(value: str) -> str:
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"'{value}' has to be beside or below the deployment's file")
    return value


# A file or a folder, from where the deployment's file is.
Beside = Annotated[Text, AfterValidator(_beside)]


class Service(Part):
    """One service: everything the rest of the system needs to know about it."""

    model_config = ConfigDict(json_schema_extra=_may_name_an_app)

    # The application, when the catalog has it.
    app: Slug | None = None
    # The version of the application to run. Astrocyte never picks one by itself.
    version: Version | None = None
    # The deployment's own files for it: where the application looks for one, and
    # where it is. It can read them and not change them.
    files: dict[PathInside, Beside] = Field(default_factory=dict)
    name: Text
    machine: Slug
    run_by: Literal["astrocyte", "own-tool", "nobody"]
    address: Address | None = None
    sign_in: Annotated[SignIn | Declined, Field(discriminator="by")]
    tunnels: tuple[Tunnel, ...] = ()
    backup: Annotated[Capture | Declined, Field(discriminator="by")]
    health: Annotated[PageHealth | StateHealth | JobHealth, Field(discriminator="by")]
    tile: Tile | None = None


class Machine(Part):
    """A machine services run on. ``address`` is where the front door finds it."""

    address: Host
    description: Text | None = None


class Deployment(Part):
    """A deployment's whole file."""

    version: Literal[1]
    domain: Host
    networks: Annotated[
        dict[Slug, Annotated[tuple[IPvAnyNetwork, ...], Field(min_length=1)]],
        Field(min_length=1),
    ]
    machines: Annotated[dict[Slug, Machine], Field(min_length=1)]
    groups: tuple[Text, ...] = ()
    services: Annotated[dict[Slug, Service], Field(min_length=1)]


# --- reading one -------------------------------------------------------------


def load_deployment(path: Path | str) -> Deployment:
    """Read and check a deployment's file; ``DeploymentError`` lists what is wrong."""
    return parse_deployment(Path(path).read_text(encoding="utf-8"))


def parse_deployment(text: str) -> Deployment:
    document = read_mapping(text)
    unknown = _fill_in(document)
    try:
        deployment = Deployment.model_validate(document)
    except ValidationError as exc:
        # What an unknown application would have filled in is not a second mistake.
        problems = [
            _in_plain_words(error)
            for error in exc.errors()
            if error["type"] != "missing" or error["loc"][1:2] not in unknown
        ]
        raise DeploymentError([*unknown.values(), *problems]) from None
    if unknown:
        raise DeploymentError(list(unknown.values()))
    if problems := list(_conflicts(deployment)):
        raise DeploymentError(problems)
    return deployment


def _fill_in(document: dict[str, Any]) -> dict[tuple[Any, ...], str]:
    """Put in what the catalog knows; returns the entries whose ``app`` it does not."""
    unknown: dict[tuple[Any, ...], str] = {}
    services = document.get("services")
    if not isinstance(services, dict):
        return unknown
    for id_, service in services.items():
        # Anything that is not text is left for the models to refuse.
        name = service.get("app") if isinstance(service, dict) else None
        if not isinstance(name, str):
            continue
        if app := catalog().get(name):
            services[id_] = filled_in(service, app)
        else:
            unknown[(id_,)] = (
                f"services.{id_}.app: '{name}' is not in the catalog{nearest(name)}"
            )
    return unknown


# What to write for a part that has to be decided and is not there.
_MISSING = {
    "name": "what a person calls it",
    "port": "where it answers on its machine",
    "machine": "say which of the deployment's machines it runs on",
    "run_by": "astrocyte, own-tool or nobody",
    "sign_in": "say who signs people in, or `by: none` with a reason",
    "backup": "say what to back up and how, or `by: none` with a reason",
    "health": "say how to tell that it is well: by a page, a state or a job",
    "reason": "`by: none` needs the reason written down",
}
_CHOICES = {"address", "sign_in", "backup", "health"}


def _in_plain_words(error: Any) -> str:
    where = [str(step) for step in error["loc"] if step != "[key]"]
    # Pydantic puts the chosen `by` after a choice: services, <name>, health, page, …
    if where[0] == "services" and len(where) > 3 and where[2] in _CHOICES:
        del where[3]
    place, key = ".".join(where), where[-1]
    kind, context = error["type"], error.get("ctx", {})
    if kind == "missing":
        hint = _MISSING.get(key)
        return f"{place}: missing" + (f": {hint}" if hint else "")
    if kind == "string_type" and key == "version" and len(where) > 1:
        return f"{place}: put it in quotes, or 1.10 is read as 1.1"
    if kind == "extra_forbidden":
        return f"{place}: no such key here"
    if kind == "union_tag_not_found":
        return f"{place}: missing `by`: {_MISSING.get(key, 'front-door or own')}"
    if kind == "union_tag_invalid":
        return (
            f"{place}: `by: {context['tag']}` is not one of {context['expected_tags']}"
        )
    message = str(error["msg"]).removeprefix("Value error, ")
    return f"{place}: {message[0].lower()}{message[1:]}"


def _conflicts(deployment: Deployment) -> Iterator[str]:
    """What the models cannot say: unique names, and references that exist."""
    front_door: dict[str, str] = {}
    urls: dict[str, str] = {}
    listeners: dict[tuple[str, int], str] = {}
    tunnels: dict[str, str] = {}
    tiles: dict[tuple[str, str], str] = {}

    def taken(seen: dict[Any, str], key: Any, service: str) -> str | None:
        """Who had ``key`` first, if somebody did."""
        first = seen.setdefault(key, service)
        return first if first != service else None

    for group in deployment.groups:
        if deployment.groups.count(group) > 1:
            yield f"groups: '{group}' is there twice"
            break
    for id_, service in deployment.services.items():
        at = f"services.{id_}"
        address = service.address
        machine = deployment.machines.get(service.machine)
        if machine is None:
            yield f"{at}.machine: '{service.machine}' is not one of `machines`"

        if address is not None and address.reach not in deployment.networks:
            yield f"{at}.address.reach: '{address.reach}' is not one of `networks`"
        if isinstance(address, FrontDoorAddress):
            if first := taken(front_door, address.name, id_):
                yield f"{at}.address.name: '{address.name}' is already {first}'s"
            host = address.host or (machine.address if machine else None)
            if host and (first := taken(listeners, (host, address.port), id_)):
                yield f"{at}.address.port: {host}:{address.port} is already {first}'s"
            if address.self_signed and address.scheme != "https":
                yield f"{at}.address.self_signed: only https has a certificate"
            # Caddy refuses its whole configuration for one of these.
            if (address.scheme, address.port) in {("http", 443), ("https", 80)}:
                yield (
                    f"{at}.address.scheme: port {address.port} is not "
                    f"{address.scheme}'s"
                )
        elif isinstance(address, OwnAddress):
            if first := taken(urls, address.url.rstrip("/"), id_):
                yield f"{at}.address.url: {address.url} is already {first}'s"

        if service.sign_in.by == "front-door" and not isinstance(
            address, FrontDoorAddress
        ):
            yield f"{at}.sign_in: the front door guards only an address it serves"
        if service.sign_in.by == "openid-connect" and address is None:
            yield f"{at}.sign_in: nobody can sign in to a service with no address"
        for part in ("version", "files"):
            if getattr(service, part) and not service.app:
                yield f"{at}.{part}: only for an `app` from the catalog"
        app = catalog()[service.app] if service.app else None
        if app and service.sign_in.by in {"openid-connect", "own"} - set(app.sign_in):
            offers = ", ".join([*app.sign_in, "front-door"])
            yield (
                f"{at}.sign_in: {app.name} does not offer `{service.sign_in.by}`, "
                f"only: {offers}"
            )

        health = service.health
        if isinstance(health, PageHealth):
            if address is None and health.page.startswith("/"):
                yield f"{at}.health.page: with no address, give the whole one here"
        elif isinstance(health, StateHealth) and service.run_by == "nobody":
            yield f"{at}.health: nothing here runs it, so there is no state to read"

        for tunnel in service.tunnels:
            if tunnel.name in tunnels:
                yield (
                    f"{at}.tunnels: '{tunnel.name}' is already {tunnels[tunnel.name]}'s"
                )
            tunnels[tunnel.name] = id_

        if tile := service.tile:
            if tile.group not in deployment.groups:
                yield f"{at}.tile.group: '{tile.group}' is not one of `groups`"
            if first := taken(tiles, (tile.group, service.name), id_):
                yield f"{at}.name: {first} has the same name in '{tile.group}'"
            if tile.link and address is not None:
                yield f"{at}.tile.link: the tile already opens the service's address"
