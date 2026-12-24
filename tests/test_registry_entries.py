"""Service entries: what is accepted, and what is refused in which words (ADR-018)."""

import copy
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from astrocyte.cli import main as cli
from astrocyte.core.config import get_settings
from astrocyte.registry import DeploymentError, load_deployment, parse_deployment
from astrocyte.registry.entries import Deployment

EXAMPLE = Path("deploy/coach/config/services.example.yaml")
GUIDE = Path("docs/service-entries.md")

MINIMAL: dict[str, Any] = {
    "version": 1,
    "domain": "home.example.org",
    "networks": {"everywhere": ["192.0.2.0/24"]},
    "machines": {"node": {"address": "127.0.0.1"}},
    "groups": ["Home"],
    "services": {
        "photos": {
            "name": "Photos",
            "machine": "node",
            "run_by": "astrocyte",
            "address": {
                "by": "front-door",
                "name": "photos",
                "port": 2283,
                "reach": "everywhere",
            },
            "sign_in": {"by": "openid-connect"},
            "backup": {
                "by": "capture",
                "data": [{"what": "library", "how": "files"}],
            },
            "health": {"by": "page", "page": "/"},
            "tile": {"group": "Home", "description": "Photos"},
        }
    },
}


def _problems(change: Callable[[dict[str, Any], dict[str, Any]], object]) -> list[str]:
    """What is wrong after ``change(document, the photos entry)``."""
    document = copy.deepcopy(MINIMAL)
    change(document, document["services"]["photos"])
    try:
        parse_deployment(yaml.safe_dump(document, sort_keys=False))
    except DeploymentError as exc:
        return exc.problems
    return []


def _second(document: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """Add a second service that clashes with the first in nothing."""
    other = copy.deepcopy(document["services"]["photos"])
    other["name"] = "Music"
    other["address"] |= {"name": "music", "port": 4533}
    other |= changes
    document["services"]["music"] = other
    return other


def test_the_minimal_deployment_is_valid() -> None:
    assert _problems(lambda d, s: None) == []
    assert _problems(lambda d, s: _second(d)) == []


def test_the_example_deployment_is_valid() -> None:
    deployment = load_deployment(EXAMPLE)
    services = deployment.services.values()
    # It is the documentation of the format: every choice appears in it.
    assert {s.run_by for s in services} == {"astrocyte", "own-tool", "nobody"}
    assert {s.address.by for s in services if s.address} == {"front-door", "own"}
    assert {s.sign_in.by for s in services} == {
        "openid-connect",
        "front-door",
        "own",
        "none",
    }
    assert {s.health.by for s in services} == {"page", "state", "job"}
    assert {t.direction for s in services for t in s.tunnels} == {"in", "out"}


def test_every_yaml_example_in_the_guide_is_valid() -> None:
    # The indented one is the portal's widgets (test_registry_render.py).
    blocks = re.findall(r"^```yaml\n(.*?)^```", GUIDE.read_text(), re.DOTALL | re.M)
    assert blocks
    for block in blocks:
        parse_deployment(block)


@pytest.mark.parametrize("part", ["machine", "run_by", "sign_in", "backup", "health"])
def test_a_decision_left_out_is_refused_and_says_what_to_write(part: str) -> None:
    problems = _problems(lambda d, s: s.pop(part))
    assert len(problems) == 1
    assert problems[0].startswith(f"services.photos.{part}: missing: ")


@pytest.mark.parametrize("part", ["sign_in", "backup"])
def test_none_needs_a_reason(part: str) -> None:
    for decision in ({"by": "none"}, {"by": "none", "reason": "  "}):
        problems = _problems(lambda d, s, v=decision: s.update({part: v}))
        assert len(problems) == 1
        assert problems[0].startswith(f"services.photos.{part}.reason: ")
    reason = {"by": "none", "reason": "Nothing to keep."}
    assert _problems(lambda d, s: s.update({part: reason})) == []


def test_health_cannot_be_declined() -> None:
    declined = {"by": "none", "reason": "It never breaks."}
    problems = _problems(lambda d, s: s.update(health=declined))
    assert problems == [
        "services.photos.health: `by: none` is not one of 'page', 'state', 'job'"
    ]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (
            lambda d, s: s.update(machine="cellar"),
            "services.photos.machine: 'cellar' is not one of `machines`",
        ),
        (
            lambda d, s: s["address"].update(reach="moon"),
            "services.photos.address.reach: 'moon' is not one of `networks`",
        ),
        (
            lambda d, s: s["tile"].update(group="Cellar"),
            "services.photos.tile.group: 'Cellar' is not one of `groups`",
        ),
        (
            lambda d, s: d.update(groups=["Home", "Home"]),
            "groups: 'Home' is there twice",
        ),
        (
            lambda d, s: s.update(signin={"by": "own"}),
            "services.photos.signin: no such key here",
        ),
        (
            lambda d, s: s.update(sign_in={"reason": "x"}),
            "services.photos.sign_in: missing `by`: say who signs people in, "
            "or `by: none` with a reason",
        ),
        (
            lambda d, s: s["address"].pop("by"),
            "services.photos.address: missing `by`: front-door or own",
        ),
        (
            lambda d, s: s["address"].update(name="a.b"),
            "services.photos.address.name: 'a.b' is not a name in lower-case "
            "letters, digits and hyphens",
        ),
        (
            lambda d, s: s["address"].update(self_signed=True),
            "services.photos.address.self_signed: only https has a certificate",
        ),
        (
            lambda d, s: d["machines"]["node"].update(address="http://node:80"),
            "machines.node.address: 'http://node:80' is not a host name or an IP "
            "address (no scheme, no port)",
        ),
        (
            lambda d, s: d["services"].update({"Photo Album": s}),
            "services.Photo Album: 'Photo Album' is not a name in lower-case "
            "letters, digits and hyphens",
        ),
        (
            lambda d, s: s.update(run_by="nobody", health={"by": "state"}),
            "services.photos.health: nothing here runs it, so there is no state "
            "to read",
        ),
        (
            lambda d, s: s["tile"].update(link="https://example.org"),
            "services.photos.tile.link: the tile already opens the service's address",
        ),
        (
            lambda d, s: (s.pop("address"), s.update(sign_in={"by": "own"})),
            "services.photos.health.page: with no address, give the whole one here",
        ),
    ],
)
def test_a_mistake_is_one_problem_in_plain_words(
    change: Callable[[dict[str, Any], dict[str, Any]], object], expected: str
) -> None:
    assert _problems(change) == [expected]


def test_the_front_door_guards_only_what_it_serves() -> None:
    own = {"by": "own", "url": "https://photos.example.org", "reach": "everywhere"}
    problems = _problems(
        lambda d, s: s.update(address=own, sign_in={"by": "front-door"})
    )
    assert problems == [
        "services.photos.sign_in: the front door guards only an address it serves"
    ]


def test_nobody_signs_in_to_a_service_with_no_address() -> None:
    problems = _problems(
        lambda d, s: (s.pop("address"), s.update(health={"by": "state"}))
    )
    assert problems == [
        "services.photos.sign_in: nobody can sign in to a service with no address"
    ]


def test_an_address_belongs_to_one_service() -> None:
    def same_name(d: dict[str, Any], s: dict[str, Any]) -> None:
        _second(d)["address"]["name"] = "photos"

    def same_port(d: dict[str, Any], s: dict[str, Any]) -> None:
        _second(d)["address"]["port"] = 2283

    def same_url(d: dict[str, Any], s: dict[str, Any]) -> None:
        own = {"by": "own", "url": "https://git.example.org", "reach": "everywhere"}
        s["address"] = own
        _second(d, address={**own, "url": "https://git.example.org/"})

    assert _problems(same_name) == [
        "services.music.address.name: 'photos' is already photos's"
    ]
    assert _problems(same_port) == [
        "services.music.address.port: 127.0.0.1:2283 is already photos's"
    ]
    assert _problems(same_url) == [
        "services.music.address.url: https://git.example.org/ is already photos's"
    ]


def test_the_same_port_on_another_host_is_another_address() -> None:
    def change(d: dict[str, Any], s: dict[str, Any]) -> None:
        _second(d)["address"] |= {"port": 2283, "host": "192.0.2.9"}

    assert _problems(change) == []


def test_names_are_unique_where_they_are_seen() -> None:
    assert _problems(lambda d, s: _second(d, name="Photos")) == [
        "services.music.name: photos has the same name in 'Home'"
    ]
    tunnel = {
        "name": "shared",
        "direction": "out",
        "who": "The service",
        "to": "A provider",
        "close": "Remove the key",
    }

    def same_tunnel(d: dict[str, Any], s: dict[str, Any]) -> None:
        s["tunnels"] = [tunnel]
        _second(d, tunnels=[tunnel])

    assert _problems(same_tunnel) == [
        "services.music.tunnels: 'shared' is already photos's"
    ]


@pytest.mark.parametrize(
    "url", ["https://user:pass@example.org", "ftp://example.org", "example.org"]
)
def test_an_address_never_carries_a_password(url: str) -> None:
    own = {"by": "own", "url": url, "reach": "everywhere"}
    problems = _problems(lambda d, s: s.update(address=own))
    assert len(problems) == 1
    assert "without a user name or password" in problems[0]


@pytest.mark.parametrize("name", ["backup", "health", "address", "sign-in"])
def test_a_service_may_be_called_what_a_part_is_called(name: str) -> None:
    def change(d: dict[str, Any], s: dict[str, Any]) -> None:
        d["services"] = {name: s}
        s["backup"] = {"by": "none"}
        del s["machine"]

    assert [p.split(": ")[0] for p in _problems(change)] == [
        f"services.{name}.machine",
        f"services.{name}.backup.reason",
    ]


def test_every_problem_is_reported_at_once() -> None:
    def change(d: dict[str, Any], s: dict[str, Any]) -> None:
        s.update(machine="cellar")
        s["address"]["reach"] = "moon"
        s["tile"]["group"] = "Cellar"

    assert len(_problems(change)) == 3


def test_a_service_given_twice_is_refused_not_dropped() -> None:
    text = "version: 1\nservices:\n  photos: {}\n  photos: {}\n"
    with pytest.raises(DeploymentError) as error:
        parse_deployment(text)
    assert error.value.problems == ["line 4: 'photos' is there twice"]


@pytest.mark.parametrize("text", ["", "- a\n- b\n", "a: [\n"])
def test_a_file_that_is_not_a_deployment_is_refused(text: str) -> None:
    with pytest.raises(DeploymentError):
        parse_deployment(text)


def test_an_unknown_version_is_refused() -> None:
    problems = _problems(lambda d, s: d.update(version=2))
    assert len(problems) == 1
    assert problems[0].startswith("version: ")


def test_nothing_in_the_format_names_a_platform() -> None:
    schema = json.dumps(Deployment.model_json_schema()).lower()
    for word in ("docker", "podman", "systemd", "compose", "container", "launchd"):
        assert word not in schema


# --- aios services -----------------------------------------------------------


@pytest.mark.parametrize(("scheme", "port"), [("http", 443), ("https", 80)])
def test_a_port_of_the_other_scheme_is_refused(scheme: str, port: int) -> None:
    """Caddy would refuse every site for it, not only this one."""
    assert _problems(lambda d, s: s["address"].update(scheme=scheme, port=port)) == [
        f"services.photos.address.scheme: port {port} is not {scheme}'s"
    ]


@pytest.mark.parametrize(
    "how", ["files", "postgres", "mysql", "sqlite", "mongodb", "export"]
)
def test_each_way_to_copy_data_is_accepted_and_in_the_guide(how: str) -> None:
    backup = {"by": "capture", "data": [{"what": "data", "how": how}]}
    assert _problems(lambda d, s: s.update(backup=backup)) == []
    table = GUIDE.read_text().partition("| `how` | The copy is |")[2]
    assert f"`{how}`" in table.partition("\n\n")[0]


def test_an_address_with_a_zone_is_refused() -> None:
    [problem] = _problems(lambda d, s: s["address"].update(host="fe80::1%eth0"))
    assert "not a host name or an IP address" in problem


def test_check_passes_and_counts(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["services", "check", str(EXAMPLE)]) == 0
    assert "8 services on 3 machines, no problems" in capsys.readouterr().out


def test_check_lists_the_problems(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    document = copy.deepcopy(MINIMAL)
    del document["services"]["photos"]["backup"]
    file = tmp_path / "services.yaml"
    file.write_text(yaml.safe_dump(document))
    assert cli.main(["services", "check", str(file)]) == 1
    err = capsys.readouterr().err
    assert "services.photos.backup: missing" in err
    assert "1 problem(s)" in err


def test_check_reads_the_file_the_setting_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    get_settings.cache_clear()
    try:
        monkeypatch.delenv("ASTROCYTE_SERVICES_FILE", raising=False)
        assert cli.main(["services", "check"]) == 2
        get_settings.cache_clear()
        monkeypatch.setenv("ASTROCYTE_SERVICES_FILE", str(tmp_path / "none.yaml"))
        assert cli.main(["services", "check"]) == 2
        assert "No such file" in capsys.readouterr().err
        get_settings.cache_clear()
        monkeypatch.setenv("ASTROCYTE_SERVICES_FILE", str(EXAMPLE))
        assert cli.main(["services", "check"]) == 0
    finally:
        get_settings.cache_clear()


def test_schema_is_the_models_own(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["services", "schema"]) == 0
    assert json.loads(capsys.readouterr().out) == Deployment.model_json_schema()
