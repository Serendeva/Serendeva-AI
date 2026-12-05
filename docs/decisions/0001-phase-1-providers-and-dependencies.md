# 0001. Phase 1 providers, budget and dependencies

**Decided 2026-12-05** by Claude Code, on the owner's instruction ("brainstorm and decide, best suit for us, always go for free paths or low costs"). They answer the owner-decision cards BL-124 and BL-125. This is a proposal that is in force until the owner or the team changes it; none of it is code yet.

**Rule used:** free first, then low cost. Where a free choice is non-commercial only, it is marked **launch blocker**: fine for the university project and demos, to be replaced or re-licensed before any commercial launch.

## 1. Decisions (BL-124)

| Area | Decision | Cost | Why |
|---|---|---|---|
| Garment classification | **Claude Haiku 5.5** through the `anthropic` SDK, on the cut-out only (no ids) | $0.10 per million input tokens, $0.50 per million output (prompts up to 100k tokens). Per image this is an estimate, well under one cent; the image-token formula was not checked | Already the documented Phase 1 choice. A local classifier needs PyTorch (Phase 2) |
| Background removal | **Local U²-Netp** (a 4.6 MB ONNX model) run directly with `onnxruntime`, Pillow and numpy. **Not the `rembg` package.** Weights are baked into the image with a pinned checksum, never downloaded at runtime | $0 per image | No per-image cost and no photo leaves the container. `rembg` is rejected, see §3 |
| Avatar mesh | **Procedural mannequin**: capsules and ellipsoids scaled to the measurements, built with numpy and `trimesh`, exported to `.glb`. **Not Open3D** | $0 | No template asset or licence to manage. SMPL-X stays Phase 2; check its licence before using it |
| Avatar scale | **`heightCm` is required** for the photo flow; the other proportions come from the landmarks relative to it | $0 | Deterministic. Estimating scale from photos alone is not reliable |
| 2D try-on | **Replicate IDM-VTON**, called over REST with `httpx` (no `replicate` SDK), behind the gate in §2 | about $0.024 per run, about 17 s on an A100 (Replicate model page) | The only hosted option already planned. **Launch blocker:** the model is CC BY-NC-SA 4.0, non-commercial only |
| 3D garment generation (`garment:generate-3d`) | **Deferred.** No free path (it needs a paid GPU) | n/a | Stage 1.5, behind a flag |
| Weather (BL-051) | **MET Norway Locationforecast**, fetched by the platform API and passed in the `outfit:recommend` payload. The worker never calls a weather service | $0 | No key; the terms name no commercial or subscription limit. Rules: an identifying `User-Agent` with the project name and a contact URL, coordinates cut to 4 decimals, obey `Expires` and `If-Modified-Since`, under 20 requests per second, credit MET Norway (CC BY 4.0), and a backend must make the calls, not the apps. Open-Meteo's free API is non-commercial only and treats apps with subscriptions or ads as commercial, so it is only a demo fallback |

### Budget

| Provider | Monthly ceiling | Enforced by |
|---|---|---|
| Anthropic | $5: one top-up, auto-reload off. The API has no free tier and the minimum purchase is $5 | Owner step in the Console. The worker logs the cost of every job |
| Replicate | $5, about 200 try-ons at $0.024. No free credit is stated on its pages | Owner step: a monthly spend limit in Replicate billing, if it offers one (not checked). The worker refuses a render whose estimate is above $0.05 |
| Everything else | $0 | n/a |

The total ceiling is **$10 a month**. The platform should also cap real try-ons per user per day (suggested 5); the platform's cache of one result per user, outfit and pose already limits repeats.

## 2. Try-on gate

IDM-VTON expects a photo of a real person. The user's body photos are deleted after `avatar:generate`, and the Phase 1 avatar is a primitive mannequin. So try-on is **not settled**: before building `avatar:render-try-on`, render the mannequin's front view, run IDM-VTON on three outfits (about $0.10 in total) and have the owner judge the result. If it is not acceptable, try-on is deferred, not shipped.

## 3. Dependencies (BL-125)

| Package | Decision | Notes |
|---|---|---|
| `anthropic` | **Approve** | The pin `0.40.0` is old; choose the version when the adapter is built |
| `Pillow` | **Approve** | |
| `scikit-learn` | **Approve** | `1.6.0` has a Python 3.12 wheel; pulls in scipy |
| `mediapipe` | **Approve, with an install rule** | `0.10.18` declares jax, jaxlib, matplotlib, `opencv-contrib-python` and others. Install it with `--no-deps` plus `absl-py`, `attrs`, `flatbuffers`, `numpy<2`, `protobuf<5,>=4.25.3`, `opencv-python-headless` and `matplotlib` (its drawing helpers import it). That keeps jax and a second OpenCV out of the image |
| `opencv-python-headless` | **Approve** | |
| `onnxruntime` | **Approve (new)** | MIT; replaces `rembg` |
| `trimesh` | **Approve (new)** | MIT; needs only numpy for `.glb` export; replaces Open3D |
| `open3d` | **Reject** | A 400 MB wheel. The pinned `0.18.0` has no Python 3.12 wheel (`0.20.0` has) |
| `rembg` | **Reject** | 30 packages including numba, llvmlite, scikit-image and scipy, and the current release needs numpy 2.3 or newer, which the pinned `mediapipe` (numpy below 2) rules out |
| `replicate` (SDK) | **Reject** | The REST API through `httpx`, already a dependency, is enough |
| `@sentry/nextjs` (web) | **Approve** | Free Developer plan: 1 seat, 5k errors, 5M spans, 50 replays. Only one person sees the dashboard. No personal data (`sendDefaultPii` false, strip request bodies), session replay off |
| `@sentry/react-native` (mobile) | **Approve on conditions** | The mobile app must still start in Expo Go and on the current Expo SDK, same privacy settings. If Expo Go cannot run it, initialise it only in development builds |
| `@playwright/test`, `@axe-core/playwright` | **Approve** (recorded on issue #201 too) | Dev dependencies of `apps/web`. `@axe-core/playwright` is MPL-2.0, fine because it is never shipped |
| `@bull-board/api`, `@bull-board/nestjs` | **Approve** | MIT. Mounted only behind the admin guard; never public |

## 4. Verified and not verified

**Verified on 2026-12-05**, in a `python:3.12-slim` container and from the vendors' pages:
- PyPI: `open3d==0.18.0` has no cp312 wheel; `mediapipe==0.10.18` has one and requires `numpy<2`; the latest `mediapipe` (1.3.0) lists `numpy` without an upper bound.
- `trimesh` and numpy alone build a mesh and export a valid `.glb` (5,376 faces, 97 KB).
- The slim `mediapipe` install above imports `PoseLandmarker`.
- One image holding slim `mediapipe`, `onnxruntime`, `trimesh`, `scikit-learn==1.6.0`, Pillow and `opencv-python-headless==4.10.0.84` on numpy 1.26.4: everything imports; 682 MB uncompressed.
- `u2netp.onnx` (4.6 MB) runs on CPU in about 0.3 to 0.4 s on a 320 by 320 input and returns a mask of the right shape, whose foreground area matched a synthetic square.
- Prices and limits: Claude pricing page, Replicate model and pricing pages, Sentry pricing page, Open-Meteo pricing and terms, MET Norway terms of service. Licences: U-2-Net repository Apache-2.0, `rembg` MIT, `onnxruntime`, `trimesh`, the Sentry SDKs and `@bull-board` MIT, Playwright Apache-2.0.

**Not verified:**
- U²-Netp quality on real garment photos (if poor, try the larger U²-Net; also free).
- Real `mediapipe` inference (the `.task` model file was not downloaded) and the measurements it gives.
- Claude's classification accuracy, and its real cost per image.
- IDM-VTON on a mannequin render (the §2 gate).
- MET Norway's Locationforecast product page (its own caching rules); whether Replicate offers a spend limit; whether the weights' licence matches the U-2-Net repository's.
- `@sentry/react-native` in Expo Go and on the current Expo SDK.
- `mediapipe` 1.x (not tried) and Pillow `11.0.0` (the container resolved a newer Pillow).

## 5. Follow-ups (nothing here is done yet)

- `requirements-ai.txt` still pins `open3d==0.18.0`, which cannot install on Python 3.12. Replace it with `trimesh` and `onnxruntime` when the handlers are built.
- The platform must require `heightCm` for the photo avatar flow (contract and app change).
- The platform fetches and caches the weather as above, with an identifying `User-Agent`.
- The owner sets the provider spend limits in the Anthropic and Replicate consoles.
- BL-152 (image size) measures the final worker image before the first handler merges.
