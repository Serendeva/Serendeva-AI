"""Outbound port — SMPL-X body mesh fitting step of /scan-body.

LEGACY (pre-contract): returns untyped dicts; used only by ``worker/usecases/scan_body.py`` behind the DEBUG_ROUTES_ENABLED routes. Do not use it for a queue handler: for a job handler use ``body_mesh_builder.BodyMeshBuilderPort``.
"""
from typing import Protocol


class BodyFitterPort(Protocol):
    async def fit(self, landmarks: dict) -> dict:
        """Returns {"avatar_mesh_url": ..., "measurements": {...}}"""
        ...
