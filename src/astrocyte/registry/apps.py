"""The catalog: what is known about an application, whoever runs it (ADR-019).

One file per application in ``catalog/``, shipped with Astrocyte. An entry that
names one with ``app`` leaves out what the catalog knows and may still say it
differently. What only the deployment can decide is never here: the machine, who
can reach the service and who signs people in.
"""

from __future__ import annotations

import difflib
from collections.abc import Mapping
from functools import cache
from importlib import resources
from typing import Any, Literal

from pydantic import Field, ValidationError

from astrocyte.core.kinds import Part, Port, Text, Url
from astrocyte.registry.parts import (
    Capture,
    Declined,
    PageHealth,
    StateHealth,
    read_mapping,
)


class App(Part):
    """One application."""

    name: Text
    description: Text = Field(max_length=80)
    icon: Text
    source: Url
    licence: Text
    # The version these facts were read from and tried with. Not a version to run.
    checked: Text
    port: Port
    # The ways it can sign a person in by itself.
    sign_in: tuple[Literal["openid-connect", "own"], ...]
    backup: Capture | Declined = Field(discriminator="by")
    health: PageHealth | StateHealth = Field(discriminator="by")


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
