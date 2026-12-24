"""Service entries: one description per service (ADR-018).

A deployment writes one file that names its machines and, for each service, the
address, sign-in, tunnels, backup and health check. What serves the front door,
the portal, the backups and the agents reads that file; none of them keeps a list
of its own. The guide is ``docs/service-entries.md``.

Two layers check it. The models below say what an entry may contain, and
``aios services schema`` publishes them as JSON Schema. ``_conflicts`` says what
no schema can: that names are unique and that what an entry points at exists.

An entry says *what* a service needs, never how one platform does it, so nothing
here names a container runtime or an init system (ADR-016).
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Hashable, Iterator
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    IPvAnyNetwork,
    StringConstraints,
    ValidationError,
)

# --- the kinds of text an entry holds ----------------------------------------

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"


def _matching(pattern: str, meaning: str) -> tuple[AfterValidator, Any]:
    """Require a pattern, and say what it means instead of quoting it."""

    def check(value: str) -> str:
        if re.fullmatch(pattern, value) is None:
            raise ValueError(f"'{value}' is not {meaning}")
        return value

    return AfterValidator(check), Field(json_schema_extra={"pattern": f"^{pattern}$"})


def _host(value: str) -> str:
    try:
        address = ipaddress.ip_address(value)
        # A zone (fe80::1%eth0) means something on one machine only.
        if getattr(address, "scope_id", None):
            raise ValueError
    except ValueError:
        if re.fullmatch(rf"{_LABEL}(?:\.{_LABEL})*", value, re.IGNORECASE) is None:
            raise ValueError(
                f"'{value}' is not a host name or an IP address (no scheme, no port)"
            ) from None
    return value


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Slug = Annotated[
    str,
    *_matching(_LABEL, "a name in lower-case letters, digits and hyphens"),
]
Host = Annotated[str, AfterValidator(_host)]
Url = Annotated[
    str,
    *_matching(
        r"https?://[^/\s@]+(?:/\S*)?",
        "an http or https address without a user name or password in it",
    ),
]
UrlPath = Annotated[str, *_matching(r"/\S*", "a path that starts with /")]
Page = Annotated[
    str,
    *_matching(
        r"(?:https?://[^/\s@]+(?:/\S*)?|/\S*)",
        "a path that starts with / or a whole http or https address",
    ),
]
Port = Annotated[int, Field(ge=1, le=65535)]


class _Part(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Declined(_Part):
    """A decision not to: allowed where it is written down with its reason."""

    by: Literal["none"]
    reason: Text


# --- the parts of an entry ---------------------------------------------------


class FrontDoorAddress(_Part):
    """A name under the deployment's domain, served by the front door."""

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


class OwnAddress(_Part):
    """An address the service serves itself, past the front door."""

    by: Literal["own"]
    url: Url
    reach: Slug


Address = Annotated[FrontDoorAddress | OwnAddress, Field(discriminator="by")]


class SignIn(_Part):
    """Who signs a person in: the three ways of ADR-017."""

    by: Literal["openid-connect", "front-door", "own"]


class Tunnel(_Part):
    """One way in or out of the deployment."""

    name: Slug
    direction: Literal["in", "out"]
    who: Text
    to: Text
    close: Text


class Data(_Part):
    """One piece of a service's data, and how a consistent copy is taken."""

    what: Text
    how: Literal["files", "postgres", "mysql", "sqlite", "mongodb", "export"]


class Capture(_Part):
    """A backup made of the data listed."""

    by: Literal["capture"]
    data: Annotated[tuple[Data, ...], Field(min_length=1)]


class PageHealth(_Part):
    """Healthy while a page answers."""

    by: Literal["page"]
    page: Page


class StateHealth(_Part):
    """Healthy while the platform says it runs."""

    by: Literal["state"]
    # Which part of the service to ask about, when it is not named as the entry.
    part: Text | None = None


class JobHealth(_Part):
    """Healthy while a job's last success is recent enough."""

    by: Literal["job"]
    job: Text
    within_hours: Annotated[int, Field(ge=1)]


class Tile(_Part):
    """How the service appears on the portal."""

    group: Text
    description: Annotated[Text, Field(max_length=80)]
    icon: Text | None = None
    # A page to open for a service that has no address of its own.
    link: Url | None = None


class Service(_Part):
    """One service: everything the rest of the system needs to know about it."""

    name: Text
    machine: Slug
    run_by: Literal["astrocyte", "own-tool", "nobody"]
    address: Address | None = None
    sign_in: Annotated[SignIn | Declined, Field(discriminator="by")]
    tunnels: tuple[Tunnel, ...] = ()
    backup: Annotated[Capture | Declined, Field(discriminator="by")]
    health: Annotated[PageHealth | StateHealth | JobHealth, Field(discriminator="by")]
    tile: Tile | None = None


class Machine(_Part):
    """A machine services run on. ``address`` is where the front door finds it."""

    address: Host
    description: Text | None = None


class Deployment(_Part):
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


class DeploymentError(ValueError):
    """The file is not a valid deployment. ``problems`` has one line for each."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


def load_deployment(path: Path | str) -> Deployment:
    """Read and check a deployment's file; ``DeploymentError`` lists what is wrong."""
    return parse_deployment(Path(path).read_text(encoding="utf-8"))


def read_mapping(text: str) -> dict[str, Any]:
    """Read YAML that is a map, and refuse a key that is there twice."""
    try:
        # A SafeLoader that also refuses a key given twice.
        document = yaml.load(text, Loader=_UniqueKeyLoader)
    except yaml.MarkedYAMLError as exc:
        line = f"line {exc.problem_mark.line + 1}: " if exc.problem_mark else ""
        raise DeploymentError([f"{line}{exc.problem}"]) from None
    if not isinstance(document, dict):
        raise DeploymentError(["the file is not a list of keys and values"])
    return document


def parse_deployment(text: str) -> Deployment:
    document = read_mapping(text)
    try:
        deployment = Deployment.model_validate(document)
    except ValidationError as exc:
        raise DeploymentError([_in_plain_words(e) for e in exc.errors()]) from None
    if problems := list(_conflicts(deployment)):
        raise DeploymentError(problems)
    return deployment


class _UniqueKeyLoader(yaml.SafeLoader):
    """YAML keeps the last of two equal keys, which would drop a service unseen."""

    def construct_mapping(
        self, node: yaml.MappingNode, deep: bool = False
    ) -> dict[Hashable, Any]:
        seen: set[object] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=True)
            if isinstance(key, Hashable):
                if key in seen:
                    raise yaml.MarkedYAMLError(
                        problem=f"'{key}' is there twice",
                        problem_mark=key_node.start_mark,
                    )
                seen.add(key)
        return super().construct_mapping(node, deep=deep)


# What to write for a part that has to be decided and is not there.
_MISSING = {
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
