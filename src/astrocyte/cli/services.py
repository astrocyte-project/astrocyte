"""``aios services``: what starts, stops and shows the services on this machine.

It acts on the machine it runs on (ADR-020), so it has to run there, as the user the
services belong to, and not inside a container.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from getpass import getpass
from pathlib import Path

from astrocyte.core.config import get_settings
from astrocyte.platform import Platform, PlatformError, ServiceState, this_machine
from astrocyte.registry import Deployment, DeploymentError, load_deployment
from astrocyte.registry.run import (
    CannotRun,
    address,
    asked,
    give_secret,
    how_to_run,
    start,
    wait_until_well,
)

_READS_ENTRIES = ("start", "secret")


def add_commands(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    for name, what in (
        ("start", "Start a service, or change it to what its entry says now."),
        ("stop", "Stop a service until it is started again."),
        ("remove", "Stop a service and forget it. Its data stays."),
        ("status", "Say how the services on this machine are, or the parts of one."),
        ("logs", "Print what one part of a service wrote."),
        ("secret", "Give a service a secret it asks for. It is not shown again."),
    ):
        command = commands.add_parser(name, help=what, description=what)
        command.add_argument(
            "service",
            nargs="?" if name == "status" else None,
            help="The name of its entry.",
        )
        if name == "logs":
            command.add_argument("part", help="One that `status` lists.")
            command.add_argument("--lines", type=int, default=100)
        if name == "secret":
            command.add_argument("secret", help="The name `start` asked for.")
        if name in _READS_ENTRIES:
            command.add_argument(
                "--file",
                type=Path,
                help="The deployment's file; ASTROCYTE_SERVICES_FILE when omitted.",
            )


def read_deployment(file: Path | None) -> tuple[Path, Deployment] | int:
    """The deployment's file, or the exit code after saying what is wrong."""
    path = file or get_settings().services_file
    if path is None:
        print("Name a file, or set ASTROCYTE_SERVICES_FILE.", file=sys.stderr)
        return 2
    return reading(path, lambda: (path, load_deployment(path)))


def reading[T](path: Path, read: Callable[[], T]) -> T | int:
    try:
        return read()
    except OSError as exc:
        print(f"{path}: {exc.strerror}", file=sys.stderr)
        return 2
    except DeploymentError as exc:
        for problem in exc.problems:
            print(problem, file=sys.stderr)
        print(f"{path}: {len(exc.problems)} problem(s)", file=sys.stderr)
        return 1


def run(args: argparse.Namespace) -> int:
    try:
        if args.services_command in _READS_ENTRIES:
            found = read_deployment(args.file)
            if isinstance(found, int):
                return found
            path, deployment = found
            if args.services_command == "start":
                return _start(deployment, args.service, path.parent)
            return _secret(deployment, args.service, args.secret)
        platform = this_machine()
        if args.services_command == "status":
            return _status(platform, args.service)
        if args.services_command == "logs":
            print(platform.logs(args.service, args.part, args.lines), end="")
            return 0
        if platform.workload(args.service) is None:
            print(f"{args.service}: not started here", file=sys.stderr)
            return 1
        if args.services_command == "stop":
            platform.stop(args.service)
            print(f"{args.service}: stopped")
        else:
            platform.remove(args.service)
            print(f"{args.service}: removed. Its data and its secrets are still here.")
        return 0
    except (CannotRun, PlatformError) as exc:
        print(exc, file=sys.stderr)
        return 1


def _start(deployment: Deployment, id_: str, folder: Path) -> int:
    machine = get_settings().machine
    if not machine:
        print(
            "Say which of `machines` this is: set ASTROCYTE_MACHINE.", file=sys.stderr
        )
        return 2
    platform = this_machine()
    if lacks := platform.missing():
        for line in lacks:
            print(line, file=sys.stderr)
        return 1
    start(platform, deployment, id_, machine, folder)
    print(f"{id_}: started, waiting until it is well", flush=True)
    found = wait_until_well(platform, deployment, id_)
    if not found.well:
        _parts(found.state)
        if found.page:
            print(found.page, file=sys.stderr)
        print(f"{id_}: not well. See `aios services logs {id_} …`", file=sys.stderr)
        return 1
    url = address(deployment, id_)
    print(f"{id_}: well, at {url}")
    app, how = how_to_run(deployment, id_)
    if how.first_visitor_owns_it:
        print(f"If it is new, open it now: whoever sets {app.name} up first owns it.")
    return 0


def _secret(deployment: Deployment, id_: str, name: str) -> int:
    what = asked(deployment, id_, name).what
    if sys.stdin.isatty():
        value = getpass(f"{id_}: {what}: ")
        if getpass("Once more: ") != value:
            print("They are not the same. Nothing was kept.", file=sys.stderr)
            return 1
    else:
        value = sys.stdin.readline().rstrip("\r\n")
    give_secret(this_machine(), deployment, id_, name, value)
    print(f"{id_}: kept. It counts from the next `aios services start {id_}`.")
    return 0


def _status(platform: Platform, id_: str | None) -> int:
    if id_ is not None:
        state = platform.state(id_)
        if state.condition == "absent":
            print(f"{id_}: not started here", file=sys.stderr)
            return 1
        _parts(state)
        return int(state.condition == "unwell")
    states = {name: platform.state(name) for name in platform.services()}
    if not states:
        print("No service was started here.")
    for name, state in states.items():
        print(f"{name:<{max(map(len, states))}}  {state.condition}")
    return int(any(state.condition == "unwell" for state in states.values()))


def _parts(state: ServiceState) -> None:
    width = max(map(len, state.containers), default=0)
    for name, part in state.containers.items():
        detail = f"  {part.detail}" if part.detail else ""
        print(f"{name:<{width}}  {part.condition}{detail}")
