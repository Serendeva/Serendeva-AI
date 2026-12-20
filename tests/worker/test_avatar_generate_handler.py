"""avatar:generate with a fake store and fake adapters, driven through the real dispatcher (offline, no model).

The dispatcher is the real one, so the codes asserted here are exactly what the platform would read. What is pinned:
the order of work (photos deleted before the final pair is written, the thumbnail last), that body photos never survive
a finished job, a failed one or a retry, and that a key outside the job's own folders is never read, written or deleted.
"""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from shared.contracts import parse_result
from shared.exceptions import BodyFittingError, ImageDownloadError, LandmarkDetectionError
from worker.adapters.mannequin.mannequin_mesh_builder import MannequinMeshBuilder
from worker.adapters.mannequin.thumbnail_renderer import MannequinThumbnailRenderer
from worker.jobs.dispatcher import JobDispatcher
from worker.jobs.errors import RetryableJobError
from worker.jobs.handlers.avatar_generate import AvatarGenerateHandler
from worker.ports.outbound.body_measurement_estimator import BodyMeasurementEstimate, BodyMeasurements, BodyPhotos
from worker.ports.outbound.body_mesh_builder import BodyMesh

FIXTURES = Path(__file__).parents[1] / "contracts/fixtures"
PHOTO_JOB = json.loads((FIXTURES / "avatar_generate_job.json").read_text())
MEASURED_JOB = json.loads((FIXTURES / "avatar_generate_measurements_job.json").read_text())
NOW = datetime(2026, 12, 21, 10, 0, tzinfo=UTC)
FOLDER = "users/user_demo/avatar/avatar_demo"
FRONT, SIDE = PHOTO_JOB["data"]["bodyPhotoKeys"]
GLB, THUMB = b"glTF-bytes", b"webp-bytes"
ESTIMATE = BodyMeasurementEstimate(BodyMeasurements(170.0, 93.0, 79.0, 96.0, 39.0, 56.0, 78.0, 36.0), 0.5, None)


class Store:
    def __init__(
        self, objects: dict[str, bytes] | None = None, *, fail_delete: bool = False, keep_deleted: bool = False
    ) -> None:
        self.objects = {FRONT: b"front-photo", SIDE: b"side-photo"} if objects is None else dict(objects)
        self.fail_delete, self.keep_deleted = fail_delete, keep_deleted
        self.log: list[tuple[str, str]] = []  # ("get" | "put" | "delete", key), in order

    async def get_bytes(self, key: str) -> bytes:
        self.log.append(("get", key))
        if key not in self.objects:
            raise ImageDownloadError("not found")
        return self.objects[key]

    async def put_bytes(self, key: str, body: bytes, content_type: str) -> None:
        self.log.append(("put", key))
        self.objects[key] = body

    async def delete(self, key: str) -> None:
        self.log.append(("delete", key))
        if self.fail_delete:
            raise OSError("storage unavailable")
        if not self.keep_deleted:
            self.objects.pop(key, None)

    def kinds(self, kind: str) -> list[str]:
        return [key for k, key in self.log if k == kind]


class Estimator:
    def __init__(self, outcome: BodyMeasurementEstimate | Exception = ESTIMATE) -> None:
        self.outcome, self.calls = outcome, []

    async def estimate(
        self, photos: BodyPhotos, *, reference_object: str, declared_height_cm: float | None
    ) -> BodyMeasurementEstimate:
        self.calls.append((photos, reference_object, declared_height_cm))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class Builder:
    def __init__(self, outcome: object = None) -> None:
        self.outcome, self.calls = outcome, []

    async def build(self, measurements: dict[str, float], *, skin_tone: str | None) -> BodyMesh:
        self.calls.append((dict(measurements), skin_tone))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return BodyMesh(glb=GLB, poly_count=4321)


class Thumbnailer:
    async def render(self, glb: bytes) -> bytes:
        assert glb == GLB  # the picture is of the mesh that will be stored
        return THUMB


def build(store=None, estimator=None, builder=None):  # noqa: ANN001, ANN201
    store, estimator, builder = store or Store(), estimator or Estimator(), builder or Builder()
    handler = AvatarGenerateHandler(store, estimator, builder, Thumbnailer())
    return JobDispatcher([handler], worker_version="serendeva-ai@test", clock=lambda: NOW), store, estimator, builder


async def run(dispatcher: JobDispatcher, payload: dict | None = None, *, attempts_made: int = 0) -> dict:
    payload = PHOTO_JOB if payload is None else payload
    return await dispatcher.process(
        job_name="avatar:generate", job_id=payload["jobId"], data=payload, attempts_made=attempts_made, max_attempts=3
    )


def with_data(job: dict, **changes: object) -> dict:
    out = copy.deepcopy(job)
    out["data"].update(changes)
    return out


# ── the measurements flow ────────────────────────────────────────────────────


async def test_measurements_become_an_avatar_in_the_users_folder_with_no_photo_involved() -> None:
    dispatcher, store, estimator, builder = build(store=Store({}))
    envelope = await run(dispatcher, MEASURED_JOB)
    parse_result(envelope, expected_job_id=MEASURED_JOB["jobId"])  # the platform's own validation
    assert envelope["status"] == "COMPLETED" and envelope["entityId"] == "avatar_demo"
    assert envelope["result"] == {
        "meshKey": f"{FOLDER}/model.glb",
        "thumbnailKey": f"{FOLDER}/thumb.webp",
        "polyCount": 4321,
        "fileSizeBytes": len(GLB),
        "photosDeleted": True,
    }
    assert store.objects == {f"{FOLDER}/model.glb": GLB, f"{FOLDER}/thumb.webp": THUMB}
    assert estimator.calls == [] and builder.calls == [(MEASURED_JOB["data"]["measurements"], None)]
    assert [k for k, _ in store.log] == ["put", "put"]


async def test_the_final_pair_is_written_model_first_and_thumbnail_last() -> None:
    _, store, *_ = build(store=Store({}))
    dispatcher, store, *_ = build(store=store)
    await run(dispatcher, MEASURED_JOB)
    assert store.kinds("put") == [f"{FOLDER}/model.glb", f"{FOLDER}/thumb.webp"]


# ── the photo flow ───────────────────────────────────────────────────────────


async def test_photos_are_measured_then_deleted_before_anything_final_is_written() -> None:
    dispatcher, store, estimator, builder = build()
    envelope = await run(dispatcher)
    assert envelope["status"] == "COMPLETED" and envelope["result"]["photosDeleted"] is True
    photos, reference, declared = estimator.calls[0]
    assert (photos.front, photos.side, reference, declared) == (b"front-photo", b"side-photo", "NONE", 170.0)
    assert not (set(store.objects) & {FRONT, SIDE})  # no body photo is left
    order = [(k, key) for k, key in store.log if k in ("put", "delete")]
    assert order == [
        ("delete", FRONT),
        ("delete", SIDE),
        ("put", f"{FOLDER}/model.glb"),
        ("put", f"{FOLDER}/thumb.webp"),
    ]
    assert builder.calls[0][0]["shoulderWidthCm"] == 39.0 and builder.calls[0][1] == "#8D5524"


async def test_what_the_user_typed_wins_over_the_estimate() -> None:
    dispatcher, _, _, builder = build()
    await run(dispatcher, with_data(PHOTO_JOB, measurements={"waistCm": 90.5}))
    assert builder.calls[0][0]["waistCm"] == 90.5 and builder.calls[0][0]["chestCm"] == 93.0


async def test_a_single_front_photo_is_enough() -> None:
    dispatcher, store, estimator, _ = build(store=Store({FRONT: b"front-photo"}))
    envelope = await run(dispatcher, with_data(PHOTO_JOB, bodyPhotoKeys=[FRONT]))
    assert envelope["status"] == "COMPLETED" and estimator.calls[0][0].side is None and FRONT not in store.objects


async def test_no_person_in_the_photos_ends_coded_and_deletes_the_photos_first() -> None:
    dispatcher, store, *_ = build(estimator=Estimator(LandmarkDetectionError("nobody")))
    envelope = await run(dispatcher)
    assert envelope["status"] == "FAILED" and envelope["error"] == {
        "code": "LANDMARKS_NOT_FOUND",
        "message": "No body landmarks were found",
        "retryable": False,
    }
    assert not (set(store.objects) & {FRONT, SIDE}) and store.kinds("put") == []


async def test_a_mesh_failure_ends_coded_deletes_the_photos_and_writes_nothing() -> None:
    dispatcher, store, *_ = build(builder=Builder(BodyFittingError("bad")))
    envelope = await run(dispatcher)
    assert envelope["error"]["code"] == "MESH_GENERATION_FAILED"
    assert not (set(store.objects) & {FRONT, SIDE}) and store.kinds("put") == []


async def test_a_missing_photo_ends_coded_and_removes_the_other_one() -> None:
    dispatcher, store, *_ = build(store=Store({FRONT: b"front-photo"}))  # the side photo is gone
    envelope = await run(dispatcher)
    assert (
        envelope["error"]["code"] == "INPUT_ASSET_MISSING" and FRONT not in store.objects and store.kinds("put") == []
    )


# ── the photos must really be gone ───────────────────────────────────────────


async def test_when_the_delete_fails_the_job_is_retried_and_nothing_final_is_written() -> None:
    dispatcher, store, *_ = build(store=Store(fail_delete=True))
    with pytest.raises(RetryableJobError):
        await run(dispatcher, attempts_made=0)
    assert store.kinds("put") == []  # photosDeleted can never be true on this path: there is no result at all


async def test_a_photo_that_is_still_there_after_its_delete_is_not_reported_deleted() -> None:
    dispatcher, store, *_ = build(store=Store(keep_deleted=True))  # a delete that says yes and does nothing
    with pytest.raises(RetryableJobError):
        await run(dispatcher)
    assert store.kinds("put") == []


async def test_a_retry_after_a_failed_delete_succeeds_when_the_delete_works() -> None:
    store = Store(fail_delete=True)
    dispatcher, *_ = build(store=store)
    with pytest.raises(RetryableJobError):
        await run(dispatcher)
    store.fail_delete = False
    envelope = await run(dispatcher, attempts_made=1)
    assert envelope["status"] == "COMPLETED" and not (set(store.objects) & {FRONT, SIDE})


# ── keys are never trusted ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    "keys",
    [
        ["tmp/body-photos/user_other/job_demo_avatar_001/front.jpg"],  # someone else's folder
        ["tmp/body-photos/user_demo/job_other/front.jpg"],  # another job's folder
        ["users/user_demo/avatar/avatar_demo/model.glb"],  # a final asset, not a photo
        ["tmp/body-photos/user_demo/job_demo_avatar_001/../../x.jpg"],
        ["tmp/body-photos/user_demo/job_demo_avatar_001/sub/front.jpg"],
        ["tmp/body-photos/user_demo/job_demo_avatar_001/"],
    ],
)
async def test_a_photo_key_outside_this_jobs_folder_is_refused_and_nothing_is_touched(keys: list[str]) -> None:
    store = Store({**{key: b"x" for key in keys}, FRONT: b"front-photo"})
    dispatcher, *_ = build(store=store)
    envelope = await run(dispatcher, with_data(PHOTO_JOB, bodyPhotoKeys=keys))
    assert envelope["error"]["code"] == "INPUT_ASSET_MISSING" and store.log == []


@pytest.mark.parametrize("avatar_id", ["../other", "a/b", "", "x" * 200, "a b"])
async def test_an_avatar_id_that_could_leave_its_folder_is_refused(avatar_id: str) -> None:
    dispatcher, store, *_ = build(store=Store({}))
    envelope = await run(dispatcher, with_data(MEASURED_JOB, avatarId=avatar_id))
    assert envelope["status"] == "FAILED" and store.log == []


async def test_a_rerun_writes_the_same_keys_with_the_same_content() -> None:
    dispatcher, store, *_ = build(store=Store({}))
    first, second = await run(dispatcher, MEASURED_JOB), await run(dispatcher, MEASURED_JOB)
    assert first["result"] == second["result"] and len(store.objects) == 2


# ── the real mesh builder and renderer behind the same handler ──────────────


async def test_with_the_real_mannequin_the_result_is_a_real_glb_and_webp() -> None:
    store = Store({})
    dispatcher = JobDispatcher(
        [AvatarGenerateHandler(store, Estimator(), MannequinMeshBuilder(), MannequinThumbnailRenderer())],
        worker_version="serendeva-ai@test",
        clock=lambda: NOW,
    )
    envelope = await run(dispatcher, MEASURED_JOB)
    parse_result(envelope, expected_job_id=MEASURED_JOB["jobId"])
    glb, thumb = store.objects[f"{FOLDER}/model.glb"], store.objects[f"{FOLDER}/thumb.webp"]
    assert glb[:4] == b"glTF" and thumb[:4] == b"RIFF" and thumb[8:12] == b"WEBP"
    assert envelope["result"]["fileSizeBytes"] == len(glb) and envelope["result"]["polyCount"] > 2_000
