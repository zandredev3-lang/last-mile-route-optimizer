"""Architectural boundary tests enforcing pure stdlib-only domain code and zero Any."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

DOMAIN_DIR = Path(__file__).resolve().parents[2] / "src" / "last_mile" / "domain"


def test_domain_has_zero_external_framework_imports() -> None:
    stdlib_modules = sys.stdlib_module_names
    for py_file in sorted(DOMAIN_DIR.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top_pkg = alias.name.split(".")[0]
                    assert top_pkg in stdlib_modules or top_pkg == "last_mile", (
                        f"Disallowed import '{alias.name}' in {py_file.name}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                top_pkg = node.module.split(".")[0]
                if top_pkg == "last_mile":
                    assert node.module.startswith("last_mile.domain"), (
                        f"Domain file {py_file.name} cannot import '{node.module}'"
                    )
                else:
                    assert top_pkg in stdlib_modules, (
                        f"Disallowed import '{node.module}' in {py_file.name}"
                    )


def test_domain_contains_zero_any_annotations() -> None:
    for py_file in sorted(DOMAIN_DIR.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == "Any":
                raise AssertionError(f"Found forbidden 'Any' identifier in {py_file.name}")
            if isinstance(node, ast.Attribute) and node.attr == "Any":
                raise AssertionError(f"Found forbidden '.Any' attribute in {py_file.name}")
