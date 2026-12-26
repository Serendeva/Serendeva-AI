"""Download the pinned local model weights and check their SHA-256 (TECH_STACK.md §3.2).

    # on a Mac, into the repo's git-ignored weights/ folder:
    MODEL_WEIGHTS_DIR=weights python scripts/fetch_model_weights.py

    # on the server, into the folder the worker container mounts read-only:
    MODEL_WEIGHTS_DIR=/opt/serendeva/weights python scripts/fetch_model_weights.py

    # one model only (the image build bakes the small U2-Netp this way, never the large mounted models:
    # FashionCLIP 606 MB, BiRefNet 940 MB):
    python scripts/fetch_model_weights.py --only u2netp

A file already present with the right size and SHA-256 is kept. A download goes to ``<file>.part`` and
resumes from there after an interruption (slow links); it is moved into place only once its SHA-256
matches, so a broken download can never pass for the model. Prints model, file names and sizes only.

Exit code: 0 every file is in place and verified, 1 a download failed or did not match.
"""
from __future__ import annotations

import argparse
import sys
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))  # so `python scripts/fetch_model_weights.py` works from the repo root

from worker.adapters.birefnet.weights import BIREFNET_512  # noqa: E402
from worker.adapters.fashion_clip.weights import FASHION_CLIP  # noqa: E402
from worker.adapters.mediapipe.weights import POSE_LANDMARKER  # noqa: E402
from worker.adapters.u2netp.weights import U2NETP  # noqa: E402
from worker.config import Settings  # noqa: E402
from worker.utils.model_weights import ModelWeights, WeightsFile, matches  # noqa: E402

MODELS: tuple[ModelWeights, ...] = (FASHION_CLIP, POSE_LANDMARKER, U2NETP, BIREFNET_512)
_CHUNK = 1024 * 1024


class FetchError(Exception):
    """A file could not be downloaded or did not match its pin. The message names the file only."""


def fetch(file: WeightsFile, folder: Path, *, opener: Callable[..., Any] | None = None) -> str:
    """Make ``folder/file.name`` the pinned file. Returns "kept" or "downloaded"; raises FetchError."""
    opener = opener or urllib.request.urlopen
    target = folder / file.name
    if matches(target, file):
        return "kept"
    folder.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{file.name}.part")
    have = partial.stat().st_size if partial.exists() else 0
    if have > file.size:  # not a prefix of this file: start again
        partial.unlink()
        have = 0

    if have < file.size:
        headers = {"Range": f"bytes={have}-"} if have else {}
        try:
            with opener(urllib.request.Request(file.url, headers=headers), timeout=60) as response:
                if have and getattr(response, "status", 200) != 206:
                    have = 0  # the server ignored the range and sent the whole file
                with partial.open("ab" if have else "wb") as out:
                    while chunk := response.read(_CHUNK):
                        out.write(chunk)
        except OSError as error:  # URLError, timeouts and connection resets are all OSErrors
            raise FetchError(
                f"{file.name}: download interrupted ({type(error).__name__}); run again to resume"
            ) from None

    if not matches(partial, file):
        partial.unlink(missing_ok=True)
        raise FetchError(f"{file.name}: the downloaded file does not match its pinned SHA-256 (deleted)")
    partial.replace(target)
    return "downloaded"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download the pinned local model weights.")
    parser.add_argument("--only", choices=[model.model for model in MODELS], help="fetch just this model")
    arguments = parser.parse_args([] if argv is None else argv)  # never the caller's own sys.argv (tests)
    selected = [model for model in MODELS if arguments.only in (None, model.model)]

    weights_dir = Path(Settings().MODEL_WEIGHTS_DIR)
    print(f"Model weights folder: {weights_dir}\n")
    failed = False
    for model in selected:
        for file in model.files:
            try:
                outcome = fetch(file, model.folder(weights_dir))
            except FetchError as error:
                print(f"FAIL  {model.label}  {error}")
                failed = True
            else:
                print(f"OK    {model.label}  {file.name}  {file.size / 1e6:.1f} MB  ({outcome})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
