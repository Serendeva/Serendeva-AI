# AI Pipelines — how every endpoint is implemented

> **Read after:** `ARCHITECTURE.md` (source of truth) and
> `docs/03-foundation_layer.md` (logger / config / exceptions).
> This document is the *implementation recipe* — it explains, endpoint by
> endpoint, which files exist, which layer owns what, how dependency
> injection wires it together, and what it takes to build or change one.

---

## 1. The request lifecycle — the same 6 steps for every endpoint

Every endpoint in this project works the same way. Once you understand
this one flow, you understand all six endpoints.

```
        HTTP (worker/ or fim/)
             │
             ▼
┌────────────────────────────┐
│  routes/                   │  THIN — HTTP only
│  (e.g. routes/body_scan.py)│  • declares the endpoint path
│                            │  • declares request/response types
│                            │  • receives the usecase via Depends()
│                            │  • catches SerendevaException → HTTPException
└────────────┬───────────────┘
             │ Depends(get_xxx_usecase) — an INBOUND PORT type
             ▼
┌────────────────────────────┐
│  dependencies/             │  THE ONLY WIRING POINT
│  (e.g. dependencies/       │  • instantiates adapters (mock or real)
│        body_scan.py)       │  • constructs the concrete usecase
│                            │  • returns it typed as the inbound port
└────────────┬───────────────┘
             │ (returned object satisfies the inbound port Protocol)
             ▼
┌────────────────────────────┐
│  usecases/                 │  BUSINESS LOGIC — pure Python
│  (e.g. usecases/scan_body) │  • orchestrates the pipeline steps
│                            │  • knows ONLY inbound + outbound ports
│                            │  • raises domain errors from shared/exceptions.py
└────────────┬───────────────┘
             │ calls outbound ports (Protocols)
             ▼
┌────────────────────────────┐
│  adapters/                 │  CONCRETE IMPLEMENTATIONS
│  (mock/, claude/,          │  • each implements one outbound port
│   mediapipe/, r2/, ...)    │  • swappable — swap here, nothing else changes
└────────────┬───────────────┘
             │
             ▼
        external world (Claude API, R2, MediaPipe, SMPL-X, ...)
```

### The one rule that makes this work

**Dependency direction:** each layer imports only from the layer directly
below it, through abstract contracts (Protocols).

```
routes        → inbound ports      ✓  (never concrete usecases)
routes        → dependencies/      ✓  (gets the usecase injected)
dependencies/ → adapters + concrete usecases ✓  (the ONLY exception — this is its job)
usecases      → outbound ports     ✓  (never adapters)
adapters      → outbound ports     ✓  (they implement them)
anything      → shared/            ✓  (logger, config, exceptions)
```

**The forbidden imports** (breaks the architecture — don't do it):

```
routes        → adapters           ✗  skips the wiring layer
usecases      → adapters           ✗  kills swappability
worker/*      → fim/adapters/*     ✗  reach fim only via the
                                       recommendation_engine port
fim/*         → worker/*           ✗  fim doesn't know worker exists
```

---

## 2. Dependency injection — how wiring actually works

### Ports are Protocols, not base classes

Every port is a `typing.Protocol`. A usecase or adapter **satisfies** it
structurally — it just needs the right method with the right signature.
No inheritance, no registration, no framework magic.

```python
# worker/ports/inbound/scan_body_port.py
class ScanBodyPort(Protocol):
    async def execute(self, request: BodyScanRequest) -> BodyScanResponse: ...
```

```python
# worker/usecases/scan_body.py — satisfies ScanBodyPort structurally
class ScanBodyUseCase:
    async def execute(self, request: BodyScanRequest) -> BodyScanResponse:
        ...
```

### Routes depend on the port, not the usecase

```python
# worker/routes/body_scan.py
@router.post("", response_model=BodyScanResponse)
async def scan_body(
    request: BodyScanRequest,
    usecase: ScanBodyPort = Depends(get_scan_body_usecase),  # port, not usecase
) -> BodyScanResponse:
    try:
        return await usecase.execute(request)
    except SerendevaException as e:
        raise HTTPException(status_code=400, detail=str(e))
```

### dependencies/ is the only place that knows concrete classes

```python
# worker/dependencies/body_scan.py
def get_scan_body_usecase() -> ScanBodyPort:          # typed as the port
    return ScanBodyUseCase(
        landmark_detector=MockLandmarkDetector(),     # or MediaPipeLandmarkDetector()
        body_fitter=MockBodyFitter(),                 # or SMPLXBodyFitter()
    )
```

### Why this matters — switching AI phases

Phase 1 → Phase 2 (e.g. Claude → FashionCLIP) means changing **one
function** in dependencies/:

```python
def get_detect_clothing_usecase() -> DetectClothingPort:
    classifier = FashionCLIPAdapter()   # was ClaudeClassifierAdapter()
    return DetectClothingUseCase(classifier)
```

Routes never change. Usecases never change. Only the adapter injected
changes. This is the whole point of the port/adapter split.

---

## 3. Endpoint-by-endpoint implementation recipes

Common recipe for ALL endpoints:

1. **schemas/** — request/response shapes (pydantic `BaseModel`)
2. **ports/inbound/** — the `execute(request) -> response` Protocol
3. **ports/outbound/** — Protocols for each external capability needed
4. **usecases/** — pipeline orchestration against the ports only
5. **adapters/mock/** — fake implementations (always first — makes the
   slice testable and runnable without external services)
6. **dependencies/** — wire mock adapters into the usecase, return the port
7. **routes/** — thin HTTP layer, `Depends(get_xxx_usecase)`
8. **tests/** — usecase tests with mock adapters injected
9. **adapters/<real>/** — real implementations, then flip dependencies/
10. **jobs/handlers.py** — map the BullMQ job type to the same usecase
    (also via the inbound port — same dependency pattern, no HTTP involved)

---

### 3.1 `POST /detect-clothing` — worker/ — 2–4s

**Pipeline:** Background Removal → Garment Classification

| File | Status |
|---|---|
| `worker/schemas/clothing.py` | ✅ built |
| `worker/ports/inbound/detect_clothing_port.py` | ✅ built |
| `worker/ports/outbound/clothing_classifier.py` | ✅ built |
| `worker/usecases/detect_clothing.py` | ✅ built |
| `worker/adapters/mock/mock_classifier.py` | ✅ built |
| `worker/adapters/claude/claude_classifier.py` | ⚠️ Phase 1 — to build |
| `worker/adapters/fashionclip/fashionclip_classifier.py` | ⚠️ Phase 2 |
| `worker/dependencies/clothing.py` | ✅ mock wired |
| `worker/routes/clothing.py` | ✅ built |

**Usecase contract:** `classify(image_bytes: bytes) -> dict` returning
`{"category", "color", "style", "confidence"}`.

**To finish Phase 1:** build the Claude Vision adapter (calls the
Anthropic API, returns the same dict shape), then swap it in
`dependencies/clothing.py`.

**Gap to close:** the request schema still uses `image_url`, but
`ARCHITECTURE.md` requires **R2 object keys** (signed URLs expire if a
job sits in the queue). The usecase has a `TODO` for fetching the image
bytes — this needs an image-storage port + adapter (same one as 3.2).

---

### 3.2 `POST /scan-body` — worker/ — 10–15s

**Pipeline:** Body Landmark Detection → Avatar Generation (SMPL-X fit)

| File | Status |
|---|---|
| `worker/schemas/body_scan.py` | ✅ built |
| `worker/ports/inbound/scan_body_port.py` | ✅ built |
| `worker/ports/outbound/body_landmark_detector.py` | ✅ built |
| `worker/ports/outbound/body_fitter.py` | ✅ built |
| `worker/usecases/scan_body.py` | ✅ built (TODOs inside) |
| `worker/adapters/mock/mock_landmark_detector.py` | ✅ built |
| `worker/adapters/mock/mock_body_fitter.py` | ✅ built |
| `worker/adapters/mediapipe/mediapipe_adapter.py` | ⚠️ to build — landmarks |
| `worker/adapters/smplx/smplx_adapter.py` | ⚠️ to build — mesh fit + measurements |
| `worker/adapters/r2/r2_storage.py` | ⚠️ to build — image fetch / mesh upload |
| `worker/dependencies/body_scan.py` | ✅ mock wired |
| `worker/routes/body_scan.py` | ✅ built |

**Usecase flow:**

```
execute(request)
  1. fetch image bytes for each image key      → ImageStoragePort   (MISSING)
  2. detect landmarks                          → BodyLandmarkDetectorPort
  3. fit body mesh + compute measurements      → BodyFitterPort
  4. return BodyScanResponse(avatar_mesh_url, measurements)
```

**Missing piece first:** an `image_storage` outbound port
(`download(key) -> bytes`, `upload(bytes) -> key`) plus a mock. The
usecase's `TODO` at the top is exactly where this plugs in. The same
port is needed by every other endpoint that touches images.

**Errors raised:** `ImageDownloadError`, `LandmarkDetectionError`,
`BodyFittingError`, `StorageUploadError` — all already defined in
`shared/exceptions.py`.

**Real adapters (Phase 1):** MediaPipe Pose for landmarks (CPU, fine at
MVP), SMPL-X for the mesh fit (needs `models/smplx/SMPLX_NEUTRAL.npz`),
boto3 against the Cloudflare R2 endpoint for storage.

---

### 3.3 `POST /parse-qr` — worker/ — instant, no AI

**Pipeline:** QR Parsing (pure, no model)

⚠️ **Not built yet** — no `schemas/qr.py`, no `ports/outbound/qr_parser.py`,
no `routes/qr.py`, no usecase. Listed in `ARCHITECTURE.md` but missing
from the codebase.

**Recipe:** same 7-step skeleton. The usecase can even call a stdlib /
pypi QR decoder directly — still behind a port so it stays swappable.
Raises `InvalidQRDataError` (already defined).

---

### 3.4 `POST /generate-garment-mesh` — worker/ — Phase 2

**Pipeline:** 3D Garment Generation (GLB mesh with UV mapping)

| File | Status |
|---|---|
| `worker/schemas/garment_mesh.py` | ✅ built |
| `worker/ports/inbound/generate_garment_mesh_port.py` | ✅ built |
| `worker/ports/outbound/garment_mesh_generator.py` | ✅ built |
| `worker/usecases/generate_garment_mesh.py` | ✅ built |
| `worker/adapters/mock/mock_mesh_generator.py` | ✅ built |
| real generator adapter | ⚠️ Phase 2 |
| `worker/dependencies/garment_mesh.py` | ✅ mock wired |
| `worker/routes/garment_mesh.py` | ✅ built |

**Usecase contract:** `generate(image_bytes, category) -> dict` returning
`{"mesh_url", "format": "glb", "polygon_count"}`. Called lazily by NestJS
(only when the user opens the avatar/try-on screen).

---

### 3.5 `POST /estimate-size` — worker/ — Phase 2

**Pipeline:** Size Estimation (user measurements vs vendor size chart)

| File | Status |
|---|---|
| `worker/schemas/size_estimate.py` | ✅ built |
| `worker/ports/inbound/estimate_size_port.py` | ✅ built |
| `worker/ports/outbound/size_estimator.py` | ✅ built |
| `worker/usecases/estimate_size.py` | ✅ built |
| `worker/adapters/mock/mock_size_estimator.py` | ✅ built |
| real size estimator adapter | ⚠️ Phase 2 |
| `worker/dependencies/size_estimate.py` | ✅ mock wired |
| `worker/routes/size_estimate.py` | ✅ built |

**Usecase contract:** `estimate(measurements, vendor_size_chart_id) ->
dict` returning `{"recommended_size", "confidence"}`. Deferred to Phase 2
alongside retail garment matching.

---

### 3.6 `POST /suggest-outfit` — fim/ — 0.5–1s

**Pipeline:** Outfit Recommendation (Netflix filter → Spotify scoring →
Uber rules)

| File | Status |
|---|---|
| `fim/schemas/outfit.py` | ✅ built |
| `fim/ports/inbound/suggest_outfit_port.py` | ✅ built |
| `fim/ports/outbound/outfit_scorer.py` | ✅ built |
| `fim/usecases/suggest_outfit.py` | ✅ built |
| `fim/adapters/mock/mock_scorer.py` | ✅ built |
| `fim/adapters/rule_based/rule_scorer.py` | ⚠️ Phase 1 — to build |
| `fim/adapters/polyvore_gnn/polyvore_scorer.py` | ⚠️ Phase 2 |
| `fim/dependencies/outfit.py` | ✅ mock wired |
| `fim/routes/outfit.py` | ✅ built |

**Usecase rules (from ARCHITECTURE.md):**
- **Netflix two-stage filter** — first filter the wardrobe to valid
  combinations for the event, *then* score only those candidates
- **Spotify weighted ensemble** — 5 signals, none trusted alone:
  `colour_harmony 0.30`, `skin_tone 0.20`, `body_shape 0.20`,
  `formality 0.20`, `repeat_penalty 0.10`
- **Uber rules layer** — cap confidence at 0.99, enforce diversity,
  drop items inappropriate for the event

**Scorer contract:** `score(combo) -> float`. Rule-based formula goes in
the Phase 1 adapter; Polyvore GNN replaces it in Phase 2 — one swap in
`dependencies/outfit.py`.

---

## 4. The worker → fim boundary (not built yet)

`worker/ports/outbound/recommendation_engine.py` — declared in
`ARCHITECTURE.md` but **does not exist in the codebase yet**. This is how
worker/ (e.g. `/detect-clothing` enriching a suggestion) would call fim/.

```
worker/usecases → RecommendationEnginePort → InProcessFIMAdapter()
                                           or HTTPFIMAdapter()
```

The open container question (same container vs separate) is resolved
behind this one port — whichever answer comes back, only the adapter
changes, never the usecase. Same pattern as everything else.

---

## 5. The BullMQ consumer (not built yet)

`worker/jobs/consumer.py` + `worker/jobs/handlers.py` — how NestJS
actually invokes these pipelines in production.

**Key point:** the consumer follows the exact same dependency pattern as
the routes. Handlers depend on the **inbound ports** and get their
concrete usecases injected from `dependencies/`:

```
BullMQ job arrives (job.type == "scan_body")
      │
      ▼
jobs/handlers.py: scan_body_handler(job)
      │  usecase: ScanBodyPort = Depends-like injection from dependencies/
      ▼
usecase.execute(request)   ← same code the HTTP route calls
      │
      ▼
return result dict → BullMQ job result → NestJS QueueEvents persists it
```

No HTTP layer involved — but the same usecase, same ports, same
swappability. Logs (via `shared/logger.py`) are the only visibility
into a queued job, so every handler must log at each step.

---

## 6. Building a NEW endpoint — the checklist

1. Add schemas → `worker/schemas/` (or `fim/schemas/`)
2. Add inbound port → `ports/inbound/<name>_port.py` (Protocol: `execute`)
3. Add outbound ports → `ports/outbound/` for each external capability
4. Add mock adapters → `adapters/mock/` (make the slice runnable offline)
5. Add usecase → `usecases/` — orchestrate against ports only, raise
   domain errors from `shared/exceptions.py`, log at each step
6. Wire it → `dependencies/<name>.py` returns the inbound port type
7. Expose it → `routes/<name>.py` — thin, `Depends(...)`, catch
   `SerendevaException`
8. Mount the router in `worker/main.py` or `fim/main.py`
9. Test it → `tests/<service>/` with mock adapters injected (offline,
   instant)
10. Build the real adapter → then swap it in `dependencies/` — routes
    and usecases untouched
11. Queue it → map the job type in `jobs/handlers.py` through the same
    inbound port

## 7. Current status snapshot

| Endpoint | Service | Skeleton | Mocks | Real adapters | Queue |
|---|---|---|---|---|---|
| `/detect-clothing` | worker | ✅ | ✅ | ⚠️ Claude (P1) | ❌ |
| `/scan-body` | worker | ✅ | ✅ | ⚠️ MediaPipe+SMPL-X (P1) | ❌ |
| `/parse-qr` | worker | ❌ | ❌ | ❌ | ❌ |
| `/generate-garment-mesh` | worker | ✅ | ✅ | ❌ (P2) | ❌ |
| `/estimate-size` | worker | ✅ | ✅ | ❌ (P2) | ❌ |
| `/suggest-outfit` | fim | ✅ | ✅ | ⚠️ rule-based (P1) | ❌ |

**Cross-cutting gaps:** image-storage port/adapter (needed by 3.1, 3.2,
3.4), the recommendation_engine port (worker→fim), and `jobs/` entirely.
