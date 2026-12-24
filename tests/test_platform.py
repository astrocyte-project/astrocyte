"""The platform interface (ADR-020): the same tests for every implementation.

With ``ASTROCYTE_TEST_PLATFORM=1`` they also run on this machine, with containers
and systemd timers of their own, which are removed again. Without it only the
implementation in memory is tested.
"""

from __future__ import annotations

import os
import socket
import subprocess
import time
import urllib.request
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from astrocyte.platform import (
    At,
    Container,
    Every,
    Job,
    Platform,
    PlatformError,
    Published,
    ServiceState,
    State,
    Workload,
)
from astrocyte.platform.linux import LinuxPlatform, _ended, _state
from astrocyte.platform.memory import MemoryPlatform, Outcome, Program

IMAGE = "docker.io/library/busybox:1.37"

# What goes wrong when a value passes through a file that has a syntax of its own.
AWKWARD = "a $HOME ${NO} $$ %h %% \"two\" 'one' \\ \\n é #x"


def _sh(script: str, *words: str) -> tuple[str, ...]:
    return ("sh", "-c", script, *words)


# The first process of a container ignores a request to stop, unless it says how.
_STAY = "trap 'exit 0' TERM; sleep 3600 & wait"
RUNS = _sh(f"echo to-output; echo to-errors >&2; {_STAY}")
CRASHES = _sh("exit 3")
SHOWS_VALUE = _sh(f'printf "%s\\n" "$VALUE"; {_STAY}')
SHOWS_WORD = _sh(f'printf "%s\\n" "$0"; {_STAY}', AWKWARD)
# As a user that owns nothing, as most images run.
SHOWS_SECRET = _sh(f'su -s /bin/sh nobody -c "cat $TOKEN_FILE"; {_STAY}')
COUNTS = _sh(f"echo x >>/kept/starts; wc -l </kept/starts; {_STAY}")
SHOWS_FILE = _sh(f"/etc/given/run.sh; cat /etc/given/text; {_STAY}")
GOOD, BAD = ("true",), ("false",)
JOB_WRITES = _sh('printf "%s|%s|" "$0" "$VALUE"; cat "$TOKEN_FILE"', AWKWARD)
JOB_FAILS = _sh("echo tried; exit 3")


def _behaves(program: Program) -> Outcome:
    """The same commands, for the machine that is only memory."""
    command = program.command
    if command == RUNS:
        return Outcome("to-output\nto-errors\n")
    if command == SHOWS_VALUE:
        return Outcome(program.environment["VALUE"] + "\n")
    if command == SHOWS_WORD:
        return Outcome(AWKWARD + "\n")
    if command == SHOWS_SECRET:
        return Outcome(program.secrets["TOKEN_FILE"])
    if command == SHOWS_FILE:
        return Outcome("ran\n" + program.files["/etc/given/text"])
    if command == COUNTS:
        kept = program.data["/kept"]
        kept["starts"] = kept.get("starts", "") + "x\n"
        return Outcome(f"{kept['starts'].count('x')}\n")
    if command == JOB_WRITES:
        value, secret = program.environment["VALUE"], program.secrets["TOKEN_FILE"]
        return Outcome(f"{AWKWARD}|{value}|{secret}")
    if command == JOB_FAILS:
        return Outcome("tried\n", 3)
    return Outcome(code={CRASHES: 3, BAD: 1}.get(command))


class QuickLinux(LinuxPlatform):
    timing = {
        "interval": "1s",
        "timeout": "5s",
        "retries": 2,
        "start_period": "1s",
        "start_interval": "1s",
    }


@pytest.fixture(
    params=["memory", pytest.param("linux", marks=pytest.mark.platform)],
)
def platform(
    request: pytest.FixtureRequest, tmp_path: Path, name: str
) -> Iterator[Platform]:
    if request.param == "memory":
        yield MemoryPlatform(_behaves)
        return
    if os.environ.get("ASTROCYTE_TEST_PLATFORM") != "1":
        pytest.skip("runs on this machine only with ASTROCYTE_TEST_PLATFORM=1")
    # A `%` and a space, which a unit file has its own ideas about.
    linux = QuickLinux(tmp_path / "the 100% home")
    assert linux.missing() == []
    yield linux
    linux.unschedule(name)
    linux.remove(name)
    if made := _volumes(name):
        subprocess.run(["docker", "volume", "rm", *made], check=True)


def _volumes(name: str) -> list[str]:
    listed = subprocess.run(
        ["docker", "volume", "ls", "--quiet", "--filter", f"name=aios-{name}_"],
        check=True,
        capture_output=True,
        text=True,
    )
    return listed.stdout.split()


@pytest.fixture
def name() -> str:
    """A name of its own for each test: several run on one machine at once."""
    return f"test-{uuid.uuid4().hex[:10]}"


def _one(name: str, **container: Any) -> Workload:
    return Workload(
        name=name,
        containers={"app": Container(**{"image": IMAGE, "command": RUNS, **container})},
    )


def _until(what: Callable[[], bool], seconds: float = 40) -> None:
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "it did not come to that"
        time.sleep(0.2)


def _shows(platform: Platform, name: str, text: str) -> None:
    _until(lambda: text in platform.logs(name, "app"))


# --- services ----------------------------------------------------------------


def test_a_service_runs_stops_and_is_gone(platform: Platform, name: str) -> None:
    assert platform.state(name) == ServiceState()
    assert platform.state(name).condition == "absent"

    platform.apply(_one(name, check=GOOD))
    assert platform.wait_until_well(name).condition == "well"
    assert platform.services() == [name]
    assert platform.workload(name) == _one(name, check=GOOD)
    _shows(platform, name, "to-output")
    _shows(platform, name, "to-errors")

    platform.stop(name)
    assert platform.state(name).condition == "stopped"
    platform.apply(_one(name, check=GOOD))
    assert platform.wait_until_well(name).condition == "well"

    platform.remove(name)
    assert platform.state(name).condition == "absent"
    assert platform.services() == []
    assert platform.workload(name) is None


def test_what_is_not_there_can_be_stopped_and_removed(
    platform: Platform, name: str
) -> None:
    platform.stop(name)
    platform.remove(name)
    platform.unschedule(name)
    platform.forget_secret(name)
    with pytest.raises(PlatformError):
        platform.logs(name, "app")
    with pytest.raises(PlatformError):
        platform.run_now(name)


def test_applying_the_same_again_changes_nothing(platform: Platform, name: str) -> None:
    workload = _one(name, command=COUNTS, data={"/kept": "kept"})
    platform.apply(workload)
    _shows(platform, name, "1\n")
    platform.apply(workload)
    assert platform.logs(name, "app") == "1\n"


def test_data_outlives_its_service(platform: Platform, name: str) -> None:
    workload = _one(name, command=COUNTS, data={"/kept": "kept"})
    platform.apply(workload)
    _shows(platform, name, "1\n")
    platform.remove(name)
    platform.apply(workload)
    _shows(platform, name, "2\n")


def test_values_arrive_as_they_were_written(platform: Platform, name: str) -> None:
    platform.apply(_one(name, command=SHOWS_VALUE, environment={"VALUE": AWKWARD}))
    _shows(platform, name, AWKWARD + "\n")
    platform.apply(_one(name, command=SHOWS_WORD))
    _shows(platform, name, AWKWARD + "\n")


def test_a_container_gets_its_files_and_changed_ones(
    platform: Platform, name: str
) -> None:
    run = "#!/bin/sh\necho ran\n"
    for text in (f"first {AWKWARD}\n", "second\n"):
        files = {"/etc/given/run.sh": run, "/etc/given/text": text}
        platform.apply(_one(name, command=SHOWS_FILE, files=files))
        _until(lambda text=text: platform.logs(name, "app") == f"ran\n{text}")  # type: ignore[misc]


def test_a_container_that_ends_is_unwell(platform: Platform, name: str) -> None:
    platform.apply(_one(name, command=CRASHES))
    _until(lambda: platform.state(name).condition == "unwell")


def test_a_crash_after_a_stop_is_still_a_crash(platform: Platform, name: str) -> None:
    platform.apply(_one(name))
    platform.stop(name)
    platform.apply(_one(name, command=CRASHES))
    _until(lambda: platform.state(name).condition == "unwell")


def test_a_check_that_fails_is_unwell(platform: Platform, name: str) -> None:
    platform.apply(_one(name, check=BAD))
    assert platform.wait_until_well(name).condition == "unwell"


def test_a_container_waits_for_what_it_needs(platform: Platform, name: str) -> None:
    def workload(check: tuple[str, ...]) -> Workload:
        store = Container(image=IMAGE, command=RUNS, check=check)
        app = Container(image=IMAGE, command=RUNS, needs=("store",))
        return Workload(name=name, containers={"app": app, "store": store})

    with pytest.raises(PlatformError):
        platform.apply(workload(BAD))
    # What was asked for is kept, so that it can be seen, changed and removed.
    assert platform.state(name).condition == "unwell"
    platform.apply(workload(GOOD))
    state = platform.wait_until_well(name)
    assert {id_: s.condition for id_, s in state.containers.items()} == {
        "app": "well",
        "store": "well",
    }


def test_a_container_left_out_is_gone(platform: Platform, name: str) -> None:
    one = _one(name)
    more = {**one.containers, "extra": Container(image=IMAGE, command=RUNS)}
    platform.apply(Workload(name=name, containers=more))
    platform.apply(one)
    assert list(platform.state(name).containers) == ["app"]
    with pytest.raises(PlatformError):
        platform.logs(name, "extra")


def test_a_machine_can_refuse_its_network() -> None:
    class Virtual(MemoryPlatform):
        shares_its_network = False

    platform = Virtual()
    with pytest.raises(PlatformError, match="app needs the machine's own network"):
        platform.apply(_one("photos", network="machine"))
    assert platform.services() == []
    platform.apply(_one("photos"))


def test_the_machine_has_its_ports_already() -> None:
    ports = (Published(inside=80, outside=80),)
    with pytest.raises(ValidationError, match="the machine's ports already"):
        _one("photos", network="machine", ports=ports)


# --- secrets -----------------------------------------------------------------


def test_a_service_reads_its_secret_and_a_changed_one(
    platform: Platform, name: str
) -> None:
    workload = _one(name, command=SHOWS_SECRET, secrets={"TOKEN_FILE": name})
    platform.keep_secret(name, f"first {AWKWARD}\n")
    assert platform.secrets() == [name]
    platform.apply(workload)
    _shows(platform, name, f"first {AWKWARD}\n")
    platform.keep_secret(name, "second\n")
    platform.apply(workload)
    _shows(platform, name, "second\n")


def test_nothing_starts_without_its_secrets(platform: Platform, name: str) -> None:
    with pytest.raises(PlatformError, match="not kept here: token"):
        platform.apply(_one(name, secrets={"TOKEN_FILE": "token"}))
    assert platform.services() == []
    job = Job(
        name=name,
        command=GOOD,
        when=Every(minutes=60),
        secrets={"TOKEN_FILE": "token"},
    )
    with pytest.raises(PlatformError, match="not kept here: token"):
        platform.schedule(job)
    assert platform.jobs() == []


def test_a_secret_in_use_cannot_be_forgotten(platform: Platform, name: str) -> None:
    secrets = {"TOKEN_FILE": "token"}
    platform.keep_secret("token", "x")
    platform.apply(_one(name, secrets=secrets))
    with pytest.raises(PlatformError, match=f"still used by {name}"):
        platform.forget_secret("token")
    platform.remove(name)
    when = At(time="04:10")
    platform.schedule(Job(name=name, command=GOOD, when=when, secrets=secrets))
    with pytest.raises(PlatformError, match=f"still used by {name}"):
        platform.forget_secret("token")
    platform.unschedule(name)
    platform.forget_secret("token")
    assert platform.secrets() == []


def test_an_empty_secret_is_refused(platform: Platform) -> None:
    with pytest.raises(PlatformError, match="empty"):
        platform.keep_secret("token", "")


@pytest.mark.parametrize("bad", ["", "../token", "a/b", "Token", ".token"])
def test_a_name_that_is_not_one_is_refused(platform: Platform, bad: str) -> None:
    with pytest.raises(PlatformError, match="is not a name"):
        platform.keep_secret(bad, "x")
    with pytest.raises(PlatformError, match="is not a name"):
        platform.forget_secret(bad)
    with pytest.raises(PlatformError, match="is not a name"):
        platform.state(bad)
    with pytest.raises(PlatformError, match="is not a name"):
        platform.unschedule(bad)


# --- jobs --------------------------------------------------------------------


def _job(name: str, command: tuple[str, ...] = GOOD, **more: Any) -> Job:
    return Job(**{"name": name, "command": command, "when": At(time="04:10"), **more})


def test_a_job_runs_with_what_it_was_given(platform: Platform, name: str) -> None:
    platform.keep_secret(name, "hidden\n")
    job = _job(
        name,
        JOB_WRITES,
        environment={"VALUE": f"{AWKWARD}\nand more"},
        secrets={"TOKEN_FILE": name},
    )
    platform.schedule(job)
    assert (platform.jobs(), platform.job(name)) == ([name], job)
    assert platform.job_state(name).scheduled
    assert platform.job_state(name).last is None

    run = platform.run_now(name)
    assert (run.ok, run.detail) == (True, "")
    wrote = f"{AWKWARD}|{AWKWARD}\nand more|hidden\n"
    assert platform.job_output(name) == wrote
    # The latest run's, not all of them.
    platform.run_now(name)
    assert platform.job_output(name) == wrote
    assert platform.job_output(name, lines=1) == "and more|hidden\n"


def test_a_failure_does_not_hide_the_last_success(
    platform: Platform, name: str
) -> None:
    platform.schedule(_job(name))
    good = platform.run_now(name)
    platform.schedule(_job(name, JOB_FAILS))
    bad = platform.run_now(name)
    assert (bad.ok, bad.detail) == (False, "ended with exit code 3")
    assert platform.job_output(name) == "tried\n"
    state = platform.job_state(name)
    assert (state.scheduled, state.last, state.last_success) == (True, bad, good.ended)


def test_an_unscheduled_job_leaves_nothing(platform: Platform, name: str) -> None:
    for when in (At(time="04:10", weekday="thu"), Every(minutes=15)):
        platform.schedule(_job(name, when=when))
        platform.run_now(name)
        platform.unschedule(name)
        assert platform.jobs() == []
        assert platform.job(name) is None
        state = platform.job_state(name)
        assert (state.scheduled, state.last, state.last_success) == (False, None, None)
        assert platform.job_output(name) == ""


# --- Linux only --------------------------------------------------------------


@pytest.fixture
def linux(platform: Platform) -> LinuxPlatform:
    if not isinstance(platform, LinuxPlatform):
        pytest.skip("about one implementation")
    return platform


def _shown(name: str, what: str) -> str:
    shown = subprocess.run(
        ["systemctl", "--user", "show", f"--property={what}", "--value", name],
        check=True,
        capture_output=True,
        text=True,
    )
    return shown.stdout.strip()


def test_a_port_answers_on_the_machine_only(linux: LinuxPlatform, name: str) -> None:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    serve = _sh("echo hello >/tmp/index.html; exec httpd -f -p 80 -h /tmp")
    ports = (Published(inside=80, outside=port),)
    linux.apply(_one(name, command=serve, ports=ports))

    def answers() -> bool:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as page:
                return bool(page.read() == b"hello\n")
        except OSError:
            return False

    _until(answers)
    listening = subprocess.run(
        ["ss", "-Hltn", f"sport = :{port}"], check=True, capture_output=True, text=True
    )
    assert [line.split()[3] for line in listening.stdout.splitlines()] == [
        f"127.0.0.1:{port}"
    ]


def test_a_container_on_the_network_of_the_machine(
    linux: LinuxPlatform, name: str
) -> None:
    with socket.socket() as listens:
        listens.bind(("127.0.0.1", 0))
        listens.listen()
        port = listens.getsockname()[1]
        asks = _sh(f"nc -w 2 127.0.0.1 {port} </dev/null && echo there; {_STAY}")
        linux.apply(_one(name, command=asks, network="machine"))
        listens.settimeout(20)
        listens.accept()[0].close()
    _shows(linux, name, "there")


def test_a_slow_end_is_waited_for(linux: LinuxPlatform, name: str) -> None:
    """Longer than the ten seconds Docker gives a container by itself."""
    slow = _sh("trap 'sleep 12; echo closed; exit 0' TERM; sleep 3600 & wait")
    linux.apply(_one(name, command=slow, seconds_to_stop=30))
    linux.stop(name)
    assert "closed" in linux.logs(name, "app")


def test_no_file_is_left_behind(linux: LinuxPlatform, name: str) -> None:
    kept = linux._home / "services" / name
    for text in ("one", "two"):
        linux.apply(_one(name, files={"/etc/given": text}))
        assert [f.read_text() for f in (kept / "files").iterdir()] == [text]
    linux.apply(_one(name))
    assert list((kept / "files").iterdir()) == []
    linux.remove(name)
    assert not kept.exists()


def test_nothing_is_left_of_a_container_left_out(
    linux: LinuxPlatform, name: str
) -> None:
    def there() -> int:
        project = f"label=com.docker.compose.project=aios-{name}"
        listed = subprocess.run(
            ["docker", "ps", "--all", "--quiet", "--filter", project],
            check=True,
            capture_output=True,
            text=True,
        )
        return len(listed.stdout.split())

    one = _one(name)
    more = {**one.containers, "extra": Container(image=IMAGE, command=RUNS)}
    linux.apply(Workload(name=name, containers=more))
    assert there() == 2
    linux.apply(one)
    assert there() == 1
    linux.remove(name)
    assert there() == 0


def test_a_timer_knows_its_next_run(linux: LinuxPlatform, name: str) -> None:
    linux.schedule(_job(name, when=At(time="04:10", weekday="thu")))
    following = _shown(f"aios-{name}.timer", "NextElapseUSecRealtime")
    assert following.startswith("Thu ") and " 04:10:00 " in following
    # Scheduling the same again leaves the timer alone.
    since = _shown(f"aios-{name}.timer", "ActiveEnterTimestampMonotonic")
    linux.schedule(_job(name, when=At(time="04:10", weekday="thu")))
    assert _shown(f"aios-{name}.timer", "ActiveEnterTimestampMonotonic") == since
    linux.schedule(_job(name, when=Every(minutes=15)))
    assert _shown(f"aios-{name}.timer", "NextElapseUSecRealtime") == ""
    assert _shown(f"aios-{name}.timer", "NextElapseUSecMonotonic") != "infinity"


def test_systemd_forgets_a_job_that_failed(linux: LinuxPlatform, name: str) -> None:
    linux.schedule(_job(name, JOB_FAILS))
    linux.run_now(name)
    assert _shown(f"aios-{name}.service", "ActiveState") == "failed"
    linux.unschedule(name)
    assert _shown(f"aios-{name}.service", "ActiveState") == "inactive"


def test_a_job_without_its_program_is_refused(linux: LinuxPlatform, name: str) -> None:
    with pytest.raises(PlatformError, match="no program 'not-there-at-all'"):
        linux.schedule(_job(name, ("not-there-at-all",)))
    assert linux.jobs() == []


# --- the files on Linux, without a machine -----------------------------------


def test_only_the_owner_gets_to_what_is_kept(tmp_path: Path) -> None:
    home = tmp_path / "home"
    linux = LinuxPlatform(home)
    linux.keep_secret("token", "hidden")
    assert (home / "secrets").stat().st_mode & 0o777 == 0o700
    # A container reads it as whichever user it runs as.
    assert (home / "secrets/token").stat().st_mode & 0o777 == 0o444


def test_the_compose_file_has_no_secret_in_it(tmp_path: Path) -> None:
    linux = LinuxPlatform(tmp_path)
    linux.keep_secret("token", "hidden")
    workload = _one(
        "photos",
        secrets={"TOKEN_FILE": "token"},
        environment={"VALUE": "$HOME"},
        data={"/kept": "kept"},
        check=GOOD,
    )
    text = linux._compose_file(workload)
    assert "hidden" not in text
    document = yaml.safe_load(text)
    app = document["services"]["app"]
    assert document["name"] == "aios-photos"
    assert document["volumes"] == {"kept": {}}
    assert app["environment"] == {
        "VALUE": "$$HOME",
        "TOKEN_FILE": "/run/secrets/token",
    }
    assert [v["target"] for v in app["volumes"]] == ["/kept", "/run/secrets/token"]


def test_shared_memory_is_asked_for_only_when_it_is_said(tmp_path: Path) -> None:
    linux = LinuxPlatform(tmp_path)
    for said, written in ((None, None), (128, "128m")):
        text = linux._compose_file(_one("photos", shared_memory_mb=said))
        assert yaml.safe_load(text)["services"]["app"].get("shm_size") == written


def test_a_path_is_given_once() -> None:
    with pytest.raises(ValidationError, match="/a is given twice"):
        _one("photos", data={"/a": "kept"}, files={"/a": "text"})


def test_the_unit_of_a_job(tmp_path: Path) -> None:
    job = _job("copy", ("copy", "100%", "$HOME", 'a "b"'), stop_after_minutes=5)
    unit = LinuxPlatform(tmp_path)._unit(job, "/usr/bin/copy")
    assert 'ExecStart="/usr/bin/copy" "100%%" "$$HOME" "a \\"b\\""\n' in unit
    assert "TimeoutStartSec=5min\n" in unit


@pytest.mark.parametrize(
    ("row", "on_purpose", "condition"),
    [
        ({"State": "running", "Health": ""}, False, "well"),
        ({"State": "running", "Health": "healthy"}, False, "well"),
        ({"State": "running", "Health": "starting"}, False, "starting"),
        ({"State": "running", "Health": "unhealthy"}, False, "unwell"),
        ({"State": "restarting"}, False, "unwell"),
        ({"State": "created"}, False, "unwell"),
        ({"State": "exited"}, False, "unwell"),
        ({"State": "exited"}, True, "stopped"),
    ],
)
def test_what_docker_says_of_a_container(
    row: dict[str, str], on_purpose: bool, condition: str
) -> None:
    assert _state(row, on_purpose).condition == condition


@pytest.mark.parametrize(
    ("record", "ok", "detail"),
    [
        ("1766570000 0f success 0", True, ""),
        ("1766570000 0f exit-code 3", False, "ended with exit code 3"),
        ("1766570000 0f signal KILL", False, "ended by the signal KILL"),
        ("1766570000 0f timeout TERM", False, "stopped after 60 minutes"),
        ("1766570000 0f resources", False, "resources"),
    ],
)
def test_what_systemd_says_of_a_run(record: str, ok: bool, detail: str) -> None:
    run = _ended(record, _job("copy"))
    assert (run.ok, run.detail) == (ok, detail)


# --- what cannot be described ------------------------------------------------


def _container(**more: Any) -> dict[str, Any]:
    return {"image": IMAGE, **more}


@pytest.mark.parametrize(
    ("containers", "why"),
    [
        ({}, "at least 1 item"),
        ({"app": _container(needs=("store",))}, "app needs 'store'"),
        (
            {"a": _container(needs=("b",)), "b": _container(needs=("a",))},
            "they need each other",
        ),
        (
            {"app": _container(environment={"A": "x"}, secrets={"A": "token"})},
            "A is given twice",
        ),
        (
            {
                "a": _container(ports=(Published(inside=80, outside=8080),)),
                "b": _container(ports=(Published(inside=81, outside=8080),)),
            },
            "port 8080 is already taken",
        ),
        ({"app": _container(data={"kept": "kept"})}, "a whole path"),
        ({"app": _container(environment={"A-B": "x"})}, "environment variable"),
    ],
)
def test_a_workload_that_does_not_fit_together(
    containers: dict[str, Any], why: str
) -> None:
    with pytest.raises(ValidationError, match=why):
        Workload(name="photos", containers=containers)


def test_a_job_that_does_not_fit_together() -> None:
    with pytest.raises(ValidationError, match="A is given twice"):
        _job("photos", environment={"A": "x"}, secrets={"A": "token"})
    for clock in ("4:10", "24:00", "04:60"):
        with pytest.raises(ValidationError, match="a time like 04:10"):
            At(time=clock)


def test_a_service_is_as_well_as_its_worst_container() -> None:
    def condition(*of: str) -> str:
        states = {str(i): State(c) for i, c in enumerate(of)}  # type: ignore[arg-type]
        return ServiceState(states).condition

    assert condition() == condition("absent", "absent") == "absent"
    assert condition("stopped", "stopped") == "stopped"
    assert condition("well", "stopped") == condition("well", "absent") == "unwell"
    assert condition("well", "starting") == "starting"
    assert condition("unwell", "starting") == "unwell"
    assert condition("well", "well") == "well"


def test_waiting_ends_when_the_time_is_over() -> None:
    class Slow(MemoryPlatform):
        def state(self, service: str) -> ServiceState:
            return ServiceState({"app": State("starting")})

    assert Slow().wait_until_well("photos", seconds=0.01).condition == "starting"
