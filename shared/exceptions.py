"""
shared/exceptions.py

Custom domain exceptions for Séréndeva.

Every specific error in this project inherits from SerendevaException.
This lets routes catch ALL custom errors with one except block,
while still letting genuinely unexpected Python errors (bugs, typos)
bubble up separately.

Usage in a usecase or adapter:

    from shared.exceptions import ImageDownloadError

    if not image_bytes:
        raise ImageDownloadError(f"Could not download image from {url}")

Usage in a route:

    from shared.exceptions import SerendevaException

    try:
        result = await usecase.execute(request)
    except SerendevaException as e:
        raise HTTPException(status_code=400, detail=str(e))

Usecases and adapters should ONLY raise exceptions defined here.
They should never raise FastAPI's HTTPException directly — that
would break the rule that usecases know nothing about HTTP.
Only routes/ are allowed to import HTTPException.
"""


class SerendevaException(Exception):
    """
    Base exception for all Séréndeva domain errors.

    Every custom exception below inherits from this — never from
    Python's built-in Exception directly. This is what lets routes
    catch every custom error with a single `except SerendevaException`.
    """
    pass


# ── Clothing detection errors ────────────────────────────────────────────────

class ImageDownloadError(SerendevaException):
    """Raised when an image cannot be downloaded from Cloudflare R2."""
    pass


class ClassificationFailedError(SerendevaException):
    """Raised when the AI classifier fails to process a clothing image."""
    pass


# ── Garment image errors ──────────────────────────────────────────────────────

class BackgroundRemovalError(SerendevaException):
    """Raised when a garment cannot be separated from its background (becomes BG_REMOVAL_FAILED)."""
    pass


# ── Outfit suggestion errors ──────────────────────────────────────────────────

class OutfitScoringError(SerendevaException):
    """Raised when the outfit scoring pipeline fails to produce a result."""
    pass


class EmptyWardrobeError(SerendevaException):
    """Raised when a user has no valid items to build an outfit from."""
    pass


# ── Body scan errors ──────────────────────────────────────────────────────────

class LandmarkDetectionError(SerendevaException):
    """Raised when MediaPipe fails to detect body landmarks in a photo."""
    pass


class BodyFittingError(SerendevaException):
    """Raised when SMPL-X fails to fit a body mesh to detected landmarks."""
    pass


class ReferenceObjectNotFoundError(SerendevaException):
    """Raised when the scale reference (A4 paper, credit card) is not visible in a body photo."""
    pass


# ── QR parsing errors ─────────────────────────────────────────────────────────

class InvalidQRDataError(SerendevaException):
    """Raised when QR code data cannot be parsed into a known format."""
    pass


# ── Storage errors ─────────────────────────────────────────────────────────────

class StorageUploadError(SerendevaException):
    """Raised when uploading a file (avatar, processed image) to Cloudflare R2 fails."""
    pass

# ── Configuration errors ──────────────────────────────────────────────────────

class ConfigurationError(SerendevaException):
    """Raised at startup when a required setting is missing. Names the setting, never its value."""
    pass


# ── Queue job failures ────────────────────────────────────────────────────────

class JobFailedError(SerendevaException):
    """
    A job failed in a way the platform should hear about with a specific code.

    `code` must be one of the contract's worker error codes (shared.contracts.WORKER_ERROR_CODES).
    `retryable=False` ends the job at once (retrying cannot help, e.g. no person in the photo).
    `message` is stored and shown in logs: never put user data, keys or measurements in it.
    """

    def __init__(self, code: str, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
