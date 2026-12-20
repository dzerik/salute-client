"""Run with the HA test interpreter plus zvuk-client, from a clean checkout pair."""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def stage(project: Path, domain: str, dest: Path, ref: str | None) -> None:
    base = Path("custom_components") / domain
    if ref:
        names = subprocess.check_output(
            ["git", "ls-tree", "-r", "--name-only", ref, "--", str(base)], cwd=project, text=True
        ).splitlines()
    else:
        names = [str(base / "manifest.json")] + [
            str(p.relative_to(project)) for p in (project / base).rglob("*.py")
        ]
    for name in names:
        if name.endswith((".py", "/manifest.json")):
            path = dest / name
            path.parent.mkdir(parents=True, exist_ok=True)
            data = (
                subprocess.check_output(["git", "show", f"{ref}:{name}"], cwd=project)
                if ref
                else (project / name).read_bytes()
            )
            path.write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--sboom", type=Path, required=True)
    parser.add_argument("--previous-home", required=True)
    parser.add_argument("--previous-sboom", required=True)
    args = parser.parse_args()
    reference = None
    for old_home, old_sboom, use_wheel in [
        (True, True, False),
        (False, True, False),
        (True, False, False),
        (False, False, False),
        (False, False, True),
    ]:
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            stage(args.home, "sberhome", folder, args.previous_home if old_home else None)
            stage(args.sboom, "sboom_ha", folder, args.previous_sboom if old_sboom else None)
            (folder / "probe.py").write_bytes(
                Path(__file__).with_name("integration_probe.py").read_bytes()
            )
            env = os.environ.copy()
            if use_wheel:
                env["PYTHONPATH"] = os.pathsep.join(
                    [str(args.wheel.resolve(strict=True)), env.get("PYTHONPATH", "")]
                )
            flags = ["1" if flag else "0" for flag in (old_home, old_sboom, use_wheel)]
            output = subprocess.check_output(
                [sys.executable, "-B", "probe.py", *flags], cwd=folder, env=env, timeout=30
            )
            if reference is None:
                reference = output
            assert output == reference, "Changed event, subscription or command"
            print(
                "wheel" if use_wheel else "HACS",
                "SberHome",
                "previous" if old_home else "new",
                "SBoom",
                "previous" if old_sboom else "new",
                "OK",
                flush=True,
            )


if __name__ == "__main__":
    main()
