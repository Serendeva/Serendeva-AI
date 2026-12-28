"""Wires the `garment:process` handler: the object store, the two local models and the imaging helper.

The models are loaded here, once, when the consumer is built (TECH_STACK.md §3.2, rule 5), never per job. A
missing or different weights file stops the worker at that moment with a `ConfigurationError` that names the
model, so a worker that cannot classify never takes a garment job (the platform keeps it queued, and a
fake classification is never written into a real wardrobe).
"""
from __future__ import annotations

from shared.exceptions import ConfigurationError
from worker.adapters.birefnet.birefnet_background_remover import BiRefNetBackgroundRemover
from worker.adapters.fashion_clip.fashion_clip_classifier import FashionClipClassifier, FashionClipModel
from worker.adapters.pillow.pillow_imaging import PillowImaging
from worker.adapters.u2netp.u2netp_background_remover import U2NetpBackgroundRemover
from worker.config import settings
from worker.dependencies.object_store import get_object_store
from worker.jobs.garment_image import GarmentImagePipeline
from worker.jobs.handlers.garment_process import GarmentProcessHandler
from worker.ports.outbound.background_remover import BackgroundRemoverPort
from worker.ports.outbound.garment_classifier import GarmentClassifierPort
from worker.ports.outbound.garment_imaging import GarmentImagingPort


def get_background_remover() -> BackgroundRemoverPort:
    # Decision 0003: BiRefNet is the main remover; U²-Netp stays as the fallback for a box without the memory.
    if settings.BACKGROUND_REMOVER_ADAPTER == "birefnet":
        return BiRefNetBackgroundRemover.load(settings.MODEL_WEIGHTS_DIR)
    if settings.BACKGROUND_REMOVER_ADAPTER == "u2netp":
        return U2NetpBackgroundRemover.load(settings.MODEL_WEIGHTS_DIR)
    raise ConfigurationError("BACKGROUND_REMOVER_ADAPTER must be 'birefnet' or 'u2netp'")


def get_garment_classifier() -> GarmentClassifierPort:
    if settings.CLASSIFIER_ADAPTER != "fashionclip":
        # Only the local FashionCLIP adapter exists (no paid API); say so instead of quietly using it.
        raise ConfigurationError("CLASSIFIER_ADAPTER must be 'fashionclip': it is the only classifier adapter")
    return FashionClipClassifier(FashionClipModel.load(settings.MODEL_WEIGHTS_DIR))


def get_garment_imaging() -> GarmentImagingPort:
    return PillowImaging()


def get_garment_image_pipeline() -> GarmentImagePipeline:
    """Load the models once. `catalog:process` shares this object instead of loading a second copy."""
    return GarmentImagePipeline(get_background_remover(), get_garment_classifier(), get_garment_imaging())


def get_garment_process_handler(pipeline: GarmentImagePipeline | None = None) -> GarmentProcessHandler:
    return GarmentProcessHandler(get_object_store(), pipeline or get_garment_image_pipeline())
