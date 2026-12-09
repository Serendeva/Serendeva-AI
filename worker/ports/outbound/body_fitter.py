"""Outbound port — SMPL-X body mesh fitting step of /scan-body.

LEGACY (pre-contract): returns untyped dictionaries; used only by ``worker/usecases/scan_body.py`` behind the
DEBUG_ROUTES_ENABLED routes. Do not use it for a queue handler; use ``body_mesh_builder.BodyMeshBuilderPort``.
"""
from collections.abc import Mapping
from typing import Any, Protocol


class BodyFitterPort(Protocol):
    async def fit(self, landmarks: Mapping[str, Any]) -> dict[str, Any]:
        """Returns {"avatar_mesh_url": ..., "measurements": {...}}"""
        ...
