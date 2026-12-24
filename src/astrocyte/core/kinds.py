"""The kinds of text and number that a description is made of.

Service entries (ADR-018) and what is handed to a platform (ADR-020) are both
written with these, so a name that is right in one is right in the other.
"""

from __future__ import annotations

import ipaddress
import re
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"


def matching(pattern: str, meaning: str) -> tuple[AfterValidator, Any]:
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
    *matching(_LABEL, "a name in lower-case letters, digits and hyphens"),
]
Host = Annotated[str, AfterValidator(_host)]
Url = Annotated[
    str,
    *matching(
        r"https?://[^/\s@]+(?:/\S*)?",
        "an http or https address without a user name or password in it",
    ),
]
UrlPath = Annotated[str, *matching(r"/\S*", "a path that starts with /")]
Page = Annotated[
    str,
    *matching(
        r"(?:https?://[^/\s@]+(?:/\S*)?|/\S*)",
        "a path that starts with / or a whole http or https address",
    ),
]
PathInside = Annotated[str, *matching(r"(?:/[^/:\s]+)+", "a whole path, as in /a/b")]
Version = Annotated[
    str, *matching(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", "a version, as in 1.2.3")
]
Port = Annotated[int, Field(ge=1, le=65535)]


class Part(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
