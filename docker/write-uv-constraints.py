#!/usr/bin/env python3
"""Write and enforce uv constraint-dependencies for Docker installs.

`uv pip install` does not read [tool.uv] constraint-dependencies, so image
builds pass the generated file with `-c`. Base-image packages such as
setuptools are upgraded afterwards when they are already installed and fall
below the constraint.
"""

from __future__ import annotations

import argparse
import subprocess
import tomllib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

PYPROJECT = Path("pyproject.toml")
OUTPUT = Path("/tmp/uv-constraints.txt")


def load_constraints() -> list[str]:
    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    constraints = data.get("tool", {}).get("uv", {}).get("constraint-dependencies", [])
    if not constraints:
        raise SystemExit("pyproject.toml is missing [tool.uv] constraint-dependencies")
    return list(constraints)


def write_constraints(constraints: list[str]) -> None:
    OUTPUT.write_text("\n".join(constraints) + "\n", encoding="utf-8")


def constraint_name(spec: str) -> str:
    for separator in ("===", "==", ">=", "<=", "~=", "!=", ">", "<"):
        if separator in spec:
            return spec.split(separator, 1)[0].strip()
    return spec.strip()


def enforce_installed_constraints(constraints: list[str]) -> None:
    installed_specs: list[str] = []
    for spec in constraints:
        name = constraint_name(spec)
        try:
            version(name)
        except PackageNotFoundError:
            continue
        installed_specs.append(spec)
    if not installed_specs:
        return
    subprocess.check_call(
        [
            "uv",
            "pip",
            "install",
            "--system",
            "-c",
            str(OUTPUT),
            *installed_specs,
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--enforce",
        action="store_true",
        help="Upgrade already-installed packages that are listed in the constraints",
    )
    args = parser.parse_args()
    constraints = load_constraints()
    write_constraints(constraints)
    if args.enforce:
        enforce_installed_constraints(constraints)


if __name__ == "__main__":
    main()
