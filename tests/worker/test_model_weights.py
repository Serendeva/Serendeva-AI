"""Pinned model files: the startup check and the download script. Offline (the network is faked)."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import re
from pathlib import Path

import pytest

from shared.exceptions import ConfigurationError
from worker.adapters.fashion_clip.weights import FASHION_CLIP
from worker.utils.model_weights import ModelWeights, WeightsFile, verify

ROOT = Path(__file__).resolve().parents[2]
CONTENT = b"pretend model bytes " * 1000


def pinned(content: bytes = CONTENT, name: str = "model.onnx") -> WeightsFile:
    return WeightsFile(name, "https://example.invalid/model.onnx", hashlib.sha256(content).hexdigest(), len(content))


def weights(*files: WeightsFile) -> ModelWeights:
    return ModelWeights("demo-model", "abc1234", "MIT", files)


# ── verify ───────────────────────────────────────────────────────────────────

def test_verify_returns_the_version_folder_when_every_file_matches(tmp_path: Path) -> None:
    model = weights(pinned())
    folder = model.folder(tmp_path)
    folder.mkdir(parents=True)
    (folder / "model.onnx").write_bytes(CONTENT)
    assert verify(model, tmp_path) == tmp_path / "demo-model" / "abc1234"


def test_a_missing_file_names_the_model_the_file_and_the_fix_but_not_the_path(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError) as error:
        verify(weights(pinned()), tmp_path)
    message = str(error.value)
    assert "demo-model@abc1234: model.onnx is missing" in message and "fetch_model_weights.py" in message
    assert str(tmp_path) not in message


@pytest.mark.parametrize("on_disk", [CONTENT[:-1], CONTENT[:-1] + b"X"], ids=["truncated", "swapped"])
def test_a_truncated_or_changed_file_is_refused(tmp_path: Path, on_disk: bytes) -> None:
    model = weights(pinned())
    model.folder(tmp_path).mkdir(parents=True)
    (model.folder(tmp_path) / "model.onnx").write_bytes(on_disk)
    with pytest.raises(ConfigurationError, match="does not match its pinned SHA-256"):
        verify(model, tmp_path)


def test_fashion_clip_is_pinned_to_a_commit_and_to_its_published_hash() -> None:
    assert FASHION_CLIP.label == "fashion-clip@7e3ba62"
    assert [f.name for f in FASHION_CLIP.files] == ["model.onnx", "tokenizer.json", "preprocessor_config.json"]
    for file in FASHION_CLIP.files:
        assert re.search(r"/resolve/[0-9a-f]{40}/onnx/", file.url), file.url  # never a branch like main
        assert re.fullmatch(r"[0-9a-f]{64}", file.sha256) and file.size > 0
    # Hugging Face's own SHA-256 for model.onnx at that revision
    assert FASHION_CLIP.files[0].sha256 == "dc4c724479e49d1da9598969125353113a341bd4fd5a1dbc7d528d3f1545bba9"


# ── the download script ─────────────────────────────────────────────────────

def load_script():  # noqa: ANN201
    spec = importlib.util.spec_from_file_location("fetch_model_weights", ROOT / "scripts/fetch_model_weights.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


class Response(io.BytesIO):
    def __init__(self, body: bytes, status: int = 200) -> None:
        super().__init__(body)
        self.status = status


class Server:
    """Serves CONTENT, honouring Range unless told not to; records what was asked."""

    def __init__(self, body: bytes = CONTENT, *, honour_range: bool = True, fail: bool = False) -> None:
        self.body, self.honour_range, self.fail, self.requests = body, honour_range, fail, []

    def __call__(self, request, timeout: float) -> Response:  # noqa: ANN001
        self.requests.append(request.get_header("Range"))
        if self.fail:
            raise TimeoutError("timed out")
        wanted = request.get_header("Range")
        if wanted and self.honour_range:
            start = int(wanted.removeprefix("bytes=").removesuffix("-"))
            return Response(self.body[start:], status=206)
        return Response(self.body)


def test_a_fresh_download_is_verified_and_moved_into_place(tmp_path: Path) -> None:
    script, server = load_script(), Server()
    assert script.fetch(pinned(), tmp_path, opener=server) == "downloaded"
    assert (tmp_path / "model.onnx").read_bytes() == CONTENT and not (tmp_path / "model.onnx.part").exists()
    assert server.requests == [None]


def test_a_verified_file_is_kept_without_any_network(tmp_path: Path) -> None:
    (tmp_path / "model.onnx").write_bytes(CONTENT)
    server = Server()
    assert load_script().fetch(pinned(), tmp_path, opener=server) == "kept"
    assert server.requests == []


def test_an_interrupted_download_resumes_from_where_it_stopped(tmp_path: Path) -> None:
    (tmp_path / "model.onnx.part").write_bytes(CONTENT[:5000])
    server = Server()
    assert load_script().fetch(pinned(), tmp_path, opener=server) == "downloaded"
    assert server.requests == ["bytes=5000-"]
    assert (tmp_path / "model.onnx").read_bytes() == CONTENT


def test_a_server_that_ignores_the_range_gives_a_clean_restart(tmp_path: Path) -> None:
    (tmp_path / "model.onnx.part").write_bytes(CONTENT[:5000])
    assert load_script().fetch(pinned(), tmp_path, opener=Server(honour_range=False)) == "downloaded"
    assert (tmp_path / "model.onnx").read_bytes() == CONTENT  # not the first 5000 bytes twice


def test_a_download_that_does_not_match_is_deleted_and_never_becomes_the_model(tmp_path: Path) -> None:
    script = load_script()
    with pytest.raises(script.FetchError, match="does not match its pinned SHA-256"):
        script.fetch(pinned(), tmp_path, opener=Server(body=b"something else entirely"))
    assert list(tmp_path.iterdir()) == []


def test_a_network_failure_keeps_the_partial_file_for_the_next_run(tmp_path: Path) -> None:
    (tmp_path / "model.onnx.part").write_bytes(CONTENT[:5000])
    script = load_script()
    with pytest.raises(script.FetchError, match="run again to resume"):
        script.fetch(pinned(), tmp_path, opener=Server(fail=True))
    assert (tmp_path / "model.onnx.part").stat().st_size == 5000 and not (tmp_path / "model.onnx").exists()


def test_the_script_reports_each_file_and_exits_1_on_a_failure(tmp_path: Path, monkeypatch, capsys) -> None:  # noqa: ANN001
    script = load_script()
    monkeypatch.setenv("MODEL_WEIGHTS_DIR", str(tmp_path))
    monkeypatch.setattr(script, "MODELS", (weights(pinned()),))
    monkeypatch.setattr(script.urllib.request, "urlopen", Server())
    assert script.main() == 0
    assert "OK    demo-model@abc1234  model.onnx" in capsys.readouterr().out
    monkeypatch.setattr(script, "MODELS", (weights(pinned(name="other.onnx")),))
    monkeypatch.setattr(script.urllib.request, "urlopen", Server(fail=True))
    assert script.main() == 1
    assert "FAIL  demo-model@abc1234  other.onnx: download interrupted" in capsys.readouterr().out
