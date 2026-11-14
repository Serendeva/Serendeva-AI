# BullMQ contract integration

> Current, authoritative documentation lives in [`AGENTS/`](../AGENTS/) — see `AGENTS/CONTRACTS_AND_EVENTS.md` and `AGENTS/TESTING_AND_VERIFICATION.md`. This file keeps the integration notes and the local verification record.

The AI worker must read the job envelope emitted by `serendeva-platform` and
return a result envelope that its existing result listener accepts. This document
covers the first integration step: the Python contract boundary for
`outfit:recommend`. It does not start a Redis connection or run inference.

## Current status

Contract version **1.2.0** is pinned. The worker consumes the `outfit` queue and has been run
against the platform API, Postgres and Redis locally (see "Verified locally" below).
`outfit:recommend` is the only job type with a handler; the scorer behind it is still the FIM
the rule-based scorer (`modelVersion` is `fim-rules-1.0.0`). Parsing, result building and validation exist for
all seven AI job types, so adding a handler is a registry-sized change.

Pending handlers (their queues are not consumed, so jobs wait instead of receiving mock output):
`garment:process`, `garment:generate-3d`, `body:measure`, `avatar:generate`,
`avatar:render-try-on`, `catalog:process`. These need real adapters and the R2 object store.

## Boundary rules

No client talks to the AI engine. Apps call the core backend, the backend enqueues BullMQ jobs, and
this service consumes them. The only HTTP surface is `/health` and `/health/ready` (Droplet B's
healthcheck); the direct use-case routes and `/docs` exist only with `DEBUG_ROUTES_ENABLED=true`.

- **Database:** never. The job payload carries everything the worker needs.
- **R2:** directly, with the worker's own credential scoped to `users/`, `vendors/` and `tmp/`
  (`CONTRACTS_AND_EVENTS.md` section 3.1 and 6). Jobs name assets by key, never by signed URL.
- **Queue:** the same Redis, database and `QUEUE_PREFIX` as the API, or its jobs never arrive.

## Runtime protocol

`worker/jobs/dispatcher.py` applies the rules the platform's `JobResultService` expects:

| Situation | Worker does | Platform sees |
|---|---|---|
| Success | returns a `COMPLETED` envelope | job `COMPLETED` |
| Failure with `retryable: false` (or last attempt) | returns a `FAILED` envelope with the code | job `FAILED` with that code |
| Retryable failure, attempts left | raises, BullMQ retries (3 attempts, 5s exponential) | nothing yet |
| Unknown error | raises (type name only in the message) | after the last attempt: `WORKER_FAILED` |
| Malformed message / no handler | fails permanently (`UnrecoverableError`) | `WORKER_FAILED` |
| Contract major mismatch | `FAILED`, `CONTRACT_VERSION_MISMATCH`, not retryable | job `FAILED` with that code |

Failure messages are fixed text and never include user data, object keys or measurements.
Worker error codes (`BG_REMOVAL_FAILED`, `CLASSIFICATION_LOW_CONFIDENCE`, `LANDMARKS_NOT_FOUND`,
`REFERENCE_OBJECT_NOT_FOUND`, `MESH_GENERATION_FAILED`, `INPUT_ASSET_MISSING`,
`CONTRACT_VERSION_MISMATCH`) are read from the pinned artifact (`WORKER_ERROR_CODES`).
Domain exceptions map to them in the dispatcher.

The signed callback (`worker/adapters/platform_callback/`) is the secondary channel: HMAC-SHA256 over
`timestamp.rawBody` with `INTERNAL_SERVICE_SECRET`, posted to `/internal/jobs/:jobId/callback`
(outside `/api/v1`). Nothing uses it yet; the return value is the primary channel.

## Verified locally

2026-11-01, local Docker Redis and Postgres, the platform API from `develop`, and this worker in
its container: login, Socket.io connect, `GET /outfits/suggestions/daily?refresh=true` (202 + jobId),
the worker consumed `outfit:recommend`, the API stored the outfits, pushed `job:completed` and
`outfit:suggested`, and the next `GET` returned the outfit with `reasoning` and `modelVersion`. A job
queued while the worker was stopped stayed `QUEUED` and completed when the worker restarted.
Not verified: the R2 adapter against a real bucket, the signed callback against a running API,
retry behaviour against a failing handler on real Redis, and the mobile app itself.

## Source and generated files

The platform owns the Zod contract. Its generated
`packages/types/schema/contracts.schema.json` is copied byte-for-byte into
`shared/contracts/platform.schema.json`. This is a vendored versioned artifact,
not an import of backend source code. The worker can run without a platform
checkout.

`shared/contracts/source.json` records the platform commit, contract version and
SHA-256 hash of the artifact. `scripts/generate_contract_models.py` uses the
pinned artifact to generate `shared/contracts/generated.py`; do not edit that
Python file manually. Both envelopes and the input and result schema of every job type
are generated. The full schema artifact is retained for later job types.

`shared/contracts/outfit.py` specializes the generated envelopes with the
generated outfit types. Its parsing functions validate the raw message against
JSON Schema before Pydantic conversion. This catches type coercion (for example
`"5"` instead of `5`) and preserves the distinction between a required nullable
field and an optional field. Python attributes use snake_case; messages use the
backend's camelCase aliases.

Unknown additive fields on typed objects are ignored, matching the platform's
Zod strip behaviour. Open snapshot records (`user`, `garments`, `recentOutfits`
and `catalogCandidates`) preserve their contents. The schema deliberately does
not type their individual attributes; the later FIM mapping must handle them.

## Install and check

Run from the AI repository root, using its virtual environment:

```bash
python -m pip install -r requirements-dev.txt
python scripts/generate_contract_models.py --check
python -m pytest tests/contracts -q
```

Production needs only `requirements.txt`; the generated models are committed.
The model generator and its formatters are development dependencies.

Regenerate models after deliberately updating the schema snapshot and its
provenance metadata:

```bash
python scripts/generate_contract_models.py
```

Generation fails if the schema hash or version disagrees with `source.json`.
The `--check` mode generates in a temporary directory and fails on drift without
changing the committed files. Tests do not fetch a schema or read the backend
checkout.

## Outfit messages

The queue name is **`outfit`**; the BullMQ job name is **`outfit:recommend`**.
The job name is supplied by BullMQ, not a `type` field in the input envelope.
The future consumer must dispatch by this name before selecting this parser.

BullMQ's `job.data` is the **whole envelope**:

```python
from shared.contracts import parse_outfit_job

# Inside the future consumer:
request = parse_outfit_job(job.data, expected_job_id=job.id)
wardrobe_snapshot = request.data.garments
max_results = request.data.constraints.max_results
```

The raw envelope's `data` holds the recommendation snapshot. It contains a user
projection, garment attributes, preferences and recent worn outfits; the AI
service does not query PostgreSQL. See `tests/contracts/fixtures/outfit_job.json`
for a synthetic daily request shaped like the backend's current snapshot builder.
It contains no credentials, photos, measurements or real user data.

Before returning a result from the future handler:

```python
from shared.contracts import parse_outfit_result, serialize_outfit_result

result = parse_outfit_result(result_dict, expected_job_id=request.job_id)
return serialize_outfit_result(result)
```

`serialize_outfit_result` returns a JSON-safe dictionary with camelCase keys
(including nested fields), normalizes timestamps to UTC `Z` for the backend's
Zod validator, and validates it again. Non-finite numbers are rejected. Do not return a Pydantic model
or the raw FIM HTTP response to BullMQ.

The completed fixture uses the input's garment identifiers, includes required
reasoning and a clearly marked mock model version, and expresses `matchScore`
on the backend's 0–100 scale. It is a contract example, not the output of a real
scorer. An empty `outfits` array is also a valid successful result.

The backend checks ownership and READY status when saving suggestions and drops
outfits with fewer than two valid garments. Passing these local contract checks
does not prove those database conditions, recommendation quality, or end-to-end
delivery.

## Compatibility and failures

The parsers require a valid semantic version with the same major as the pinned
contract. Earlier or later minor/patch versions are accepted when the message
still satisfies the supported schema; incompatible majors are rejected with
`ContractVersionMismatchError`. This does not make newly introduced job types
supported automatically.

The parser can check the envelope job ID against BullMQ's authoritative job ID.
Result types must be `outfit:recommend`; finish time cannot precede start time.
A successful result requires an outfit payload and `error: null`. A failure
requires `result: null` and a structured error. These consistency rules supplement
the exported schema, which does not encode conditional success/failure fields.
Validation errors report field paths and rules without including raw user values.

`outfit_failed.json` shows a terminal failure envelope. It does not implement
retry behaviour: **returning that dictionary completes a BullMQ execution**.
The future consumer must raise on retryable failures so BullMQ retries them;
the backend distinguishes the envelope's domain status from BullMQ's queue state.

## Next implementation steps

1. Real adapters and handlers for the pending job types, using `ObjectStorePort` for assets and
   deleting body photos (`photosDeleted: true`).
2. ~~Replace the mock scorer behind `outfit:recommend`~~ (done, BL-106).
3. Platform side (not changed here): `QueueEventsListener` listens to `garment`, `body`, `avatar` and
   `outfit`, so results from the `catalog` queue would not be persisted.

## Running in Docker

```bash
cp .env.example .env                  # then fill in; .env is gitignored
docker compose up --build             # local Redis + worker (debug routes on)
docker compose --profile fim up       # plus the standalone FIM on :8001
```

`Dockerfile.worker` and `Dockerfile.fim` build on `python:3.12-slim` and run as an unprivileged user.
`docker-compose.prod.yml` is Droplet B: no Redis (Upstash), no published ports, log rotation, and
Compose refuses to start if a required variable is empty. The heavy AI dependencies are opt-in:
`--build-arg INSTALL_AI=true`. To test against a locally running platform, point both at the same
Redis and `QUEUE_PREFIX`, and set the same `INTERNAL_SERVICE_SECRET`.
