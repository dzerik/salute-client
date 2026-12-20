"""Compliance check: salute_client/ не должен импортировать HA.

Защищает архитектурное правило из CLAUDE.md: salute_client/ — standalone-ready
пакет, готовый к extract в свой PyPI-пакет одним поиск-заменой.
"""

from __future__ import annotations

import ast
import pathlib

FORBIDDEN_TOP_LEVEL = {"custom_components", "homeassistant", "voluptuous", "aiohttp"}

PACKAGE_ROOT = pathlib.Path(__file__).resolve().parents[2] / "src" / "salute_client"


def _iter_salute_client_files():
    return [p for p in PACKAGE_ROOT.rglob("*.py") if "__pycache__" not in p.parts]


def test_salute_client_root_exists():
    assert PACKAGE_ROOT.is_dir(), f"salute_client/ not found at {PACKAGE_ROOT}"


def test_no_ha_imports_in_salute_client():
    """Ни один файл salute_client/ не импортирует homeassistant/voluptuous/aiohttp."""
    violations = []
    for path in _iter_salute_client_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            mods: list[str] = []
            if isinstance(node, ast.Import):
                mods = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue  # relative imports — это аиосбер сам себя
                if node.module:
                    mods = [node.module.split(".")[0]]
            bad = set(mods) & FORBIDDEN_TOP_LEVEL
            if bad:
                violations.append(
                    f"{path.relative_to(PACKAGE_ROOT.parent)}:{node.lineno} imports {bad}"
                )

    assert not violations, "salute_client must be HA-free:\n" + "\n".join(violations)


def test_no_relative_imports_outside_salute_client():
    """Relative imports не должны выходить за пределы salute_client/.

    Проверяется через `level=N`: salute_client/X/Y.py с `from ... import` (level >= 3
    относительно salute_client/X/Y.py = sberhome) — запрещено.
    """
    violations = []
    for path in _iter_salute_client_files():
        # Глубина файла относительно salute_client/
        depth = len(
            path.relative_to(PACKAGE_ROOT).parents
        )  # salute_client/x.py = 1, salute_client/a/b.py = 2
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        # level=1 = подняться на 1; чтобы выйти из salute_client — нужно подняться на `depth`
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level > 0 and node.level > depth:
                violations.append(
                    f"{path.relative_to(PACKAGE_ROOT.parent)}:{node.lineno} "
                    f"relative import escapes salute_client "
                    f"(level={node.level}, depth={depth})"
                )

    assert not violations, (
        "salute_client must not reach outside via relative import:\n" + "\n".join(violations)
    )
