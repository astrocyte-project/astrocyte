"""The catalog, and what an entry may leave out because of it (ADR-019)."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator

from astrocyte.cli import main as cli
from astrocyte.registry import (
    Deployment,
    DeploymentError,
    catalog,
    load_deployment,
    parse_deployment,
)
from astrocyte.registry.entries import FrontDoorAddress
from astrocyte.registry.render import portal

EXAMPLE = Path("deploy/coach/config/services.example.yaml")

# The shortest entry: what only the deployment can decide.
SHORT: dict[str, Any] = {
    "app": "vaultwarden",
    "machine": "node",
    "address": {"by": "front-door", "name": "passwords", "reach": "everywhere"},
    "sign_in": {"by": "own"},
    "tile": {"group": "Home"},
}


def _document(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "version": 1,
        "domain": "home.example.org",
        "networks": {"everywhere": ["192.0.2.0/24"]},
        "machines": {"node": {"address": "127.0.0.1"}},
        "groups": ["Home"],
        "services": {"passwords": copy.deepcopy(entry)},
    }


def _parse(entry: dict[str, Any]) -> Deployment:
    return parse_deployment(yaml.safe_dump(_document(entry)))


def _problems(entry: dict[str, Any]) -> list[str]:
    try:
        _parse(entry)
    except DeploymentError as exc:
        return exc.problems
    return []


def _without(*parts: str) -> dict[str, Any]:
    return {part: value for part, value in SHORT.items() if part not in parts}


def test_the_catalog_holds_the_first_applications() -> None:
    assert set(catalog()) == {
        "home-assistant",
        "immich",
        "miniflux",
        "nextcloud",
        "silverbullet",
        "vaultwarden",
    }


@pytest.mark.parametrize("app", catalog())
def test_every_application_makes_a_valid_entry(app: str) -> None:
    for by in catalog()[app].sign_in:
        assert _problems(SHORT | {"app": app, "sign_in": {"by": by}}) == []


def test_nothing_in_the_catalog_names_a_platform() -> None:
    # Besides how it is run, where images have registries with such names.
    known = " ".join(
        app.model_dump_json(exclude={"run"}).lower() for app in catalog().values()
    )
    for word in ("docker", "podman", "systemd", "compose", "container", "launchd"):
        assert word not in known


def test_an_entry_gets_what_it_leaves_out() -> None:
    service = _parse(SHORT).services["passwords"]
    app = catalog()["vaultwarden"]
    assert service.name == "Vaultwarden"
    assert service.run_by == "astrocyte"
    assert isinstance(service.address, FrontDoorAddress)
    assert service.address.port == app.port == 80
    assert service.backup == app.backup
    assert service.health == app.health
    assert service.tile is not None
    assert (service.tile.description, service.tile.icon) == (app.description, app.icon)


def test_what_an_entry_says_counts() -> None:
    declined = {"by": "none", "reason": "A trial."}
    said = {
        "name": "Passwords",
        "run_by": "own-tool",
        "address": SHORT["address"] | {"port": 8222},
        "backup": declined,
        "health": {"by": "state"},
        "tile": {"group": "Home", "description": "Ours", "icon": "mdi-key"},
    }
    service = _parse(SHORT | said).services["passwords"].model_dump(mode="json")
    assert service["name"] == "Passwords"
    assert service["run_by"] == "own-tool"
    assert service["address"]["port"] == 8222
    # Whole, not mixed with the catalog's list of data.
    assert service["backup"] == declined
    assert service["health"]["by"] == "state"
    assert service["tile"]["description"] == "Ours"
    assert service["tile"]["icon"] == "mdi-key"


@pytest.mark.parametrize("part", ["machine", "sign_in"])
def test_what_only_the_deployment_can_decide_is_still_required(part: str) -> None:
    [problem] = _problems(_without(part))
    assert problem.startswith(f"services.passwords.{part}: missing: ")


def test_an_unknown_application_is_one_problem() -> None:
    """Not one more for each part it would have filled in."""
    assert _problems(SHORT | {"app": "vaultwardn"}) == [
        "services.passwords.app: 'vaultwardn' is not in the catalog: "
        "did you mean 'vaultwarden'?"
    ]
    assert _problems(SHORT | {"app": "zzz"}) == [
        "services.passwords.app: 'zzz' is not in the catalog"
    ]
    # Another mistake in the same entry is still told.
    problems = _problems(_without("machine") | {"app": "zzz", "colour": "red"})
    assert "services.passwords.colour: no such key here" in problems


def test_an_unknown_application_is_refused_in_a_complete_entry_too() -> None:
    assert _problems(FULL | {"app": "zzz"}) == [
        "services.passwords.app: 'zzz' is not in the catalog"
    ]


def test_an_address_of_its_own_gets_no_port() -> None:
    own = {"by": "own", "url": "https://pw.example.org", "reach": "everywhere"}
    assert _problems(SHORT | {"address": own}) == []


@pytest.mark.parametrize("app", [None, 7, ["vaultwarden"]])
def test_an_app_that_is_not_a_name_fills_in_nothing(app: Any) -> None:
    assert any("backup: missing" in p for p in _problems(SHORT | {"app": app}))


def test_an_application_is_not_asked_for_a_sign_in_it_does_not_offer() -> None:
    entry = SHORT | {"app": "home-assistant", "sign_in": {"by": "openid-connect"}}
    assert _problems(entry) == [
        "services.passwords.sign_in: Home Assistant does not offer `openid-connect`, "
        "only: own, front-door"
    ]
    for sign_in in ({"by": "front-door"}, {"by": "none", "reason": "A trial."}):
        assert _problems(entry | {"sign_in": sign_in}) == []


def test_an_entry_does_not_change_the_catalog() -> None:
    before = {id_: app.model_dump() for id_, app in catalog().items()}
    _parse(SHORT | {"backup": {"by": "none", "reason": "A trial."}})
    assert {id_: app.model_dump() for id_, app in catalog().items()} == before


def test_a_reader_does_not_see_the_difference() -> None:
    """The renderers read a filled-in entry, wherever its parts came from."""
    [[tile]] = [list(g.values())[0] for g in yaml.safe_load(portal(_parse(SHORT)))]
    assert tile["Vaultwarden"]["siteMonitor"] == "http://127.0.0.1:80/alive"


def test_a_version_is_for_an_application_and_in_quotes() -> None:
    assert _problems(SHORT | {"version": "1.38.0"}) == []
    assert _schema_accepts(SHORT | {"version": "1.38.0"})
    assert _problems(SHORT | {"version": 1.10}) == [
        "services.passwords.version: put it in quotes, or 1.10 is read as 1.1"
    ]
    [problem] = _problems(SHORT | {"version": "1.38:latest"})
    assert "is not a version" in problem
    assert _problems(FULL | {"version": "1.38.0"}) == [
        "services.passwords.version: only for an `app` from the catalog"
    ]


def test_files_are_for_an_application_and_beside_the_entries() -> None:
    assert _problems(SHORT | {"files": {"/data/a": "vault/a.txt"}}) == []
    assert _schema_accepts(SHORT | {"files": {"/data/a": "vault/a.txt"}})
    for bad in ("/etc/passwd", "../a.txt", "a/../../b"):
        [problem] = _problems(SHORT | {"files": {"/data/a": bad}})
        assert f"'{bad}' has to be beside or below" in problem
    [problem] = _problems(SHORT | {"files": {"data/a": "a.txt"}})
    assert "is not a whole path" in problem
    assert _problems(FULL | {"files": {"/data/a": "a.txt"}}) == [
        "services.passwords.files: only for an `app` from the catalog"
    ]


# --- the published schema ----------------------------------------------------


def _schema_accepts(entry: dict[str, Any]) -> bool:
    schema = Deployment.model_json_schema()
    Draft202012Validator.check_schema(schema)
    return bool(Draft202012Validator(schema).is_valid(_document(entry)))


FULL = _without("app") | {
    "name": "Passwords",
    "run_by": "own-tool",
    "address": SHORT["address"] | {"port": 8222},
    "backup": {"by": "none", "reason": "A trial."},
    "health": {"by": "state"},
    "tile": {"group": "Home", "description": "Ours"},
}


def test_the_schema_accepts_what_the_check_accepts() -> None:
    own = {"by": "own", "url": "https://pw.example.org", "reach": "everywhere"}
    for entry in (SHORT, FULL, FULL | {"app": "vaultwarden"}, FULL | {"address": own}):
        assert _schema_accepts(entry)
        assert _problems(entry) == []
    schema = Draft202012Validator(
        json.loads(json.dumps(Deployment.model_json_schema()))
    )
    assert schema.is_valid(yaml.safe_load(EXAMPLE.read_text()))


@pytest.mark.parametrize("part", ["name", "run_by", "backup", "health"])
def test_without_an_app_the_schema_and_the_check_miss_the_same(part: str) -> None:
    entry = {key: value for key, value in FULL.items() if key != part}
    assert not _schema_accepts(entry)
    assert not _schema_accepts(entry | {"app": None})
    assert len(_problems(entry)) == 1


@pytest.mark.parametrize(
    ("part", "key"), [("address", "port"), ("tile", "description")]
)
def test_the_same_holds_inside_a_part(part: str, key: str) -> None:
    entry = copy.deepcopy(FULL)
    del entry[part][key]
    assert not _schema_accepts(entry)
    assert len(_problems(entry)) == 1


# --- the example and the command ---------------------------------------------


def test_the_example_shows_a_short_entry() -> None:
    written = yaml.safe_load(EXAMPLE.read_text())["services"]["passwords"]
    assert "backup" not in written and "health" not in written
    assert load_deployment(EXAMPLE).services["passwords"].backup.by == "capture"


def test_the_command_lists_the_catalog(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["services", "catalog"]) == 0
    out = capsys.readouterr().out
    for id_, app in catalog().items():
        assert id_ in out and app.description in out
    assert "signs in by: openid-connect, own" in out
