"""Pure domain dependency boundary test (enforces one-way architecture rule)."""

from __future__ import annotations

import ast
from pathlib import Path

DOMAIN_DIR = Path(__file__).resolve().parents[2] / "app" / "domain"

FORBIDDEN_ROOTS = {
    "fastapi",
    "starlette",
    "sqlalchemy",
    "alembic",
    "psycopg",
    "httpx",
    "requests",
    "argon2",
    "cryptography",
    "google",
    "openai",
}

FORBIDDEN_APP_SUBPACKAGES = {
    "api",
    "auth",
    "db",
    "jobs",
    "adapters",
    "services",
    "config",
    "cli",
    "worker",
    "main",
}


def test_domain_imports_are_pure() -> None:
    py_files = sorted(DOMAIN_DIR.rglob("*.py"))
    assert py_files, "Expected at least one module in app/domain/"

    violations: list[str] = []
    for path in py_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root in FORBIDDEN_ROOTS:
                        violations.append(f"{path.name}: import {alias.name}")
                    if alias.name.startswith("app."):
                        sub = alias.name.split(".")[1]
                        if sub in FORBIDDEN_APP_SUBPACKAGES:
                            violations.append(f"{path.name}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                if root in FORBIDDEN_ROOTS:
                    violations.append(f"{path.name}: from {node.module}")
                if node.module.startswith("app."):
                    parts = node.module.split(".")
                    if len(parts) > 1 and parts[1] in FORBIDDEN_APP_SUBPACKAGES:
                        violations.append(f"{path.name}: from {node.module}")

    assert not violations, f"Domain boundary violated: {violations}"
