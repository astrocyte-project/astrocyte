"""Running a service from its entry (ADR-021).

The machine is only memory here, except for the last test: with
``ASTROCYTE_TEST_PLATFORM=1`` it runs a real application with its database.
"""

from __future__ import annotations

import io
import os
import socket
import subprocess
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from pydantic import ValidationError

from astrocyte.cli import main as cli
from astrocyte.cli import services as commands
from astrocyte.core.config import get_settings
from astrocyte.platform import Platform, Workload
from astrocyte.platform.linux import LinuxPlatform
from astrocyte.platform.memory import MemoryPlatform, Outcome, Program
from astrocyte.registry import Deployment, catalog, parse_deployment
from astrocyte.registry.apps import AskedSecret, HowToRun
from astrocyte.registry.run import (
    CannotRun,
    give_secret,
    start,
    wait_until_well,
    workload,
)

HERE = Path(".")


def _document(app: str, **entry: Any) -> dict[str, Any]:
    address = {"by": "front-door", "name": "thing", "reach": "everywhere"}
    service = {
        "app": app,
        "version": "1.2.3",
        "machine": "node",
        "address": address | entry.pop("address", {}),
        "sign_in": {"by": "own"},
        **entry,
    }
    return {
        "version": 1,
        "domain": "home.example.org",
        "networks": {"everywhere": ["192.0.2.0/24"]},
        "machines": {
            "node": {"address": "127.0.0.1"},
            "server": {"address": "server.example.org"},
        },
        "services": {
            "thing": {k: v for k, v in service.items() if v is not None},
        },
    }


def _deployment(app: str = "miniflux", **entry: Any) -> Deployment:
    return parse_deployment(yaml.safe_dump(_document(app, **entry)))


def _start(platform: Platform, deployment: Deployment) -> None:
    """Start it as somebody would who gives every secret it asks for."""
    how = catalog()[deployment.services["thing"].app or ""].run
    for name, secret in how.secrets.items():
        if isinstance(secret, AskedSecret):
            give_secret(platform, deployment, "thing", name, "given by a person")
    start(platform, deployment, "thing", "node", HERE)


# --- what is run -------------------------------------------------------------


@pytest.mark.parametrize("app", catalog())
def test_every_application_can_be_started(app: str) -> None:
    platform = MemoryPlatform()
    _start(platform, _deployment(app))
    assert platform.state("thing").condition == "well"
    applied = platform.workload("thing")
    assert applied == workload(_deployment(app), "thing", HERE)
    # Nothing is left to be filled in, and the version is the entry's.
    assert applied is not None
    text = str([(c.image, c.environment) for c in applied.containers.values()])
    assert "{" not in text.replace("{'", "").replace("{}", "")
    assert any("1.2.3" in c.image for c in applied.containers.values())


@pytest.mark.parametrize("app", catalog())
def test_only_the_application_answers_and_only_where_its_entry_says(app: str) -> None:
    how, inside = catalog()[app].run, catalog()[app].port
    on_the_machine = how.containers[how.opens].network == "machine"
    outside = inside if on_the_machine else 18080
    address = {"port": outside, "host": "192.0.2.7"}
    deployment = _deployment(app, address=address)
    for id_, container in workload(deployment, "thing", HERE).containers.items():
        ports = [(p.address, p.outside, p.inside) for p in container.ports]
        expected = [] if on_the_machine else [("192.0.2.7", outside, inside)]
        assert ports == (expected if id_ == how.opens else [])


@pytest.mark.parametrize("app", catalog())
def test_no_image_is_left_to_chance(app: str) -> None:
    how = catalog()[app].run
    for container in how.containers.values():
        registry, _, tag = container.image.partition(":")
        assert "." in registry.split("/")[0], "the registry is named"
        assert tag and tag != "latest"


def test_an_application_learns_its_name() -> None:
    containers = workload(_deployment("nextcloud"), "thing", HERE).containers
    environment = containers["app"].environment
    assert environment["OVERWRITECLIURL"] == "https://thing.home.example.org"
    names = environment["NEXTCLOUD_TRUSTED_DOMAINS"]
    assert names == "thing.home.example.org 127.0.0.1"


@pytest.mark.parametrize(
    ("entry", "problem"),
    [
        ({"version": None}, r"thing.version: missing: .* 2\.3\.7 was tried"),
        ({"run_by": "own-tool"}, "its entry says `run_by: own-tool`"),
        ({"address": {"host": "node.example.org"}}, "'node.example.org' is a name"),
        ({"machine": "server"}, "'server.example.org' is a name"),
        ({"address": {"scheme": "https"}}, "answers over http"),
        (
            {"address": {"by": "own", "url": "https://x.example.org", "name": None}},
            "it needs one the front door serves",
        ),
    ],
)
def test_an_entry_that_does_not_say_enough(entry: dict[str, Any], problem: str) -> None:
    if entry.get("address", {}).get("by") == "own":
        document = _document("miniflux")
        document["services"]["thing"]["address"] = {
            "by": "own",
            "url": "https://x.example.org",
            "reach": "everywhere",
        }
        deployment = parse_deployment(yaml.safe_dump(document))
    else:
        deployment = _deployment(**entry)
    platform = MemoryPlatform()
    with pytest.raises(CannotRun, match=problem):
        start(platform, deployment, "thing", "node", HERE)
    assert (platform.services(), platform.secrets()) == ([], [])


def test_a_service_nobody_knows_how_to_run() -> None:
    document = _document("miniflux", version=None)
    document["services"]["thing"] |= {
        "name": "Thing",
        "run_by": "astrocyte",
        "address": document["services"]["thing"]["address"] | {"port": 80},
        "backup": {"by": "none", "reason": "A trial."},
        "health": {"by": "state"},
    }
    del document["services"]["thing"]["app"]
    deployment = parse_deployment(yaml.safe_dump(document))
    with pytest.raises(CannotRun, match="from the catalog only"):
        workload(deployment, "thing", HERE)
    with pytest.raises(CannotRun, match="other: not one of `services`"):
        workload(deployment, "other", HERE)


def test_a_service_of_another_machine_is_not_started_here() -> None:
    platform = MemoryPlatform()
    address = {"host": "192.0.2.7"}
    with pytest.raises(CannotRun, match="it runs on server, and this is node"):
        start(
            platform,
            _deployment(machine="server", address=address),
            "thing",
            "node",
            HERE,
        )
    assert platform.secrets() == []


def test_what_is_on_the_network_of_the_machine_keeps_its_port() -> None:
    """And answers wherever the machine does, so the machine may have a name."""
    named = {"host": "node.example.org"}
    deployment = _deployment("home-assistant", address=named)
    [container] = workload(deployment, "thing", HERE).containers.values()
    assert (container.network, container.ports) == ("machine", ())
    with pytest.raises(CannotRun, match=r"address.port: .* answers at 8123"):
        workload(_deployment("home-assistant", address={"port": 80}), "thing", HERE)


# --- the deployment's own files ----------------------------------------------


def test_an_entry_gives_its_own_files(tmp_path: Path) -> None:
    (tmp_path / "home/packages/deep").mkdir(parents=True)
    (tmp_path / "home/one.yaml").write_text("one: é\n")
    (tmp_path / "home/packages/a.yaml").write_text("a: 1\n")
    (tmp_path / "home/packages/deep/b.yaml").write_text("b: 2\n")
    files = {"/config/automations.yaml": "home/one.yaml", "/config/p": "home/packages"}
    deployment = _deployment("nextcloud", files=files)
    containers = workload(deployment, "thing", tmp_path).containers
    theirs = catalog()["nextcloud"].run.containers["app"].files
    assert theirs and containers["app"].files == theirs | {
        "/config/automations.yaml": "one: é\n",
        "/config/p/a.yaml": "a: 1\n",
        "/config/p/deep/b.yaml": "b: 2\n",
    }
    assert containers["jobs"].files == containers["database"].files == {}


@pytest.mark.parametrize(
    ("name", "problem"),
    [
        ("missing.yaml", "missing.yaml: No such file"),
        ("picture", "picture is not a text"),
        ("folder", "'/config/x/a name' is not a whole path"),
    ],
)
def test_a_file_that_cannot_be_given(tmp_path: Path, name: str, problem: str) -> None:
    (tmp_path / "picture").write_bytes(b"\xff\xd8\xff")
    (tmp_path / "folder").mkdir()
    (tmp_path / "folder/a name").write_text("x")
    deployment = _deployment("silverbullet", files={"/config/x": name})
    platform = MemoryPlatform()
    with pytest.raises(CannotRun, match=f"thing.files: .*{problem}"):
        start(platform, deployment, "thing", "node", tmp_path)
    assert platform.services() == []


# --- secrets -----------------------------------------------------------------


def test_a_secret_for_a_person_is_asked_for_first() -> None:
    platform = MemoryPlatform()
    with pytest.raises(CannotRun, match="`aios services secret thing admin`"):
        start(platform, _deployment(), "thing", "node", HERE)
    # Before anything else is made.
    assert platform.secrets() == []


class _Remembers(MemoryPlatform):
    """Memory keeps no secret to itself, for a test to see what was made."""

    def __init__(self, behaves: Callable[[Program], Outcome] | None = None) -> None:
        super().__init__(behaves or (lambda _: Outcome()))
        self.kept: list[tuple[str, str]] = []

    def _keep_secret(self, name: str, value: str) -> None:
        self.kept.append((name, value))
        super()._keep_secret(name, value)


def test_a_made_secret_is_the_same_everywhere_and_stays() -> None:
    platform = _Remembers()
    _start(platform, _deployment())
    kept = dict(platform.kept)
    password = kept["thing-database"]
    assert len(password) == 64 and password.isalnum()
    assert kept["thing-address"] == (
        f"postgres://miniflux:{password}@database/miniflux?sslmode=disable"
    )
    # The one that says the others are there comes last.
    assert platform.kept[-1][0] == "thing-database"
    before = len(platform.kept)
    start(platform, _deployment(version="1.2.4"), "thing", "node", HERE)
    platform.remove("thing")
    start(platform, _deployment(), "thing", "node", HERE)
    assert len(platform.kept) == before, "a new password would not open the old data"


def test_two_services_do_not_share_a_secret() -> None:
    first, second = _Remembers(), _Remembers()
    _start(first, _deployment())
    _start(second, _deployment())
    assert dict(first.kept)["thing-database"] != dict(second.kept)["thing-database"]


def test_only_a_secret_that_is_asked_for_can_be_given() -> None:
    platform = MemoryPlatform()
    with pytest.raises(CannotRun, match="no 'database', only: admin"):
        give_secret(platform, _deployment(), "thing", "database", "x")
    with pytest.raises(CannotRun, match="SilverBullet asks a person for no secret"):
        give_secret(platform, _deployment("silverbullet"), "thing", "admin", "x")
    assert platform.secrets() == []


# --- what the catalog may say ------------------------------------------------

HOW: dict[str, Any] = {
    "opens": "app",
    "containers": {
        "app": {"image": "x.example/app:{version}", "secrets": {"KEY_FILE": "key"}}
    },
    "secrets": {"key": {"by": "astrocyte", "also": {"longer": "key={secret}"}}},
}


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"opens": "other"}, "'other' is not one of the containers"),
        ({"secrets": {}}, "has to be there once"),
        (
            {
                "secrets": {
                    "key": {"by": "astrocyte", "also": {"admin": "{secret}"}},
                    "admin": {"by": "person", "what": "a password"},
                }
            },
            "has to be there once",
        ),
        ({"secrets": {"a-key": {"by": "astrocyte"}}}, "one word"),
        (
            {"containers": {"app": {"image": "x", "environment": {"A": "{colour}"}}}},
            "nothing is known as 'colour'",
        ),
        (
            {"containers": {"app": {"image": "x", "ports": [{"inside": 1}]}}},
            "outside",
        ),
        (
            {
                "containers": {
                    "app": {"image": "x", "ports": [{"inside": 1, "outside": 1}]}
                }
            },
            "the entry says where it answers",
        ),
        ({"containers": {"app": {"image": "x", "needs": ["store"]}}}, "not here"),
    ],
)
def test_what_does_not_fit_together_is_refused(
    change: dict[str, Any], problem: str
) -> None:
    HowToRun.model_validate(HOW)
    with pytest.raises(ValidationError, match=problem):
        HowToRun.model_validate(HOW | change)


# --- waiting -----------------------------------------------------------------


@pytest.fixture
def pages(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Response | Exception]:
    """What the health page answers, one after another; the last one stays."""
    answers: list[httpx.Response | Exception] = [httpx.Response(200)]

    def get(url: str, **_: Any) -> httpx.Response:
        assert url == "http://127.0.0.1:8080/healthcheck"
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(httpx, "get", get)
    return answers


@pytest.fixture(autouse=True)
def clock(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> list[float]:
    """Time passes only while something waits, and then at once."""
    now = [0.0]
    if not request.node.get_closest_marker("platform"):
        monkeypatch.setattr("time.monotonic", lambda: now[0])
        monkeypatch.setattr(
            "time.sleep", lambda seconds: now.__setitem__(0, now[0] + seconds)
        )
    return now


def test_a_service_is_well_once_its_page_answers(
    pages: list[httpx.Response | Exception],
) -> None:
    pages[:] = [httpx.ConnectError("refused"), httpx.Response(503), httpx.Response(200)]
    platform = MemoryPlatform()
    _start(platform, _deployment())
    assert wait_until_well(platform, _deployment(), "thing").well
    assert len(pages) == 1


def test_a_page_that_never_answers_is_said(
    pages: list[httpx.Response | Exception],
) -> None:
    platform = MemoryPlatform()
    _start(platform, _deployment())
    for answer, said in (
        (httpx.Response(503), "answers 503"),
        (httpx.Response(302), "answers 302"),
        (httpx.ConnectError("refused"), "refused"),
    ):
        pages[:] = [answer]
        found = wait_until_well(platform, _deployment(), "thing", seconds=0)
        assert not found.well
        assert found.page == f"http://127.0.0.1:8080/healthcheck: {said}"


def test_a_service_without_a_page_is_judged_by_its_state(
    pages: list[httpx.Response | Exception],
) -> None:
    pages[:] = [AssertionError("not asked for")]
    deployment = _deployment(health={"by": "state"})
    platform = MemoryPlatform()
    _start(platform, deployment)
    assert wait_until_well(platform, deployment, "thing").well


def test_waiting_for_a_crash_ends(
    pages: list[httpx.Response | Exception], clock: list[float]
) -> None:
    """After a while, and not at the first one: the page alone would say it is well."""

    def crashes(program: Program) -> Outcome:
        return Outcome(code=1 if "BASE_URL" in program.environment else None)

    platform = MemoryPlatform(crashes)
    _start(platform, _deployment())
    found = wait_until_well(platform, _deployment(), "thing", patience=60)
    assert (found.well, found.state.condition) == (False, "unwell")
    assert clock == [60]


# --- the commands ------------------------------------------------------------


@pytest.fixture
def machine(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    pages: list[httpx.Response | Exception],
) -> Iterator[MemoryPlatform]:
    platform = MemoryPlatform(lambda program: Outcome("wrote this\n"))
    monkeypatch.setattr(commands, "this_machine", lambda: platform)
    file = tmp_path / "services.yaml"
    file.write_text(yaml.safe_dump(_document("miniflux")))
    monkeypatch.setenv("ASTROCYTE_SERVICES_FILE", str(file))
    monkeypatch.setenv("ASTROCYTE_MACHINE", "node")
    get_settings.cache_clear()
    yield platform
    get_settings.cache_clear()


def _aios(*words: str) -> int:
    return cli.main(["services", *words])


def test_the_life_of_a_service(
    machine: MemoryPlatform,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert _aios("status") == 0
    assert "No service was started here." in capsys.readouterr().out
    assert _aios("start", "thing") == 1
    assert "aios services secret thing admin" in capsys.readouterr().err

    monkeypatch.setattr("sys.stdin", io.StringIO("a password\n"))
    assert _aios("secret", "thing", "admin") == 0
    assert "a password" not in capsys.readouterr().out
    assert machine._secrets["thing-admin"] == "a password"

    assert _aios("start", "thing") == 0
    assert "thing: well, at https://thing.home.example.org" in capsys.readouterr().out
    assert _aios("status") == 0
    assert capsys.readouterr().out == "thing  well\n"
    assert _aios("status", "thing") == 0
    assert "database  well" in capsys.readouterr().out
    assert _aios("logs", "thing", "app") == 0
    assert capsys.readouterr().out == "wrote this\n"

    assert _aios("stop", "thing") == 0
    assert machine.state("thing").condition == "stopped"
    assert _aios("remove", "thing") == 0
    assert "data and its secrets are still here" in capsys.readouterr().out
    assert machine.services() == []
    for command in ("stop", "remove", "status"):
        assert _aios(command, "thing") == 1
        assert "thing: not started here" in capsys.readouterr().err


def test_a_service_that_is_not_well_fails_the_command(
    machine: MemoryPlatform,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    pages: list[httpx.Response | Exception],
) -> None:
    pages[:] = [httpx.Response(500)]
    waiting = commands.wait_until_well
    monkeypatch.setattr(
        commands, "wait_until_well", lambda *of: waiting(*of, seconds=0)
    )
    machine.keep_secret("thing-admin", "x")
    assert _aios("start", "thing") == 1
    said = capsys.readouterr()
    assert "app       well" in said.out
    assert "answers 500" in said.err and "thing: not well" in said.err


def test_the_status_of_what_is_unwell_is_a_failure(
    machine: MemoryPlatform, capsys: pytest.CaptureFixture[str]
) -> None:
    machine._behaves = lambda program: Outcome(code=3 if program.secrets else None)
    _start(machine, _deployment("vaultwarden"))
    for words in (("status",), ("status", "thing")):
        assert _aios(*words) == 1
        assert "unwell" in capsys.readouterr().out


def test_files_are_looked_for_beside_the_entries(
    machine: MemoryPlatform, tmp_path: Path
) -> None:
    file = tmp_path / "other.yaml"
    entry = _document("silverbullet", health={"by": "state"}, files={"/a": "a.txt"})
    file.write_text(yaml.safe_dump(entry))
    (tmp_path / "a.txt").write_text("given")
    assert _aios("start", "thing", "--file", str(file)) == 0
    applied = machine.workload("thing")
    assert applied and applied.containers["app"].files == {"/a": "given"}


def test_the_first_visitor_is_warned_about(
    machine: MemoryPlatform, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "other.yaml"
    health = {"by": "state"}
    file.write_text(yaml.safe_dump(_document("silverbullet", health=health)))
    assert _aios("start", "thing", "--file", str(file)) == 0
    assert "whoever sets SilverBullet up first owns it" in capsys.readouterr().out


def test_a_machine_has_to_know_its_name(
    machine: MemoryPlatform,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("ASTROCYTE_MACHINE")
    get_settings.cache_clear()
    assert _aios("start", "thing") == 2
    assert "ASTROCYTE_MACHINE" in capsys.readouterr().err


def test_nothing_starts_where_something_is_missing(
    machine: MemoryPlatform,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    machine.keep_secret("thing-admin", "x")
    monkeypatch.setattr(machine, "missing", lambda: ["a wheel"])
    assert _aios("start", "thing") == 1
    assert "a wheel" in capsys.readouterr().err
    assert machine.services() == []


def test_a_typed_secret_is_typed_twice(
    machine: MemoryPlatform, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Terminal(io.StringIO):
        def isatty(self) -> bool:
            return True

    monkeypatch.setattr("sys.stdin", Terminal())
    typed = iter(["one", "two", "same", "same"])
    monkeypatch.setattr(commands, "getpass", lambda _: next(typed))
    assert _aios("secret", "thing", "admin") == 1
    assert machine.secrets() == []
    assert _aios("secret", "thing", "admin") == 0
    assert machine.secrets() == ["thing-admin"]


# --- on this machine ---------------------------------------------------------


@pytest.mark.platform
def test_a_real_application(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Miniflux: a database it waits for, a made secret, a given one, its page."""
    if os.environ.get("ASTROCYTE_TEST_PLATFORM") != "1":
        pytest.skip("runs on this machine only with ASTROCYTE_TEST_PLATFORM=1")

    class Quick(LinuxPlatform):
        timing = {**LinuxPlatform.timing, "interval": "1s", "retries": 60}

    linux = Quick(tmp_path / "home")
    monkeypatch.setattr(commands, "this_machine", lambda: linux)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    name = f"test-{uuid.uuid4().hex[:10]}"
    document = _document(
        "miniflux", version=catalog()["miniflux"].checked, address={"port": port}
    )
    document["services"] = {name: document["services"]["thing"]}
    file = tmp_path / "services.yaml"
    file.write_text(yaml.safe_dump(document))
    monkeypatch.setenv("ASTROCYTE_SERVICES_FILE", str(file))
    monkeypatch.setenv("ASTROCYTE_MACHINE", "node")
    get_settings.cache_clear()
    me = f"http://127.0.0.1:{port}/v1/me"
    try:
        monkeypatch.setattr("sys.stdin", io.StringIO("a password\n"))
        assert _aios("secret", name, "admin") == 0
        assert _aios("start", name) == 0, capsys.readouterr()
        assert httpx.get(me, auth=("admin", "a password")).status_code == 200
        assert httpx.get(me, auth=("admin", "another")).status_code == 401
        # The same data and the same made password, after it was gone.
        assert _aios("remove", name) == 0
        assert _aios("start", name) == 0, capsys.readouterr()
        assert httpx.get(me, auth=("admin", "a password")).status_code == 200
        applied = linux.workload(name)
        assert isinstance(applied, Workload)
        for secret in (tmp_path / "home/secrets").iterdir():
            assert secret.read_text() not in applied.model_dump_json()
    finally:
        get_settings.cache_clear()
        linux.remove(name)
        subprocess.run(
            ["docker", "volume", "rm", "--force", f"aios-{name}_database"], check=True
        )
