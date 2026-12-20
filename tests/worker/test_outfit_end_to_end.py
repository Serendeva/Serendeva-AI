"""outfit:recommend through the REAL wiring: dispatcher -> handler -> in-process FIM (mock scorer).

Offline: no Redis, no network. Complements test_dispatcher.py (stub handler) and
test_outfit_handler.py (stub recommender) by checking the pieces together.
"""
from __future__ import annotations

import copy
import json
import re
from datetime import UTC, datetime
from pathlib import Path

from shared.contracts import parse_result
from worker.dependencies.queue import get_outfit_recommender
from worker.jobs.dispatcher import JobDispatcher
from worker.jobs.handlers.outfit_recommend import OutfitRecommendHandler

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = json.loads((ROOT / "tests/contracts/fixtures/outfit_job.json").read_text())
NOW = datetime(2026, 11, 5, 10, 0, tzinfo=UTC)


def real_dispatcher() -> JobDispatcher:
    # The outfit handler with its real in-process recommender; the garment handler needs model weights.
    handlers = [OutfitRecommendHandler(get_outfit_recommender())]
    return JobDispatcher(handlers, worker_version="serendeva-ai@test", clock=lambda: NOW)


async def run(payload: dict) -> dict:
    return await real_dispatcher().process(
        job_name="outfit:recommend",
        job_id=payload["jobId"],
        data=payload,
        attempts_made=0,
        max_attempts=3,
    )


def with_third_garment(category: str) -> dict:
    payload = copy.deepcopy(FIXTURE)
    extra = copy.deepcopy(payload["data"]["garments"][0])
    extra.update(id="garment_demo_extra", category=category)
    payload["data"]["garments"].append(extra)
    return payload


async def test_real_wiring_returns_a_valid_completed_envelope() -> None:
    envelope = await run(copy.deepcopy(FIXTURE))
    parse_result(envelope, expected_job_id=FIXTURE["jobId"])  # raises if the platform would reject it
    assert envelope["status"] == "COMPLETED" and envelope["error"] is None
    [outfit] = envelope["result"]["outfits"][:1]
    assert {i["category"] for i in outfit["items"]} <= {"TOP", "BOTTOM"}


async def test_garment_with_an_unknown_category_is_ignored_not_retried() -> None:
    """A category outside the contract enum must not crash the job into three useless retries."""
    envelope = await run(with_third_garment("NOT_A_CATEGORY"))
    assert envelope["status"] == "COMPLETED"
    used = {i["garmentId"] for o in envelope["result"]["outfits"] for i in o["items"]}
    assert "garment_demo_extra" not in used


def test_worker_reaches_fim_only_through_the_fim_client_adapter() -> None:
    """Architecture rule: worker/* may import fim only inside adapters/fim_client/."""
    offenders = [
        str(p.relative_to(ROOT))
        for p in (ROOT / "worker").rglob("*.py")
        if "fim_client" not in p.parts
        and re.search(r"^\s*(from|import)\s+fim\b", p.read_text(), re.M)
    ]
    assert offenders == []
