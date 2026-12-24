"""The catalog: what is known about an application, whoever runs it (ADR-019),
and how Astrocyte runs it (ADR-021).

One file per application in ``catalog/``, shipped with Astrocyte. An entry that
names one with ``app`` leaves out what the catalog knows and may still say it
differently. What only the deployment can decide is never here: the machine, who
can reach the service and who signs people in.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Mapping
from functools import cache
from importlib import resources
from typing import Annotated, Any, Literal, get_args

from pydantic import Field, ValidationError, model_validator

from astrocyte.core.kinds import Part, Port, Slug, Text, Url, matching
from astrocyte.platform import Container, Workload
from astrocyte.registry.parts import (
    Capture,
    Declined,
    PageHealth,
    StateHealth,
    read_mapping,
)

# One word: with the service's name before it, it cannot be mistaken for another's.
SecretName = Annotated[str, *matching(r"[a-z0-9]+", "one word in lower-case letters")]


class MadeSecret(Part):
    """A secret nobody has to know. It is made when the service first starts."""

    by: Literal["astrocyte"]
    # The same secret, written as something else that has it inside, by its own name:
    # an address with the password in it. `{secret}` is where it goes.
    also: dict[SecretName, Text] = Field(default_factory=dict)


class AskedSecret(Part):
    """A secret a person has to know, and gives before the service starts."""

    by: Literal["person"]
    what: Text


# What only an entry can say, for an image or a variable to have in it.
Known = Literal["version", "url", "host", "address"]
_PLACE = re.compile(r"\{([a-z_]+)\}")


def in_place(text: str, known: Mapping[Known, str]) -> str:
    """The text with ``{url}`` and its like replaced."""
    try:
        return _PLACE.sub(lambda found: known[found[1]], text)  # type: ignore[index]
    except KeyError as exc:
        raise ValueError(f"nothing is known as {exc}") from None


class HowToRun(Part):
    """The containers of an application, and the secrets between them."""

    containers: Annotated[dict[Slug, Container], Field(min_length=1)]
    # The container that answers at the application's port.
    opens: Slug
    secrets: dict[
        SecretName, Annotated[MadeSecret | AskedSecret, Field(discriminator="by")]
    ] = Field(default_factory=dict)
    # Whoever opens it first becomes its owner.
    first_visitor_owns_it: bool = False

    @model_validator(mode="after")
    def _fits_together(self) -> HowToRun:
        # The platform's own rules, for a mistake to show when the file is read.
        Workload(name="any", containers=self.containers)
        if self.opens not in self.containers:
            raise ValueError(f"opens: '{self.opens}' is not one of the containers")
        used = {name for c in self.containers.values() for name in c.secrets.values()}
        names = [*self.secrets]
        for secret in self.secrets.values():
            if isinstance(secret, MadeSecret):
                names += secret.also
        if len(names) != len(set(names)) or used - set(names):
            raise ValueError("secrets: each one that is used has to be there once")
        for id_, container in self.containers.items():
            if container.ports:
                raise ValueError(f"{id_}.ports: the entry says where it answers")
            for text in (container.image, *container.environment.values()):
                in_place(text, dict.fromkeys(get_args(Known), ""))
        return self


class App(Part):
    """One application."""

    name: Text
    description: Text = Field(max_length=80)
    icon: Text
    source: Url
    licence: Text
    # The version these facts were read from and tried with. Which one to run is the
    # entry's to say.
    checked: Text
    port: Port
    # The ways it can sign a person in by itself.
    sign_in: tuple[Literal["openid-connect", "own"], ...]
    backup: Capture | Declined = Field(discriminator="by")
    health: PageHealth | StateHealth = Field(discriminator="by")
    # Left out while Astrocyte cannot run it.
    run: HowToRun | None = None


@cache
def catalog() -> Mapping[str, App]:
    """Every application, by the name an entry gives in ``app``."""
    apps: dict[str, App] = {}
    for file in resources.files("astrocyte.registry").joinpath("catalog").iterdir():
        if file.name.endswith(".yaml"):
            document = read_mapping(file.read_text(encoding="utf-8"))
            try:
                app = App.model_validate(document)
            except ValidationError as exc:
                raise RuntimeError(f"catalog/{file.name}: {exc}") from exc
            apps[file.name.removesuffix(".yaml")] = app
    return dict(sorted(apps.items()))


def filled_in(service: Mapping[str, Any], app: App) -> dict[str, Any]:
    """An entry as it was written, with what it leaves out taken from the catalog.

    A part is taken whole or not at all: an entry with a backup of its own keeps
    exactly that one.
    """
    parts = app.model_dump(mode="json", include={"name", "backup", "health"})
    entry = {**parts, "run_by": "astrocyte", **service}
    address, tile = entry.get("address"), entry.get("tile")
    if isinstance(address, dict) and address.get("by") == "front-door":
        entry["address"] = {"port": app.port, **address}
    if isinstance(tile, dict):
        shown = {"description": app.description, "icon": app.icon}
        entry["tile"] = {**shown, **tile}
    return entry


def nearest(name: str) -> str:
    """What may have been meant, to end a sentence with."""
    close = difflib.get_close_matches(name, catalog(), n=1)
    return f": did you mean '{close[0]}'?" if close else ""
