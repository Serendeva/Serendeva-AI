NOTE (2026-11-01): This ADR is design history. The current, authoritative documentation is in
AGENTS/ (start with AGENTS/AGENT_GUIDELINES.md and PROGRESS.md). Where this file disagrees with
AGENTS/, AGENTS/ wins. Notably: no client calls this service, it has no database access, and the
only production routes are /health. See AGENTS/SYSTEM_ARCHITECTURE.md.

SERÉNDEVA AI SERVICE — ARCHITECTURE DECISION RECORD
====================================================
Last major revision: restructured into worker/ + fim/ modular
monolith after aligning with the serendeva-platform (NestJS)
backend team's system architecture document.


PROJECT CONTEXT
---------------
Séréndeva is an AI-powered personal fashion designer platform.
This document describes the architecture of the Python AI service
(serendeva-ai) only. This service is internal — only the NestJS
backend (serendeva-platform) calls it. The mobile app never talks
to this service directly.

REPOSITORY & DEPLOYMENT
  - serendeva-ai is a SEPARATE repo from the NestJS backend
    (serendeva-platform), deployed to its own DigitalOcean droplet
    (Droplet B), independent of the backend's droplet (Droplet A).
  - serendeva-ai contains TWO logical services in one repo, run as
    a modular monolith (mirrors serendeva-platform's own modular
    monolith philosophy, one level down):
        worker/   — FastAPI + BullMQ consumer, runs the CV pipelines
        fim/      — Fashion Intelligence Model, outfit recommendation
  - Storage: Cloudflare R2 (S3-compatible API — boto3 works, NOT
    AWS S3 directly, different endpoint + credentials)
  - Queue: Upstash Redis + BullMQ — worker/ consumes DIRECTLY from
    the SAME Upstash queue that NestJS publishes jobs to. There is
    no separate "internal" queue on the FastAPI side for this.
  - Assets are referenced by R2 OBJECT KEY (a string), NEVER a
    signed URL — signed URLs expire and would break if a job sits
    in a backlog before being processed.
  - Result delivery back to NestJS: queue events are the PRIMARY
    channel (worker returns result from job handler, NestJS's BullMQ
    QueueEvents listener persists it). A signed HMAC internal
    webhook is a FALLBACK channel for richer intermediate updates.
    Both feed the same idempotent handler on the NestJS side.
  - Job results must be idempotent — terminal job states are
    immutable on the NestJS side, so duplicate deliveries no-op.
    This service must not assume its result is only ever received
    once by the consumer.

OPEN QUESTION (flagged to backend team, not yet resolved):
  Whether worker/ and fim/ run in the SAME container (true
  in-process Python function calls) or SEPARATE containers (would
  require a network call between them). The backend team's
  container table lists fim as "co-located at MVP," which is
  ambiguous on this point. Resolved by hiding the call behind
  worker/ports/outbound/recommendation_engine.py -- whichever answer
  comes back, only one new adapter file changes, not the usecase.

Framework: FastAPI + Python 3.12.
Hosting: DigitalOcean droplet, CPU-only at MVP. GPU is a Stage-2,
on-demand upgrade only -- never a 24/7 GPU droplet.


CHOSEN ARCHITECTURE
-------------------
Clean Architecture (Hexagonal / Ports and Adapters), applied
INDEPENDENTLY inside both worker/ and fim/, combined with
AI-specific patterns from Netflix, Spotify, Uber, and Google Vision
API -- layered on top of a fully event-driven communication pattern
with NestJS.

Two distinct, compatible decisions are stacked here:
  1. Service boundaries: worker/ vs fim/ -- dictated by the backend
     team's deployment topology (BullMQ, R2, DigitalOcean), not a
     style choice.
  2. Code organization WITHIN each service: Clean Architecture --
     our own choice, applied identically inside both worker/ and
     fim/, so both are independently testable, swappable, and
     understandable using the same mental model.

This was chosen over:
- Simple layered architecture (not swappable enough for AI phases)
- Domain Driven Design (too heavy for a 5-person team)
- Functional Core pattern (unfamiliar paradigm, not worth the shift)
- A single flat FastAPI app (rejected after aligning with the
  backend team's actual two-service deployment topology)


NESTJS COMMUNICATION -- EVENT-DRIVEN, NOT REQUEST/RESPONSE
-----------------------------------------------------------
DECISION: every endpoint is reached through NestJS's BullMQ queue
(Upstash Redis), not via a directly held-open HTTP request. This
applies uniformly across all endpoints.

WHY, given that Node.js's event loop already avoids blocking on a
plain HTTP call (a single `await` does not tie up a worker thread
the way Java's thread-per-request model would): a queue is not
adopted to prevent NestJS from "blocking" -- Node.js already solves
that. A queue is adopted for:

  1. Decoupling / resilience -- if worker/ is down, slow, or
     crashes, the job persists safely in Redis and can retry
     automatically, rather than the request simply failing.

  2. Load levelling -- many simultaneous users get smoothed into a
     controlled processing rate instead of spiking worker/ (and
     Claude API rate limits) all at once.

  3. Backpressure control -- explicit control over how many jobs
     process in parallel, protecting downstream dependencies.

  4. Observability -- a job has an inspectable state (pending,
     processing, completed, failed, retried) on a queue dashboard.

CORRECTED UNDERSTANDING (previously assumed otherwise): worker/
consumes jobs DIRECTLY from the same Upstash Redis queue NestJS
publishes to. This is not a NestJS-only internal queue with a
separate HTTP hop to FastAPI -- worker/ is itself a BullMQ consumer.

THE PATTERN:

  NestJS receives request from mobile app
      |
  NestJS creates the DB record first (status UPLOADING), validates,
  re-encodes via sharp (strips EXIF/GPS), uploads to R2
      |
  NestJS enqueues a job into BullMQ on Upstash Redis
  (job references the asset by R2 KEY, never a signed URL;
  BullMQ jobId == processing_jobs.id on the NestJS side)
      |
  NestJS responds to the mobile app immediately (job accepted)
      |
  worker/'s BullMQ consumer (jobs/consumer.py) picks up the job
  from the SAME Upstash queue
      |
  worker/ downloads the asset from R2 by key, runs the pipeline
      |
  worker/ uploads any result assets back to R2
      |
  worker/ returns the result from the job handler -- NestJS's
  QueueEvents listener persists it (PRIMARY channel). A signed
  HMAC webhook to a NestJS internal endpoint is a FALLBACK channel
  for richer intermediate updates. Both feed one idempotent handler.
      |
  NestJS applies the result through its idempotent state machine
  (duplicate deliveries no-op), then pushes a WebSocket notification
  to the mobile app.

PROCESSING TIME NOTE -- worker/'s own internal handling per job
type is a separate, orthogonal concern from the BullMQ decision
above:

  /detect-clothing         -- fast (2-4s)
  /suggest-outfit (fim/)   -- fast (0.5-1s)
  /parse-qr                -- instant, no AI involved
  /scan-body               -- heavier (10-15s)
  /generate-garment-mesh   -- heavier (Phase 2, TBD)
  /estimate-size           -- light (Phase 2, TBD)

  All of these are BullMQ jobs consumed the same way; "heavier"
  jobs simply take longer inside the handler before returning a
  result -- there is no separate internal queue-within-a-queue.


REPOSITORY STRUCTURE
---------------------
serendeva-ai/
├── shared/                              # used by BOTH worker/ and fim/
│   ├── __init__.py
│   ├── logger.py                        # setup_logger(name) -- no dependencies
│   ├── exceptions.py                    # SerendevaException + subclasses
│   └── config.py                        # base Settings class both extend
│
├── worker/                              # SERVICE 1 -- CV pipelines + BullMQ consumer
│   ├── __init__.py
│   ├── main.py                          # FastAPI app (health check, optional direct routes)
│   ├── config.py                        # worker-specific settings, extends shared.config
│   │
│   ├── schemas/
│   │   ├── clothing.py                  # ClothingDetectRequest/Response
│   │   ├── garment_mesh.py              # GenerateMeshRequest/Response -- Phase 2
│   │   ├── body_scan.py                 # BodyScanRequest/Response
│   │   ├── qr.py                        # QRParseRequest/Response
│   │   └── size_estimate.py             # Phase 2
│   │
│   ├── routes/                          # HTTP entry points -- thin, health check + optional direct calls
│   │   ├── clothing.py                  # POST /detect-clothing
│   │   ├── garment_mesh.py              # POST /generate-garment-mesh -- Phase 2
│   │   ├── body_scan.py                 # POST /scan-body
│   │   ├── qr.py                        # POST /parse-qr
│   │   └── size_estimate.py             # POST /estimate-size -- Phase 2
│   │
│   ├── usecases/                        # business logic -- pure Python, no framework imports
│   │   ├── detect_clothing.py           # background removal + classification
│   │   ├── generate_garment_mesh.py     # Phase 2
│   │   ├── scan_body.py                 # landmarks + avatar generation
│   │   ├── parse_qr.py
│   │   └── estimate_size.py             # Phase 2
│   │
│   ├── ports/outbound/                  # abstract contracts -- interfaces only
│   │   ├── clothing_classifier.py       # classify(image) -> dict
│   │   ├── image_storage.py             # upload(file) -> R2 key
│   │   ├── body_fitter.py               # fit(landmarks) -> mesh
│   │   ├── garment_mesh_generator.py    # Phase 2
│   │   ├── size_estimator.py            # Phase 2
│   │   └── recommendation_engine.py     # the worker -> fim boundary
│   │
│   ├── adapters/                        # concrete implementations
│   │   ├── claude/claude_classifier.py         # Phase 1
│   │   ├── fashionclip/fashionclip_classifier.py # Phase 2
│   │   ├── r2/r2_storage.py                    # Cloudflare R2 (S3-compatible)
│   │   ├── mediapipe/mediapipe_adapter.py
│   │   ├── smplx/smplx_adapter.py
│   │   ├── fim_client/
│   │   │   ├── in_process_adapter.py    # if worker+fim share a container
│   │   │   └── http_adapter.py          # if worker+fim are separate containers
│   │   └── mock/                        # testing only
│   │       ├── mock_classifier.py
│   │       ├── mock_storage.py
│   │       └── mock_body_fitter.py
│   │
│   ├── dependencies/                    # FastAPI Depends() -- wires adapters into usecases
│   │   ├── clothing.py
│   │   ├── garment_mesh.py
│   │   ├── body_scan.py
│   │   ├── qr.py
│   │   └── size_estimate.py
│   │
│   ├── jobs/                            # BullMQ consumer -- REPLACES old Celery workers/
│   │   ├── consumer.py                  # connects to Upstash, listens for jobs
│   │   └── handlers.py                  # maps job type -> usecase execution
│   │
│   └── utils/
│       └── mesh_utils.py                # Draco compression, .glb export
│
├── fim/                                  # SERVICE 2 -- Fashion Intelligence Model
│   ├── __init__.py
│   ├── main.py                          # only needed if fim ever runs as its own server
│   │
│   ├── schemas/
│   │   └── outfit.py                    # OutfitSuggestRequest/Response
│   │
│   ├── usecases/
│   │   └── suggest_outfit.py            # Netflix filter + Spotify scoring + Uber rules
│   │
│   ├── ports/outbound/
│   │   └── outfit_scorer.py             # score(combo) -> float
│   │
│   ├── adapters/
│   │   ├── rule_based/rule_scorer.py    # Phase 1
│   │   ├── polyvore_gnn/polyvore_scorer.py # Phase 2
│   │   └── mock/mock_scorer.py
│   │
│   └── utils/
│       └── colour_utils.py              # HSV harmony, K-Means helpers
│
├── models/                               # gitignored binary model files
│   └── smplx/SMPLX_NEUTRAL.npz
│
├── tests/
│   ├── worker/
│   │   ├── conftest.py                  # injects worker/'s mock adapters
│   │   ├── test_clothing.py
│   │   ├── test_body_scan.py
│   │   └── test_qr.py
│   └── fim/
│       ├── conftest.py                  # injects fim/'s mock adapters
│       └── test_outfit.py
│
├── docs/                                 # project documentation
├── tmp/                                  # gitignored temp processing files
├── requirements.txt
├── requirements-ai.txt
├── docker-compose.yml                    # orchestrates worker + fim containers
├── Dockerfile.worker
├── Dockerfile.fim
├── .env.example
└── .gitignore


THE ONE RULE -- DEPENDENCY DIRECTION
--------------------------------------
Applies IDENTICALLY inside both worker/ and fim/. Each layer
imports only from the layer directly below it through abstract
contracts. Never import a concrete implementation from above.
Neither service reaches into the other's internal folders.

  routes        -> usecases           (allowed)
  routes        -> dependencies/      (allowed -- gets injected usecases)
  routes        -> shared.exceptions  (allowed -- catches, converts to HTTP)
  usecases      -> ports              (allowed)
  usecases      -> shared.exceptions  (allowed -- raises domain errors)
  adapters      -> ports              (allowed -- implements them)
  adapters      -> shared.exceptions  (allowed -- raises domain errors)
  dependencies/ -> adapters           (allowed -- wires adapters into usecases)
  anything      -> shared.logger      (allowed -- no dependencies, used everywhere)

  routes        -> adapters           (FORBIDDEN -- skips layers)
  usecases      -> adapters           (FORBIDDEN -- breaks swappability)
  worker/*      -> fim/adapters/*     (FORBIDDEN -- reach fim only via
                                        worker/ports/outbound/recommendation_engine.py)
  fim/*         -> worker/*           (FORBIDDEN -- fim has no reason
                                        to know worker/ exists at all)

If a usecase imports an adapter, the architecture is broken.
Wiring happens in dependencies/ only -- not scattered across routes.


FIVE HTTP CONTRACTS -- MAPPED TO SEVEN INTERNAL PIPELINES
-----------------------------------------------------------
Finalized with the backend team. Pipeline names match the backend
team's system architecture doc exactly, so both sides share
vocabulary.

POST /detect-clothing        worker/    sync-ish, 2-4 seconds
    Pipeline steps: Background Removal -> Garment Classification
    Stays this shape PERMANENTLY across all 3 phases -- only the
    classifier adapter behind the port changes.
    NestJS saves the item to the wardrobe immediately on response;
    the item is usable for outfit suggestions without waiting for
    a 3D mesh to exist.

POST /generate-garment-mesh   worker/    NEW -- Phase 2
    Pipeline: 3D Garment Generation (GLB mesh with UV mapping)
    Deliberately split from /detect-clothing -- different phase,
    different (heavier) timing profile, not always needed
    immediately. Input: garment image (already background-removed)
    + classification attributes. Called lazily by NestJS, e.g. only
    when the user opens the avatar/try-on screen for that item.

POST /scan-body               worker/    10-15 seconds
    Pipeline steps: Body Landmark Detection -> Avatar Generation

POST /parse-qr                 worker/   instant, no AI
    Pure parsing. Being added to the backend team's own
    architecture doc (was previously missing from it).

POST /estimate-size            worker/   NEW -- Phase 2
    Pipeline: Size Estimation -- compares user measurements
    (from Avatar Generation) against a vendor's size chart.
    Deferred to Phase 2 alongside retail garment matching.

POST /suggest-outfit           fim/      0.5-1 second
    Pipeline: Outfit Recommendation
    Called by worker/ via the recommendation_engine port -- either
    in-process or over HTTP, pending the open container question.


AI PATTERNS APPLIED INSIDE USECASES
-------------------------------------
1. Netflix -- two-stage filtering
   Applied in: fim/usecases/suggest_outfit.py
   First filter the wardrobe to valid combinations for the event.
   Then score only those candidates. Never score everything blindly.

2. Spotify -- weighted ensemble scoring
   Applied in: fim/usecases/suggest_outfit.py
   Multiple independent signals combined with weights:
     colour_harmony_score    x 0.30
     skin_tone_score         x 0.20
     body_shape_score        x 0.20
     formality_match_score   x 0.20
     repeat_penalty          x 0.10
   No single signal is trusted alone.

3. Uber -- business rules layer
   Applied in: fim/usecases/suggest_outfit.py,
               worker/usecases/detect_clothing.py
   Model output always passes through a rules layer before
   returning. Examples: cap confidence at 0.99, enforce outfit
   diversity, remove items inappropriate for the event type.
   Business rules live in the usecase, never in the model.

4. Google Vision -- model isolation
   Applied everywhere via ports/outbound/ (in both worker/ and fim/)
   Models receive bytes, return dicts. They know nothing about
   HTTP, business rules, or schemas. Ports enforce this boundary.


THREE AI PHASES
---------------
Phase 1 (now):
  worker/
    Classifier    -> ClaudeClassifierAdapter   (Claude Vision API)
    Storage       -> R2StorageAdapter          (Cloudflare R2)
    Body fitter   -> MediaPipeAdapter + SMPLXAdapter
  fim/
    Scorer        -> rule-based formula in usecase

Phase 2 (months 3-6):
  worker/
    Classifier         -> FashionCLIPAdapter        (HuggingFace, free)
    Garment mesh gen    -> NEW service built from scratch,
                          /generate-garment-mesh endpoint
    Size estimation     -> NEW -- /estimate-size endpoint implemented
  fim/
    Scorer         -> PolyvoreScorerAdapter     (GNN model, free)
  Everything else unchanged.
  Switch = change adapter injection in dependencies/.

Phase 3 (month 8+):
  worker/
    Classifier  -> CustomModelAdapter        (fine-tuned on real user data)
  fim/
    Scorer      -> CustomScorerAdapter
  ML training moves to separate repo: serendeva-ml/
  serendeva-ai loads model artifacts from the registry.
  Switch = change adapter injection in dependencies/.


DEPENDENCY INJECTION
--------------------
Adapters are injected into usecases inside dependencies/ only,
within each service independently. No usecase ever instantiates an
adapter directly. No route ever instantiates a usecase directly --
it receives one via FastAPI's Depends().

Example -- worker/dependencies/clothing.py:
  def get_detect_clothing_usecase() -> DetectClothingUseCase:
      classifier = ClaudeClassifierAdapter()      # Phase 1
      storage = R2StorageAdapter()
      return DetectClothingUseCase(classifier, storage)

Example -- worker/routes/clothing.py:
  @router.post("/detect-clothing")
  async def detect_clothing(
      request: ClothingDetectRequest,
      usecase: DetectClothingUseCase = Depends(get_detect_clothing_usecase),
  ):
      return await usecase.execute(request)

To switch phases -- change one function in dependencies/clothing.py:
  def get_detect_clothing_usecase() -> DetectClothingUseCase:
      classifier = FashionCLIPAdapter()           # Phase 2 -- one change
      storage = R2StorageAdapter()
      return DetectClothingUseCase(classifier, storage)

The worker -> fim boundary uses the exact same pattern:
  def get_recommendation_engine() -> RecommendationEnginePort:
      return InProcessFIMAdapter()   # or HTTPFIMAdapter() if separated

Routes never change. Usecases never change. Only the dependency
function changes which adapter gets injected.


TESTING STRATEGY
----------------
Each service has its own test suite and its own conftest.py,
injecting that service's mock adapters. No test ever calls Claude
API, R2, or fim/ over a real boundary. Tests run offline, instantly.

  tests/worker/conftest.py injects:
    classifier = MockClassifierAdapter()
    storage    = MockStorageAdapter()
    body_fitter = MockBodyFitterAdapter()
    recommendation_engine = MockRecommendationEngineAdapter()

  tests/fim/conftest.py injects:
    scorer = MockScorerAdapter()


ERROR HANDLING
--------------
Domain errors are defined once in shared/exceptions.py and raised
by usecases/ and adapters/ in BOTH services. Routes are the only
layer that knows about HTTP -- they catch domain exceptions and
convert them to the correct HTTPException status code.

  usecases/adapters raise:
    ImageDownloadError, ClassificationFailedError,
    InvalidQRDataError, OutfitScoringError, etc.

  routes/ catch and convert:
    ImageDownloadError        -> HTTPException(400)
    ClassificationFailedError -> HTTPException(502)
    InvalidQRDataError        -> HTTPException(422)

Usecases never import FastAPI or raise HTTPException directly.
Only routes/ imports HTTPException.

IDEMPOTENCY NOTE: because NestJS's job result handling is
idempotent (terminal states are immutable, duplicate deliveries
no-op), worker/ and fim/ usecases do not need their own dedup
logic -- but they must be safe to have their RESULT delivered more
than once (e.g. if the queue-events channel and the webhook
fallback both fire for the same job). Usecases should be written
so re-running with the same input produces the same output,
without side effects that would break if applied twice.


LOGGING
-------
shared/logger.py provides one setup_logger(name) function used
across both services -- routes, usecases, adapters, jobs/consumer.

This is especially critical for worker/jobs/consumer.py since it
runs in the background with no HTTP request to inspect. Logs are
the only way to debug what happened during a queued job.

  from shared.logger import setup_logger
  logger = setup_logger(__name__)
  logger.info("Starting body scan for job_id=...")


WHAT NEVER CHANGES
------------------
These files are written once and rarely touched when AI models
change:
  - schemas/          (data contracts, per service)
  - routes/           (HTTP layer, per service)
  - usecases/         (business logic, per service)
  - ports/outbound/   (abstract boundary, per service)
  - utils/            (pure helpers, per service)
  - shared/exceptions.py
  - shared/logger.py

When switching from Phase 1 to Phase 2:
  ADD one new adapter file.
  CHANGE one function in dependencies/.
  TOUCH nothing else.


BUILD ORDER
-----------
1. requirements.txt + requirements-ai.txt  -- dependencies installable
2. .gitignore                              -- protect repo before first commit
3. Full folder structure + __init__.py     -- modules importable
4. shared/config.py, shared/logger.py,
   shared/exceptions.py                    -- foundation both services need
5. worker/config.py, fim/config.py         -- service-specific settings
6. worker/ports/outbound/                  -- define contracts, nothing depends on them
7. fim/ports/outbound/                     -- same, for fim/
8. worker/adapters/mock/, fim/adapters/mock/ -- everything testable from here
9. worker/schemas/, fim/schemas/           -- request/response shapes
10. fim/usecases/suggest_outfit.py         -- build fim/ first, worker/ depends on it
11. worker/usecases/                       -- business logic against the ports,
                                              including recommendation_engine port
12. worker/dependencies/, fim/dependencies/ -- wire mock adapters into usecases first
13. worker/routes/                         -- thin HTTP layer calling usecases
14. worker/adapters/claude/, r2/, mediapipe/, smplx/ -- Phase 1 real adapters
15. worker/adapters/fim_client/            -- resolve in-process vs HTTP with backend team
16. dependencies/ updated                  -- swap mock adapters for real ones
17. worker/jobs/                           -- BullMQ consumer, real queue integration
18. worker/main.py, fim/main.py            -- create apps, mount routers
19. Phase 2 additions -- garment mesh, size estimation, FashionCLIP, Polyvore GNN