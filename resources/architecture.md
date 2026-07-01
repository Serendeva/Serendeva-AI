SERÉNDEVA AI SERVER — ARCHITECTURE DECISION RECORD
====================================================

PROJECT CONTEXT
---------------
Séréndeva is an AI-powered personal fashion designer platform.
This document describes the architecture of the Python AI server
(serendeva-ai) only. This server is internal — only the NestJS
backend calls it. The mobile app never talks to this server directly.

Framework: FastAPI + Python 3.11, running on port 8000.
Hosting: AWS EC2 (Phase 1), separate GPU server (Phase 3).


CHOSEN ARCHITECTURE
-------------------
Clean Architecture (Hexagonal / Ports and Adapters)
combined with AI-specific patterns from Netflix, Spotify, Uber,
and Google Vision API.

This was chosen over:
- Simple layered architecture (not swappable enough for AI phases)
- Domain Driven Design (too heavy for a 5-person team)
- Event Driven Architecture (only used partially for async jobs)
- Functional Core pattern (unfamiliar paradigm, not worth the shift)


THE ONE RULE
------------
Dependency direction always points inward. Each layer imports only
from the layer directly below it through abstract contracts.
Never import a concrete implementation from above.

  routes        → usecases        (allowed)
  routes        → dependencies/   (allowed — gets injected usecases)
  routes        → exceptions.py   (allowed — catches, converts to HTTP)
  usecases      → ports           (allowed)
  usecases      → exceptions.py   (allowed — raises domain errors)
  adapters      → ports           (allowed — implements them)
  adapters      → exceptions.py   (allowed — raises domain errors)
  dependencies/ → adapters        (allowed — wires adapters into usecases)
  anything      → logger.py       (allowed — no dependencies, used everywhere)

  routes        → adapters        (FORBIDDEN — skips layers)
  usecases      → adapters        (FORBIDDEN — breaks swappability)

If a usecase imports an adapter, the architecture is broken.
Wiring happens in dependencies/ only — not scattered across routes.


FOLDER STRUCTURE
----------------
serendeva-ai/
├── app/
│   ├── main.py                     # creates FastAPI app, mounts routers
│   ├── config.py                   # env vars + which adapter per env
│   ├── exceptions.py                # domain error types — raised by usecases/adapters
│   ├── logger.py                    # centralised logging setup — used everywhere
│   │
│   ├── dependencies/                # FastAPI Depends() — wires adapters into usecases
│   │   ├── __init__.py
│   │   ├── clothing.py             # get_detect_clothing_usecase()
│   │   ├── outfit.py               # get_suggest_outfit_usecase()
│   │   ├── body_scan.py            # get_scan_body_usecase()
│   │   └── qr.py                   # get_parse_qr_usecase()
│   │
│   ├── schemas/                    # pydantic request/response models
│   │   ├── __init__.py
│   │   ├── clothing.py             # ClothingDetectRequest/Response
│   │   ├── outfit.py               # OutfitSuggestRequest/Response
│   │   ├── body_scan.py            # BodyScanRequest/Response
│   │   └── qr.py                   # QRParseRequest/Response
│   │
│   ├── routes/                     # inbound adapters — HTTP only
│   │   ├── __init__.py
│   │   ├── clothing.py             # POST /detect-clothing
│   │   ├── outfit.py               # POST /suggest-outfit
│   │   ├── body_scan.py            # POST /scan-body
│   │   └── qr.py                   # POST /parse-qr
│   │
│   ├── usecases/                   # business logic core
│   │   ├── __init__.py             # pure Python — zero framework imports
│   │   ├── detect_clothing.py      # orchestrates clothing detection steps
│   │   ├── suggest_outfit.py       # candidate filter + weighted scorer
│   │   └── scan_body.py            # pose → mesh → measurements → S3
│   │
│   ├── ports/                      # abstract boundary — interfaces only
│   │   └── outbound/
│   │       ├── __init__.py
│   │       ├── clothing_classifier.py  # classify(image) → dict
│   │       ├── outfit_scorer.py        # score(combo) → float
│   │       ├── image_storage.py        # upload(file) → url
│   │       └── body_fitter.py          # fit(landmarks) → mesh
│   │
│   ├── adapters/                   # concrete implementations
│   │   ├── claude/
│   │   │   └── claude_classifier.py    # Phase 1 — Claude Vision API
│   │   ├── fashionclip/
│   │   │   └── fashionclip_classifier.py # Phase 2 — HuggingFace
│   │   ├── aws/
│   │   │   └── s3_storage.py           # AWS S3 uploads
│   │   ├── mediapipe/
│   │   │   └── mediapipe_adapter.py    # pose landmark extraction
│   │   ├── smplx/
│   │   │   └── smplx_adapter.py        # body mesh fitting
│   │   └── mock/                       # testing only
│   │       ├── mock_classifier.py      # returns hardcoded result
│   │       ├── mock_storage.py         # saves to local disk
│   │       └── mock_body_fitter.py     # returns dummy measurements
│   │
│   ├── workers/                    # Celery async background jobs
│   │   ├── __init__.py
│   │   └── body_scan_worker.py     # picks job from Redis, runs usecase
│   │
│   └── utils/                      # pure helpers — no layer dependencies
│       ├── __init__.py
│       ├── colour_utils.py         # HSV harmony, K-Means helpers
│       └── mesh_utils.py           # Draco compression, .glb export
│
├── models/                         # gitignored binary model files
│   └── smplx/
│       └── SMPLX_NEUTRAL.npz
│
├── tests/
│   ├── conftest.py                 # injects mock adapters for all tests
│   ├── test_clothing.py
│   ├── test_outfit.py
│   └── test_body_scan.py
│
├── tmp/                            # gitignored temp processing files
├── requirements.txt
├── requirements-ai.txt
├── Dockerfile
├── .env.example
└── .gitignore


FOUR ENDPOINTS
--------------
POST /detect-clothing    sync    2-4 seconds
POST /suggest-outfit     sync    0.5-1 second
POST /scan-body          async   10-15 seconds via Celery + Redis callback
POST /parse-qr           sync    instant


AI PATTERNS APPLIED INSIDE USECASES
-------------------------------------
1. Netflix — two-stage filtering
   Applied in: suggest_outfit.py
   First filter the wardrobe to valid combinations for the event.
   Then score only those candidates. Never score everything blindly.

2. Spotify — weighted ensemble scoring
   Applied in: suggest_outfit.py
   Multiple independent signals combined with weights:
     colour_harmony_score    × 0.30
     skin_tone_score         × 0.20
     body_shape_score        × 0.20
     formality_match_score   × 0.20
     repeat_penalty          × 0.10
   No single signal is trusted alone.

3. Uber — business rules layer
   Applied in: suggest_outfit.py, detect_clothing.py
   Model output always passes through a rules layer before returning.
   Examples: cap confidence at 0.99, enforce outfit diversity,
   remove items inappropriate for the event type.
   Business rules live in the usecase, never in the model.

4. Google Vision — model isolation
   Applied everywhere via ports/outbound/
   Models receive bytes, return dicts. They know nothing about
   HTTP, business rules, or schemas. Ports enforce this boundary.


THREE AI PHASES
---------------
Phase 1 (now):
  Classifier  → ClaudeClassifierAdapter   (Claude Vision API)
  Scorer      → rule-based formula in usecase
  Storage     → S3StorageAdapter
  Body fitter → MediaPipeAdapter + SMPLXAdapter

Phase 2 (months 3-6):
  Classifier  → FashionCLIPAdapter        (HuggingFace, free)
  Scorer      → PolyvoreScorerAdapter     (GNN model, free)
  Everything else unchanged.
  Switch = change two lines in config.py.

Phase 3 (month 8+):
  Classifier  → CustomModelAdapter        (fine-tuned on real user data)
  Scorer      → CustomScorerAdapter
  ML training moves to separate repo: serendeva-ml/
  serendeva-ai loads model artifacts from the registry.
  Switch = change two lines in config.py.


DEPENDENCY INJECTION
--------------------
Adapters are injected into usecases inside dependencies/ only.
No usecase ever instantiates an adapter directly.
No route ever instantiates a usecase directly — it receives one
via FastAPI's Depends().

Example — app/dependencies/clothing.py:
  def get_detect_clothing_usecase() -> DetectClothingUseCase:
      classifier = ClaudeClassifierAdapter()      # Phase 1
      storage = S3StorageAdapter()
      return DetectClothingUseCase(classifier, storage)

Example — app/routes/clothing.py:
  @router.post("/detect-clothing")
  async def detect_clothing(
      request: ClothingDetectRequest,
      usecase: DetectClothingUseCase = Depends(get_detect_clothing_usecase),
  ):
      return await usecase.execute(request)

To switch phases — change one function in dependencies/clothing.py:
  def get_detect_clothing_usecase() -> DetectClothingUseCase:
      classifier = FashionCLIPAdapter()           # Phase 2 — one line change
      storage = S3StorageAdapter()
      return DetectClothingUseCase(classifier, storage)

Routes never change. Usecases never change. Only the dependency
function changes which adapter gets injected.


TESTING STRATEGY
----------------
All tests use mock adapters injected via conftest.py.
No test ever calls Claude API, S3, or any external service.
Tests run offline, instantly, with no API keys needed.

  conftest.py injects:
    classifier = MockClassifierAdapter()
    storage    = MockStorageAdapter()
    body_fitter = MockBodyFitterAdapter()


ERROR HANDLING
--------------
Domain errors are defined once in exceptions.py and raised by
usecases/ and adapters/. Routes are the only layer that knows
about HTTP — they catch domain exceptions and convert them to
the correct HTTPException status code.

  usecases/adapters raise:
    ImageDownloadError, ClassificationFailedError,
    InvalidQRDataError, OutfitScoringError, etc.

  routes/ catch and convert:
    ImageDownloadError       → HTTPException(400)
    ClassificationFailedError → HTTPException(502)
    InvalidQRDataError       → HTTPException(422)

Usecases never import FastAPI or raise HTTPException directly —
that would break the "pure Python, no framework" rule for usecases/.


LOGGING
-------
logger.py provides one setup_logger(name) function used across
the entire project — routes, usecases, adapters, workers.

This is especially critical for workers/body_scan_worker.py since
it runs in the background with no HTTP request to inspect. Logs
are the only way to debug what happened during the 10-15 second
async pipeline.

  from app.logger import setup_logger
  logger = setup_logger(__name__)
  logger.info("Starting body scan for job_id=...")


WHAT NEVER CHANGES
------------------
These files are written once and never touched when AI models change:
  - schemas/         (data contracts)
  - routes/          (HTTP layer)
  - usecases/        (business logic)
  - ports/outbound/  (abstract boundary)
  - utils/           (pure helpers)
  - exceptions.py    (domain error types)
  - logger.py        (logging setup)

When switching from Phase 1 to Phase 2:
  ADD one new adapter file.
  CHANGE one function in dependencies/.
  TOUCH nothing else.


BUILD ORDER
-----------
1. requirements.txt + requirements-ai.txt  — dependencies installable
2. .gitignore                              — protect repo before first commit
3. folder structure + __init__.py files    — modules importable
4. config.py                               — env vars load, server can start
5. logger.py                               — needed by everything from here on
6. exceptions.py                           — needed by usecases and adapters
7. ports/outbound/                         — define contracts, nothing depends on them
8. adapters/mock/                          — build mock adapters, everything testable
9. schemas/                                — define request/response shapes
10. usecases/                              — business logic against the ports
11. dependencies/                          — wire mock adapters into usecases first
12. routes/                                — thin HTTP layer calling usecases
13. adapters/claude/                       — Phase 1 real adapters
14. adapters/aws/                          — S3 storage
15. dependencies/ updated                  — swap mock adapters for real ones
16. workers/                               — Celery async job
17. main.py                                — create app, mount routers
18. adapters/fashionclip/                  — Phase 2 (when ready)