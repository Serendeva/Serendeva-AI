"""Find and check local model weights (TECH_STACK.md §3.2).

The one place that knows the on-disk layout ``${MODEL_WEIGHTS_DIR}/<model>/<version>/<file>`` and checks
each file's size and SHA-256 against its pinned manifest entry. A missing, truncated or swapped file stops
the worker when the adapter is wired (before any job is taken), instead of producing wrong results later.

Used by the adapters at load time and by ``scripts/fetch_model_weights.py``. Messages name the model and
the file, never a full path or a URL.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from shared.exceptions import ConfigurationError

_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class WeightsFile:
    name: str  # file name inside the model's version folder
    url: str  # pinned source: a Hugging Face file at a commit revision, never a branch
    sha256: str
    size: int  # bytes


@dataclass(frozen=True)
class ModelWeights:
    model: str  # folder name, e.g. "fashion-clip"
    version: str  # folder name, e.g. the pinned revision "7e3ba62"
    licence: str
    files: tuple[WeightsFile, ...]

    @property
    def label(self) -> str:
        """``<model>@<version>``: how logs (and, where the contract has one, ``modelVersion``) name it."""
        return f"{self.model}@{self.version}"

    def folder(self, weights_dir: str | Path) -> Path:
        return Path(weights_dir) / self.model / self.version


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def matches(path: Path, file: WeightsFile) -> bool:
    """True when ``path`` is exactly the pinned file (size first: it is free and catches a truncation)."""
    return path.is_file() and path.stat().st_size == file.size and sha256_of(path) == file.sha256


def verify(weights: ModelWeights, weights_dir: str | Path) -> Path:
    """Return the model's folder after checking every pinned file in it; ConfigurationError otherwise."""
    folder = weights.folder(weights_dir)
    for file in weights.files:
        path = folder / file.name
        if not path.is_file():
            raise ConfigurationError(
                f"{weights.label}: {file.name} is missing from MODEL_WEIGHTS_DIR "
                "(run scripts/fetch_model_weights.py)"
            )
        if not matches(path, file):
            raise ConfigurationError(f"{weights.label}: {file.name} does not match its pinned SHA-256")
    return folder
