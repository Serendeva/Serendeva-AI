"""Outbound port — estimate body measurements from photos (`body:measure`, and the photo flow of
`avatar:generate`).

The output is exactly what the contract's ``BodyMeasureResult`` carries (eight measurements, a
confidence, an optional body type); how an adapter gets there (landmarks, calibration against the
reference object) is the adapter's business. Plain bytes in, plain values out: no keys, no URLs.
Photos never leave the container for this step (DATA_LIFECYCLE.md); deleting them is the handler's job.
"""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class BodyPhotos:
    front: bytes
    side: bytes | None  # body:measure always sends both; avatar:generate may send only the front photo


@dataclass(frozen=True)
class BodyMeasurements:
    """The contract's eight body measurements, in centimetres."""

    height_cm: float
    chest_cm: float
    waist_cm: float
    hips_cm: float
    shoulder_width_cm: float
    arm_length_cm: float
    inseam_cm: float
    neck_circ_cm: float


@dataclass(frozen=True)
class BodyMeasurementEstimate:
    measurements: BodyMeasurements
    confidence: float  # 0-1; a low value is still returned (the platform rejects scans below its floor)
    body_type: str | None


class BodyMeasurementEstimatorPort(Protocol):
    async def estimate(
        self,
        photos: BodyPhotos,
        *,
        reference_object: str,  # the contract's referenceObject: "A4_PAPER", "CREDIT_CARD" or "NONE"
        declared_height_cm: float | None,
    ) -> BodyMeasurementEstimate:
        """Measure the person in the photos.

        Raises LandmarkDetectionError when no person can be found, and ReferenceObjectNotFoundError when
        the named reference object is not visible. Both are permanent for these photos.
        """
        ...
