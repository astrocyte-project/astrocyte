"""What entries and the catalog are both made of (ADR-018, ADR-019).

The kinds of text, the parts an application and a service share, and the reader
of the YAML files that hold them.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Hashable
from typing import Annotated, Any, Literal

import yaml
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)

# --- the kinds of text -------------------------------------------------------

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


class Part(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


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
