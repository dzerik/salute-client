"""Install the relevant files from a local wheel for offline HACS installations."""

import argparse
import json
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

PARTS = {"sberhome": {"home", "cast", "audio", "exceptions.py", "_http.py"}, "sboom_ha": {"sboom"}}


def bundle(wheel: Path, domain: str) -> dict[Path, bytes]:
    allowed = PARTS[domain] | {"__init__.py", "py.typed"}
    result = {}
    with ZipFile(wheel) as archive:
        for name in archive.namelist():
            parts = PurePosixPath(name).parts
            if len(parts) < 2 or name.endswith("/"):
                continue
            if ".." in parts or "\\" in name:
                raise ValueError(f"Unsafe archive path {name}")
            if parts[0] == "salute_client" and parts[1] in allowed:
                result[Path(*parts[1:])] = archive.read(name)
            if (
                parts[0].startswith("salute_client-")
                and parts[0].endswith(".dist-info")
                and parts[1] == "licenses"
                and parts[-1] in {"LICENSE", "LICENSE.sboom"}
            ):
                result[Path(parts[-1])] = archive.read(name)
    # Wheels through 0.4.2 predate the shared HTTP helper.
    if domain == "sberhome" and not any(b"._http import" in data for data in result.values()):
        allowed.discard("_http.py")
    for part in allowed:
        required = Path(part, "__init__.py") if "." not in part else Path(part)
        if required not in result:
            raise ValueError(f"Incomplete wheel, missing {required}")
    result[Path("GENERATED.md")] = (
        f"Сформировано из {wheel.name}. Изменения вносите в salute-client.\n"
        "Для обновления используйте scripts/sync_integrations.py.\n"
    ).encode()
    return result


def sync(wheel: Path, project: Path, domain: str, *, check: bool) -> bool:
    component = project / "custom_components" / domain
    if json.loads((component / "manifest.json").read_text())["domain"] != domain:
        raise ValueError(f"Wrong integration at {component}")
    dest = component / "_salute_client"
    expected = bundle(wheel, domain)
    actual = {
        p.relative_to(dest) for p in dest.rglob("*") if p.is_file() and "__pycache__" not in p.parts
    }
    stale = actual - expected.keys()
    for path in sorted(stale):
        print(f"Unexpected file {dest / path}")
    changed = False
    for name, data in expected.items():
        path = dest / name
        if not path.resolve().is_relative_to(component.resolve()):
            raise ValueError(f"Path outside component {path}")
        if path.is_file() and path.read_bytes() == data:
            continue
        if check:
            print(f"Out of date {path}")
            changed = True
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    return not stale and not changed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--home", type=Path)
    parser.add_argument("--sboom", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if not args.home and not args.sboom:
        parser.error("Provide --home and/or --sboom")
    ok = True
    for project, domain in ((args.home, "sberhome"), (args.sboom, "sboom_ha")):
        if project is not None:
            ok &= sync(args.wheel, project, domain, check=args.check)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
