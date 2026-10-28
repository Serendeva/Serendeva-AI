# BullMQ contract integration

The AI worker must read the job envelope emitted by `serendeva-platform` and
return a result envelope that its existing result listener accepts. This document
covers the first integration step: the Python contract boundary for
`outfit:recommend`. It does not start a Redis connection or run inference.

## Current status

As of 2026-10-27, contract version **1.2.0** is pinned and the offline contract
checks are implemented. The BullMQ consumer, FIM input/output mapping, retries
and a real NestJS-to-Python round trip are the next steps. The existing HTTP
schemas and mock use cases are unchanged.

## Source and generated files

The platform owns the Zod contract. Its generated
`packages/types/schema/contracts.schema.json` is copied byte-for-byte into
`shared/contracts/platform.schema.json`. This is a vendored versioned artifact,
not an import of backend source code. The worker can run without a platform
checkout.

`shared/contracts/source.json` records the platform commit, contract version and
SHA-256 hash of the artifact. `scripts/generate_contract_models.py` uses the
pinned artifact to generate `shared/contracts/generated.py`; do not edit that
Python file manually. Currently only the two envelopes and outfit data/result
schemas are generated. The full schema artifact is retained for later job types.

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

## Next implementation step

Add a consumer and dispatcher under `worker/jobs/`, using the same `REDIS_URL`,
Redis database and `QUEUE_PREFIX` as the backend. Wire the handler into the
existing mock-backed FIM and map its current HTTP-oriented schemas to these
queue contracts. Verify locally before using a shared or production queue.
