"""Outbound port — SMPL-X body mesh fitting step of /scan-body."""
from typing import Protocol


class BodyFitterPort(Protocol):
    async def fit(self, landmarks: dict) -> dict:
        """Returns {"avatar_mesh_url": ..., "measurements": {...}}"""
        ...
