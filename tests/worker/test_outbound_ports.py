"""Architecture checks on the outbound ports (G3): plain types only, no providers, every error code mapped."""
from __future__ import annotations

import ast
import importlib
import inspect
import typing
from pathlib import Path
from typing import Protocol

import pytest

from shared.contracts import WORKER_ERROR_CODES
from worker.jobs.dispatcher import _CODE_BY_EXCEPTION

PORTS = Path(__file__).resolve().parents[2] / "worker/ports/outbound"
MODULES = sorted(p for p in PORTS.glob("*.py") if p.name != "__init__.py")
# A port is an interface: standard-library typing only. Provider SDKs, transport and adapters stay out.
ALLOWED_IMPORTS = {"__future__", "typing", "dataclasses", "collections.abc", "datetime"}


def imports_of(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def is_legacy(path: Path) -> bool:
    return "LEGACY (pre-contract)" in path.read_text()


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.stem)
def test_a_port_imports_only_standard_typing(path: Path) -> None:
    assert imports_of(path) <= ALLOWED_IMPORTS


@pytest.mark.parametrize("path", [p for p in MODULES if not is_legacy(p)], ids=lambda p: p.stem)
def test_a_typed_port_returns_typed_values_never_untyped_dicts(path: Path) -> None:
    module = importlib.import_module(f"worker.ports.outbound.{path.stem}")
    protocols = [c for _, c in inspect.getmembers(module, inspect.isclass)
                 if Protocol in getattr(c, "__mro__", ()) and c is not Protocol and c.__module__ == module.__name__]
    assert protocols, "every port module defines a Protocol"
    for protocol in protocols:
        for name, method in inspect.getmembers(protocol, inspect.isfunction):
            if name.startswith("_"):
                continue
            returned = typing.get_type_hints(method)["return"]
            assert returned not in (dict, typing.Any), f"{protocol.__name__}.{name} returns an untyped value"
            assert typing.get_origin(returned) is not dict, f"{protocol.__name__}.{name} returns a dict"


def test_every_legacy_port_names_its_only_caller() -> None:
    for path in filter(is_legacy, MODULES):
        assert "worker/usecases/" in path.read_text(), path.name


def test_every_contract_error_code_has_a_domain_exception_the_dispatcher_maps() -> None:
    mapped = {code for _, code, _ in _CODE_BY_EXCEPTION}
    # The version mismatch is decided while parsing, before any handler runs.
    assert mapped | {"CONTRACT_VERSION_MISMATCH"} == set(WORKER_ERROR_CODES)
