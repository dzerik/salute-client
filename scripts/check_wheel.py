"""Exercise the actual wheel in isolated environments. Run with uv available."""

import argparse
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

VERIFY = """
from importlib.util import find_spec
from importlib import import_module
import sys
import pkgutil
import salute_client
from pathlib import Path
assert Path(salute_client.__file__).is_relative_to(sys.prefix)
extra = sys.argv[1]
if extra:
    package = import_module("salute_client." + extra)
    for part in pkgutil.walk_packages(package.__path__, package.__name__ + "."):
        import_module(part.name)
for module, users in {"homeassistant": (), "av": ("audio",), "httpx": ("home", "audio"),
                      "websockets": ("cast","home","sboom")}.items():
    assert (find_spec(module) is not None) == (extra in users), (extra, module)
"""


def verify(wheel: Path, version: str, extra: str) -> None:
    with TemporaryDirectory() as work:
        python = Path(work) / "env/bin/python"
        subprocess.run(["uv", "venv", "-q", "--python", version, "env"], cwd=work, check=True)
        dependency = "salute-client" + (f"[{extra}]" if extra else "") + " @ " + wheel.as_uri()
        subprocess.run(
            ["uv", "pip", "install", "-q", "--python", str(python), dependency],
            cwd=work,
            check=True,
        )
        subprocess.run([python, "-I", "-c", VERIFY, extra], cwd=work, check=True)
        if extra == "home":
            for example in ("list_devices", "ws_listen"):
                path = Path(__file__).resolve().parents[1] / "examples" / f"{example}.py"
                subprocess.run([python, "-I", str(path), "--demo"], cwd=work, check=True)
        print(version, extra or "base", "OK", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    args = parser.parse_args()
    for version in ("3.11", "3.12", "3.13", "3.14"):
        for extra in ("", "sboom", "cast", "audio", "home"):
            verify(args.wheel.resolve(), version, extra)
