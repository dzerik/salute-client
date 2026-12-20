"""Guarantee separate HACS slices and detect hand edits in them."""

import json
import runpy
from pathlib import Path
from zipfile import ZipFile

import pytest

tool = runpy.run_path(str(Path(__file__).parents[1] / "scripts/sync_integrations.py"))


@pytest.mark.parametrize("domain", ["sberhome", "sboom_ha"])
def test_wheel_sync(tmp_path, domain):
    component = tmp_path / "custom_components" / domain
    component.mkdir(parents=True)
    (component / "manifest.json").write_text(json.dumps({"domain": domain}))
    wheel = tmp_path / "test.whl"
    with ZipFile(wheel, "w") as archive:
        for package in ("", "home/", "cast/", "audio/", "sboom/"):
            archive.writestr(f"salute_client/{package}__init__.py", "ok")
        for file in ("py.typed", "exceptions.py"):
            archive.writestr("salute_client/" + file, "")
    sync = tool["sync"]
    assert not sync(wheel, tmp_path, domain, check=True)
    assert sync(wheel, tmp_path, domain, check=False)
    assert sync(wheel, tmp_path, domain, check=True)
    dest = component / "_salute_client"
    assert (dest / "sboom").is_dir() == (domain == "sboom_ha")
    assert (dest / "home").is_dir() == (domain == "sberhome")
    (dest / "__init__.py").write_text("different")
    assert not sync(wheel, tmp_path, domain, check=True)
    assert (dest / "__init__.py").read_text() == "different"
    (dest / "extra.py").write_text("local")
    assert not sync(wheel, tmp_path, domain, check=False)
    assert (dest / "extra.py").read_text() == "local"
