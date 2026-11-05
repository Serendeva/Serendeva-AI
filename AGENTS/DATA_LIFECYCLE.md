# Séréndeva AI — Data Lifecycle

> What the AI worker must do with user data: where it may exist, how long, and what it must delete and attest. The retention policy itself is owned by the platform (`serendeva-platform/AGENTS/DATA_LIFECYCLE.md`); this document is the **worker's share** of it.

---

## 1. Principles

1. **Minimise.** The worker keeps nothing between jobs. No database, no local cache of user content, no persistent volume for user data.
2. **Delete the most sensitive data first.** Body photos are deleted as soon as the measurement is computed, not when the account is deleted.
3. **Attest.** The worker states what it deleted (`photosDeleted: true`) so the platform can record it. The platform's retention sweep is a backstop, not the plan.
4. **Idempotent.** Deleting something already deleted is success. Writing the same output twice is harmless.
5. **No copies.** Never write user content to logs, analytics, error trackers, temp files outside the container's tmp, or a third-party service that is not the processing provider named for that job.

---

## 2. Body Photos (`body:measure`)

| Step | Worker action | Notes |
|---|---|---|
| 1 | Read front/side photo keys from the payload | Keys, never URLs |
| 2 | Download into memory | No disk if avoidable; if a library needs a file, use the container tmp and remove it in a `finally` |
| 3 | Detect landmarks, calibrate scale, compute measurements | Entirely local; photos are **not** sent to any third-party model |
| 4 | **Delete the photo objects from R2** | Before building the success result |
| 5 | Return the result with `photosDeleted: true` | Only set `true` if the deletes actually succeeded |

Rules:

- **If the deletion fails, the job must not report `photosDeleted: true`.** Either retry the delete, or fail retryably so the re-run deletes. Do not swallow the error.
- **On any failure path** (landmarks not found, calibration failed), the photos are still sensitive. For a non-retryable failure the photos should still be deleted before returning the failure; for a retryable failure leave them so the retry can read them, and make sure the **final** attempt cleans up.
- Delete is idempotent: a `NoSuchKey` on delete is success.
- Photos live under `tmp/body-photos/{userId}/{jobId}/{front|side}` (a 24 h lifecycle prefix; the key, including its extension, comes from the payload). The retention sweep on the platform side catches anything the worker could not delete (for example the worker crashed after computing results).
- **Measurements are not stored by the worker.** They are returned in the result; the platform persists them.
- Pose/landmark models run in-process. Do not add a hosted vision API for body photos without an explicit decision and a privacy review.

---

## 3. Garment Photos (`garment:process`, `garment:generate-3d`)

- The original is uploaded by the client directly to R2 (signed URL, issued by the platform). The worker reads it by key.
- Outputs are written to deterministic keys under the garment (`processed.png`, `thumb.webp`, `model.glb`). Overwriting on re-run is intended.
- The worker **does not delete originals**; the platform decides the lifecycle of garment media (account deletion removes the whole prefix).
- Third-party processing (Claude vision for classification, Replicate for 3D) is permitted for garment images **only** through the adapter for that provider, with the provider's retention terms understood. Never send body photos there.
- Failed or abandoned intermediate files are written under `tmp/` (lifecycle-expired) rather than the user's permanent prefix.

---

## 4. Avatar (`avatar:generate`, `avatar:render-try-on`)

- `avatar:generate` inputs are the measurement values in the payload **and, in the photo-based flow, `bodyPhotoKeys`** (front, then side, under `tmp/body-photos/`). When photo keys are present the §2 rules apply to this job: delete the photos, never report `photosDeleted: true` unless the deletes succeeded, and delete them on non-retryable failure paths too. The measurements-only flow sends `bodyPhotoKeys: null` and `photosDeleted` is then `true` trivially (nothing was held).
- `avatar:render-try-on` inputs are keys only (avatar mesh, garment images/meshes).
- Final `model.glb` / `thumb.webp` are written **last** (`CONTRACTS_AND_EVENTS.md` §6). Nothing after them can fail.
- Try-on renders go to `users/{userId}/outfits/{outfitId}/try-on/{jobId}/` (`preview.webp`, `scene.glb`, `thumb.webp`). The platform only accepts keys inside that folder and removes superseded render folders itself (its `assets:sweep-orphans` job), so the worker does not manage their lifetime.
- The avatar's final keys are `users/{userId}/avatar/{avatarId}/model.glb` and `thumb.webp`.
- Re-running regenerates the same keys; it must not leave behind earlier partial files.

---

## 5. Outfit Recommendation (`outfit:recommend`)

- Input is a snapshot in the payload (garments, preferences, weather, recent outfits). The worker stores nothing and calls no external service in the current implementation (the FIM runs in-process).
- If a future scorer calls an external LLM, the prompt must be built from the **minimum** attributes needed (categories, colours, occasion), not names, ids, or free-text profile content.
- Result contains garment ids from the snapshot and scores/reasoning; `reasoning` must not quote the user's personal data.

---

## 6. Account Deletion & Retention (platform-driven)

The worker does not implement account deletion. For context:

- The platform deletes DB rows and removes R2 prefixes for the user.
- A platform-side worker (the API-internal `platform` queue) is responsible for retention sweeps; see the platform's `DATA_LIFECYCLE.md` for what it covers.
- The worker must therefore **tolerate vanishing inputs**: a key that existed at enqueue time can be gone at run time (user deleted the account or the item). Map that to `INPUT_ASSET_MISSING` (non-retryable), not a crash.

---

## 7. Where User Data May Exist Inside the Worker

| Location | Allowed? | Rule |
|---|---|---|
| Process memory during a job | Yes | Released when the handler returns; no module-level caches of user content |
| Container tmp dir | Only if a library requires a file | Delete in `finally`; never in the repo or a mounted volume |
| Redis (job payload/return value) | Yes (it is the contract) | Retention of finished jobs is the platform's queue configuration (verify there); never put image bytes in a result |
| Logs | **No** | See `SECURITY.md` §6 |
| Database | **No** (none exists) | — |
| Third-party processors | Only the provider adapter for that job type | Document the data sent and the provider's retention |
| `redis_data` volume (local compose) | Dev only | Contains job payloads — it is why it is a dev-only named volume and not committed |

---

## 8. Worker Obligations Checklist (per handler)

- [ ] Reads only keys named in the payload; rejects anything outside `users/ vendors/ tmp/`
- [ ] Holds no user data after returning
- [ ] Body photos deleted before success; `photosDeleted` truthful
- [ ] Re-runnable: same input ⇒ same output keys, no duplicates, no leaked partials
- [ ] Missing input ⇒ `INPUT_ASSET_MISSING`, not an unhandled exception
- [ ] Third-party calls send the minimum necessary data and only via the named adapter
- [ ] Logs and error messages free of keys, payloads and measurements
