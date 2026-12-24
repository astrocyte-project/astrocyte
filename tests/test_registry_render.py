"""What is rendered from the service entries, and what is held back (ADR-018).

``deploy/coach/e2e/check_front_door_sites.sh`` runs the rendered sites in Caddy.
"""

import copy
import re
import textwrap
from pathlib import Path
from typing import Any

import pytest
import yaml

from astrocyte.cli import main as cli
from astrocyte.registry import DeploymentError, load_deployment, parse_deployment
from astrocyte.registry.entries import Deployment
from astrocyte.registry.render import (
    awaiting_sign_in,
    front_door,
    load_widgets,
    portal,
)

EXAMPLE = Path("deploy/coach/config/services.example.yaml")
GUIDE = Path("docs/service-entries.md")

DOCUMENT: dict[str, Any] = {
    "version": 1,
    "domain": "home.example.org",
    "networks": {
        "everywhere": ["192.0.2.0/24", "2001:db8::/32"],
        "management": ["192.0.2.16/28"],
    },
    "machines": {"node": {"address": "127.0.0.1"}},
    "groups": ["Empty", "Home"],
    "services": {
        "photos": {
            "name": "Photos",
            "machine": "node",
            "run_by": "own-tool",
            "address": {
                "by": "front-door",
                "name": "pictures",
                "port": 2283,
                "reach": "everywhere",
            },
            "sign_in": {"by": "own"},
            "backup": {"by": "none", "reason": "A test."},
            "health": {"by": "page", "page": "/ping"},
            "tile": {"group": "Home", "description": "Photos"},
        }
    },
}


def _deployment(address: dict[str, Any] | None = None, **service: Any) -> Deployment:
    document = copy.deepcopy(DOCUMENT)
    photos = document["services"]["photos"]
    photos["address"] |= address or {}
    photos |= service
    return parse_deployment(yaml.safe_dump(document, sort_keys=False))


def _tile(deployment: Deployment, **widgets: Any) -> dict[str, Any]:
    page = yaml.safe_load(portal(deployment, widgets))
    assert [list(group) for group in page] == [["Home"]]  # no empty section
    tile: dict[str, Any] = page[0]["Home"][0]["Photos"]
    return tile


# --- the front door ----------------------------------------------------------


def test_a_site_refuses_first_and_passes_on_second() -> None:
    lines = [line.strip() for line in front_door(_deployment()).splitlines()]
    order = [
        lines.index("@site-pictures host pictures.home.example.org"),
        lines.index("@outside-pictures not remote_ip 192.0.2.0/24 2001:db8::/32"),
        lines.index("respond @outside-pictures 403"),
        lines.index("reverse_proxy http://127.0.0.1:2283 {"),
    ]
    assert order == sorted(order)


def test_every_site_of_the_example_has_its_own_client_ranges() -> None:
    deployment = load_deployment(EXAMPLE)
    text = front_door(deployment)
    published = [
        s.address
        for s in deployment.services.values()
        if s.address and s.address.by == "front-door"
    ]
    assert len(published) == 5
    for address in published:
        ranges = " ".join(map(str, deployment.networks[address.reach]))
        assert f"@outside-{address.name} not remote_ip {ranges}\n" in text
        assert f"respond @outside-{address.name} 403\n" in text
    # A name is defined once in the whole file, or Caddy refuses all of it.
    matchers = re.findall(r"^\s*(@\S+) (?:host|not)", text, flags=re.MULTILINE)
    assert len(matchers) == len(set(matchers)) == 10


def test_a_page_that_needs_the_front_doors_sign_in_stays_closed() -> None:
    """Nothing signs anyone in there yet (#132), so nothing may be passed on."""
    deployment = _deployment(sign_in={"by": "front-door"})
    text = front_door(deployment)
    assert awaiting_sign_in(deployment) == ["photos"]
    assert "503" in text
    assert "reverse_proxy" not in text
    assert "2283" not in text


def test_an_address_of_its_own_gets_no_site() -> None:
    document = copy.deepcopy(DOCUMENT)
    document["services"]["photos"]["address"] = {
        "by": "own",
        "url": "https://photos.example.org",
        "reach": "everywhere",
    }
    assert "@site" not in front_door(parse_deployment(yaml.safe_dump(document)))


def test_only_a_self_signed_service_skips_the_certificate_check() -> None:
    https = {"scheme": "https", "port": 8443}
    assert "insecure" not in front_door(_deployment(https))
    assert "tls_insecure_skip_verify" in front_door(
        _deployment(https | {"self_signed": True})
    )


@pytest.mark.parametrize(
    ("host", "upstream"),
    [
        ("photos.example.org", "http://photos.example.org:2283"),
        ("2001:db8::7", "http://[2001:db8::7]:2283"),
    ],
)
def test_a_service_may_answer_elsewhere_than_its_machine(
    host: str, upstream: str
) -> None:
    assert f"reverse_proxy {upstream} {{" in front_door(_deployment({"host": host}))


@pytest.mark.parametrize(
    ("address", "location", "comes_back"),
    [
        ({}, "http://127.0.0.1:2283/login", True),
        # Firmware that answers with its bare address.
        ({}, "http://192.0.2.9:2283", True),
        ({}, "http://127.0.0.1:22830/login", False),
        ({}, "https://login.example.org/", False),
        ({}, "/login", False),
        ({"port": 80, "host": "a.example.org"}, "http://a.example.org/x", True),
        ({"port": 80, "host": "a.example.org"}, "http://a.example.org:80/x", True),
        ({"port": 80, "host": "a.example.org"}, "http://a.example.org:81/x", False),
        ({"port": 80, "host": "a.example.org"}, "http://b.example.org/x", False),
        ({"port": 80, "host": "a.example.org"}, "http://a.example.org.b/x", False),
        ({"port": 80, "host": "2001:db8::7"}, "http://[2001:db8::7]/x", True),
    ],
)
def test_only_a_redirect_to_the_service_itself_is_rewritten(
    address: dict[str, Any], location: str, comes_back: bool
) -> None:
    text = front_door(_deployment(address))
    found = re.search(r'header_down Location "(.+)" "(.+)\$1"', text)
    assert found
    assert (re.search(found[1], location) is not None) is comes_back
    assert found[2] == "https://pictures.home.example.org"


# --- the portal --------------------------------------------------------------


def test_a_tile_opens_the_front_door_and_is_watched_from_the_node() -> None:
    assert _tile(_deployment({"path": "/ui"})) == {
        "description": "Photos",
        "href": "https://pictures.home.example.org/ui",
        "siteMonitor": "http://127.0.0.1:2283/ping",
    }


def test_a_whole_health_page_is_used_as_it_is() -> None:
    page = "https://status.example.org/photos"
    tile = _tile(_deployment(health={"by": "page", "page": page}))
    assert tile["siteMonitor"] == page


def test_a_state_or_a_job_is_not_shown_as_a_page() -> None:
    assert "siteMonitor" not in _tile(_deployment(health={"by": "state"}))


def test_the_example_portal() -> None:
    page = yaml.safe_load(portal(load_deployment(EXAMPLE)))
    assert [group for section in page for group in section] == [
        "Coach",
        "Home",
        "Network",
    ]
    tiles = {n: t for s in page for g in s.values() for e in g for n, t in e.items()}
    assert len(tiles) == 8
    assert tiles["Git"]["href"] == "https://git.example.org"
    assert tiles["Git"]["siteMonitor"] == "https://git.example.org/-/health"
    assert "href" not in tiles["Notes connector"]
    assert tiles["Dependency updates"]["href"].endswith("/-/pipelines")
    # One portal program's words, and one platform's, stay out of an entry.
    assert not {"container", "server", "widget"} & {
        k for t in tiles.values() for k in t
    }


def test_a_widget_is_put_in_its_services_tile(tmp_path: Path) -> None:
    deployment = _deployment()
    widget = {"type": "immich", "key": "{{HOMEPAGE_VAR_PHOTOS_KEY}}"}
    file = tmp_path / "widgets.yaml"
    file.write_text(yaml.safe_dump({"photos": widget}))
    widgets = load_widgets(file, deployment)
    assert _tile(deployment, **widgets)["widget"] == widget


def test_the_guides_widgets_fit_the_example(tmp_path: Path) -> None:
    block = re.search(r"^  ```yaml\n(.*?)^  ```", GUIDE.read_text(), re.DOTALL | re.M)
    assert block
    file = tmp_path / "widgets.yaml"
    file.write_text(textwrap.dedent(block[1]))
    assert list(load_widgets(file, load_deployment(EXAMPLE))) == ["grafana"]


def test_a_widget_that_would_not_show_is_refused(tmp_path: Path) -> None:
    file = tmp_path / "widgets.yaml"
    file.write_text("{photo: {type: immich}, photos: {key: x}}")
    with pytest.raises(DeploymentError) as refused:
        load_widgets(file, _deployment())
    assert refused.value.problems == [
        "photo: not one of `services`",
        "photos: a widget needs a `type`",
    ]
    file.write_text("{photos: {type: immich}}")
    with pytest.raises(DeploymentError, match="no tile"):
        load_widgets(file, _deployment(tile=None))


# --- the command -------------------------------------------------------------


def test_render_prints_only_the_result(capsys: pytest.CaptureFixture[str]) -> None:
    """What it has to say goes to stderr, so the output can be piped."""
    assert cli.main(["services", "render", "front-door", str(EXAMPLE)]) == 0
    printed = capsys.readouterr()
    assert printed.out == front_door(load_deployment(EXAMPLE))
    assert "floor-plan: closed (503)" in printed.err

    assert cli.main(["services", "render", "portal", str(EXAMPLE)]) == 0
    printed = capsys.readouterr()
    assert printed.out == portal(load_deployment(EXAMPLE))
    assert printed.err == ""


def test_render_writes_a_file_and_keeps_it_when_the_entries_are_wrong(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "sites.caddy"
    command = ["services", "render", "front-door", "--output", str(out)]
    assert cli.main([*command, str(EXAMPLE)]) == 0
    assert capsys.readouterr().out == ""
    good, inode = out.read_text(), out.stat().st_ino
    assert good == front_door(load_deployment(EXAMPLE))

    broken = tmp_path / "services.yaml"
    broken.write_text("version: 1")
    assert cli.main([*command, str(broken)]) == 1
    assert out.read_text() == good
    # The same file, for a container that mounts it by itself.
    assert cli.main([*command, str(EXAMPLE)]) == 0
    assert out.stat().st_ino == inode

    command[-1] = str(tmp_path / "missing" / "sites.caddy")
    assert cli.main([*command, str(EXAMPLE)]) == 2


def test_render_portal_reads_the_widgets(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    widgets = tmp_path / "widgets.yaml"
    command = ["services", "render", "portal", str(EXAMPLE), "--widgets", str(widgets)]
    assert cli.main(command) == 2
    widgets.write_text("{nobody: {type: grafana}}")
    assert cli.main(command) == 1
    printed = capsys.readouterr()
    assert printed.out == ""
    assert "nobody: not one of `services`" in printed.err
    widgets.write_text("{grafana: {type: grafana}}")
    assert cli.main(command) == 0
    assert "widget:" in capsys.readouterr().out
