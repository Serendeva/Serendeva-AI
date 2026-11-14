"""Architecture rule: fim/ is its own service and never imports the worker (SYSTEM_ARCHITECTURE.md)."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_fim_does_not_import_the_worker() -> None:
    offenders = [
        str(p.relative_to(ROOT))
        for p in (ROOT / "fim").rglob("*.py")
        if re.search(r"^\s*(from|import)\s+worker\b", p.read_text(), re.M)
    ]
    assert offenders == []
