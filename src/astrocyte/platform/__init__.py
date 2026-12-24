"""The one place where Astrocyte touches the machine it runs on (ADR-020).

- ``base``: the interface, and what is handed to it: a workload, a job, a secret.
- ``linux``: Docker Compose, systemd timers of the user, and files.
- ``memory``: nothing but memory, for tests.

Nothing outside an implementation starts a program. Ruff holds the source to that
(``banned-api`` in ``pyproject.toml``).
"""

import sys

from astrocyte.platform.base import (
    At,
    Condition,
    Container,
    Every,
    Job,
    JobState,
    Platform,
    PlatformError,
    Published,
    Run,
    ServiceState,
    State,
    Workload,
)

__all__ = [
    "At",
    "Condition",
    "Container",
    "Every",
    "Job",
    "JobState",
    "Platform",
    "PlatformError",
    "Published",
    "Run",
    "ServiceState",
    "State",
    "Workload",
    "this_machine",
]


def this_machine() -> Platform:
    """The implementation for the machine this runs on."""
    if sys.platform != "linux":
        raise PlatformError(f"Astrocyte cannot run services on {sys.platform} yet")
    from astrocyte.platform.linux import LinuxPlatform

    return LinuxPlatform()
