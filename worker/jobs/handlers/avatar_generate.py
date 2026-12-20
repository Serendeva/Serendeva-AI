"""`avatar:generate`: turn body measurements, or body photos, into the avatar's mesh and thumbnail.

Flow (HANDLER_GUIDE.md §5.3): [photos -> measurements] -> mesh -> thumbnail -> delete the photos and confirm it ->
write ``model.glb`` and then ``thumb.webp`` last -> return the keys.

* Everything is built and checked in memory before the first write, so a failed job leaves nothing half-made in R2.
* The body photos are read once, never leave the process, and are deleted before the final pair is written. The
  thumbnail is written last: the platform treats the pair as complete only when it exists.
* Output keys are fixed names inside the avatar's own folder, so a re-run overwrites with the same result
  (at-least-once delivery). Failure messages are fixed text: keys, ids and measurements never appear in them.
"""

from __future__ import annotations

import re

from pydantic import BaseModel

from shared.contracts import ParsedJob
from shared.contracts.generated import AvatarGenerateResult
from shared.exceptions import BodyFittingError, ImageDownloadError, JobFailedError, LandmarkDetectionError
from shared.logger import setup_logger
from worker.ports.outbound.avatar_thumbnail import AvatarThumbnailPort
from worker.ports.outbound.body_measurement_estimator import (
    BodyMeasurementEstimate,
    BodyMeasurementEstimatorPort,
    BodyPhotos,
)
from worker.ports.outbound.body_mesh_builder import BodyMeshBuilderPort
from worker.ports.outbound.object_store import ObjectStorePort

logger = setup_logger(__name__)

JOB_TYPE = "avatar:generate"
# Ids the platform generates (cuid or uuid). Anything else could walk a key out of the folder it belongs in.
_SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_GLB_TYPE = "model/gltf-binary"
_WEBP_TYPE = "image/webp"
_NO_REFERENCE_OBJECT = "NONE"  # avatar photos carry no A4 sheet or card; scale comes from the declared height


class AvatarGenerateHandler:
    job_type = JOB_TYPE

    def __init__(
        self,
        store: ObjectStorePort,
        estimator: BodyMeasurementEstimatorPort,
        builder: BodyMeshBuilderPort,
        thumbnailer: AvatarThumbnailPort,
    ) -> None:
        self._store = store
        self._estimator = estimator
        self._builder = builder
        self._thumbnailer = thumbnailer

    async def handle(self, job: ParsedJob) -> BaseModel:
        data = job.data
        user_id, job_id = job.envelope.user_id, job.envelope.job_id
        folder = self._output_folder(user_id, data.avatar_id)
        photo_keys = self._photo_keys(user_id, job_id, data.body_photo_keys)

        measurements = dict(data.measurements)
        if photo_keys:
            photos = await self._read_photos(photo_keys)
            measurements = await self._measure(photos, photo_keys, data.declared_height_cm, measurements)

        try:
            mesh = await self._builder.build(measurements, skin_tone=data.skin_tone)
            thumbnail = await self._thumbnailer.render(mesh.glb)
        except BodyFittingError:
            await self._delete_photos(photo_keys)  # the same photos would fail the same way: do not keep them
            raise

        await self._delete_photos(photo_keys)  # raises when a photo is still there: the retry deletes again
        mesh_key, thumbnail_key = f"{folder}/model.glb", f"{folder}/thumb.webp"
        await self._store.put_bytes(mesh_key, mesh.glb, _GLB_TYPE)
        await self._store.put_bytes(thumbnail_key, thumbnail, _WEBP_TYPE)  # last: the commit point
        logger.info("avatar:generate done (%s)", "from photos" if photo_keys else "from measurements")
        return AvatarGenerateResult.model_validate(
            {
                "meshKey": mesh_key,
                "thumbnailKey": thumbnail_key,
                "polyCount": mesh.poly_count,
                "fileSizeBytes": len(mesh.glb),
                "photosDeleted": True,  # no photo is left, or none was given
            }
        )

    # ── inputs ────────────────────────────────────────────────────────────────

    @staticmethod
    def _output_folder(user_id: str | None, avatar_id: str) -> str:
        if not (user_id and _SAFE_ID.fullmatch(user_id) and _SAFE_ID.fullmatch(avatar_id)):
            raise JobFailedError("INPUT_ASSET_MISSING", "The avatar's folder could not be worked out", retryable=False)
        return f"users/{user_id}/avatar/{avatar_id}"

    @staticmethod
    def _photo_keys(user_id: str | None, job_id: str | None, keys: list[str] | None) -> list[str]:
        """The photo keys, each checked to be inside this job's own folder (and nothing else is ever deleted)."""
        if not keys:
            return []
        if not (user_id and job_id and _SAFE_ID.fullmatch(user_id) and _SAFE_ID.fullmatch(job_id)):
            raise JobFailedError("INPUT_ASSET_MISSING", "The photos' folder could not be worked out", retryable=False)
        folder = f"tmp/body-photos/{user_id}/{job_id}/"
        for key in keys:
            name = key[len(folder) :]
            if not key.startswith(folder) or not name or "/" in name or ".." in name:
                raise JobFailedError("INPUT_ASSET_MISSING", "A body photo is not in this job's folder", retryable=False)
        return list(dict.fromkeys(keys))

    async def _read_photos(self, keys: list[str]) -> list[bytes]:
        try:
            return [await self._store.get_bytes(key) for key in keys]
        except ImageDownloadError:  # a photo is missing: the job cannot succeed, so remove the others
            await self._delete_photos(keys)
            raise  # -> INPUT_ASSET_MISSING

    # ── measuring ─────────────────────────────────────────────────────────────

    async def _measure(
        self,
        photos: list[bytes],
        photo_keys: list[str],
        declared_height_cm: float | None,
        given: dict[str, float],
    ) -> dict[str, float]:
        """Measurements from the photos, with whatever the user typed taking precedence over the estimate."""
        try:
            estimate = await self._estimator.estimate(
                BodyPhotos(front=photos[0], side=photos[1] if len(photos) > 1 else None),
                reference_object=_NO_REFERENCE_OBJECT,
                declared_height_cm=declared_height_cm or given.get("heightCm"),
            )
        except LandmarkDetectionError:
            await self._delete_photos(photo_keys)  # no person in them: they are of no further use
            raise
        return {**_contract_names(estimate), **given}

    # ── the photos' deletion ──────────────────────────────────────────────────

    async def _delete_photos(self, keys: list[str]) -> None:
        """Delete every photo and confirm each is gone. A photo that is still there raises, so the job is retried."""
        for key in keys:
            await self._store.delete(key)
        for key in keys:
            try:
                await self._store.get_bytes(key)
            except ImageDownloadError:
                continue
            raise RuntimeError("A body photo is still stored after its deletion")


def _contract_names(estimate: BodyMeasurementEstimate) -> dict[str, float]:
    m = estimate.measurements
    return {
        "heightCm": m.height_cm,
        "chestCm": m.chest_cm,
        "waistCm": m.waist_cm,
        "hipsCm": m.hips_cm,
        "shoulderWidthCm": m.shoulder_width_cm,
        "armLengthCm": m.arm_length_cm,
        "inseamCm": m.inseam_cm,
        "neckCircCm": m.neck_circ_cm,
    }
