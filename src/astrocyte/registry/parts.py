"""What entries and the catalog are both made of (ADR-018, ADR-019).

The parts an application and a service share, and the reader of the YAML files
that hold them.
"""

from __future__ import annotations

from collections.abc import Hashable
from typing import Annotated, Any, Literal

import yaml
from pydantic import Field

from astrocyte.core.kinds import Page, Part, Text


class Declined(Part):
    """A decision not to: allowed where it is written down with its reason."""

    by: Literal["none"]
    reason: Text


# --- backup and health -------------------------------------------------------


class Data(Part):
    """One piece of a service's data, and how a consistent copy is taken."""

    what: Text
    how: Literal["files", "postgres", "mysql", "sqlite", "mongodb", "export"]


class Capture(Part):
    """A backup made of the data listed."""

    by: Literal["capture"]
    data: Annotated[tuple[Data, ...], Field(min_length=1)]


class PageHealth(Part):
    """Healthy while a page answers."""

    by: Literal["page"]
    page: Page


class StateHealth(Part):
    """Healthy while the platform says it runs."""

    by: Literal["state"]
    # Which part of the service to ask about, when it is not named as the entry.
    part: Text | None = None


# --- reading -----------------------------------------------------------------


class DeploymentError(ValueError):
    """The file is not a valid deployment. ``problems`` has one line for each."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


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
