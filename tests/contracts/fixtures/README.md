# Contract fixtures

One job, one successful result and one coded failure per job type, all synthetic (no real users, photos,
measurements or credentials). `tests/contracts/test_fixture_catalog.py` validates every file against the
pinned schema, and `parse_job` / `parse_result` run on each of them.

**Provenance matters.** A *producer-shaped* job copies what the platform's code actually builds (field
values, key paths, which fields are null). A *contract-only* job has no producer on the platform yet: it
satisfies the schema, but nothing confirms the platform will send exactly that. Re-shape a contract-only
fixture from the real producer once one exists. Results and failures are always worker-side examples:
`modelVersion` values and sizes are made up and say so where there is a field for it.

| Job type | Files | Job provenance | Platform producer (read-only reference) |
|---|---|---|---|
| `outfit:recommend` | `outfit_job.json`, `outfit_completed.json`, `outfit_failed.json` | producer-shaped | `apps/api/src/modules/outfit/recommendation/recommendation.service.ts` |
| `garment:process` | `garment_process_job.json`, `garment_process_completed.json`, `garment_process_failed.json` | producer-shaped | `apps/api/src/modules/wardrobe/wardrobe.service.ts` |
| `avatar:generate` (photo flow) | `avatar_generate_job.json`, `avatar_generate_completed.json`, `avatar_generate_failed.json` | producer-shaped | `apps/api/src/modules/avatar/avatar.service.ts` |
| `avatar:generate` (measurements flow) | `avatar_generate_measurements_job.json` | producer-shaped | same; `mapMeasurements` drops metrics the user has not set |
| `avatar:render-try-on` | `avatar_render_try_on_job.json`, `avatar_render_try_on_completed.json`, `avatar_render_try_on_failed.json` | producer-shaped | `apps/api/src/modules/avatar/try-on/try-on-input.ts` (`buildTryOnInput`) |
| `body:measure` | `body_measure_job.json`, `body_measure_completed.json`, `body_measure_failed.json` | producer-shaped | `apps/api/src/modules/user/body-detect/body-detect.service.ts` |
| `garment:generate-3d` | `garment_generate_3d_job.json`, `garment_generate_3d_completed.json`, `garment_generate_3d_failed.json` | **contract-only** | none: the platform only ever sends `options.generate3d: false` |
| `catalog:process` | `catalog_process_job.json`, `catalog_process_completed.json`, `catalog_process_failed.json` | **contract-only** | none: the vendor module and `catalog` listener are not built |

Notes that are easy to get wrong:

- `body:measure` results carry `entityId: null`. The registry has no entity field for this job type; the
  platform keeps its own value (the user's id) on its job row.
- Photo keys under `tmp/body-photos/{userId}/{jobId}/` take their extension from the platform's
  sanitiser (`front.jpg` here). Read the key from the payload, never rebuild it.
- Failure messages here match the dispatcher's fixed text where one exists (`worker/jobs/dispatcher.py`).
