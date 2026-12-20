# 0001. Phase 1 providers, budget and dependencies

**Decided 2026-12-05** by Claude Code, on the owner's instruction ("brainstorm and decide, best suit for us, always go for free paths or low costs"). They answer the owner-decision cards BL-124 and BL-125. This is a proposal that is in force until the owner or the team changes it; none of it is code yet.

**Amended 2026-12-05, later the same day.** The first version of this note chose Claude Haiku for classification and a paid Replicate try-on. That was wrong on two counts: `PROGRESS.md` (branch `feature/SEV-0-garment-process-pipeline`) already records an owner decision of 2026-11-26, "no paid API, so not Claude", with a local FashionCLIP classifier built; and the owner has since said there is no money for a paid Anthropic key. This version follows both. Paid providers (Anthropic, Replicate) are off the plan until the owner funds them.

**Rule used:** free first, then low cost. Where a free choice is non-commercial only, it is marked **launch blocker**: fine for the university project and demos, to be replaced or re-licensed before any commercial launch.

## 1. Decisions (BL-124)

| Area | Decision | Cost | Why |
|---|---|---|---|
| Garment classification | **FashionCLIP 2.0, local** (the ready-made ONNX export of `patrickjohncyh/fashion-clip`, MIT, run with `onnxruntime`, no PyTorch), on the cut-out only. Built on `feature/SEV-0-garment-process-pipeline`; weights are mounted, not baked (606 MB) | $0 | Owner decision 2026-11-26, repeated 2026-12-05. Measured on that branch: 10 photos, every category right or defensible, about 71 ms per photo, 1.9 s to load, 971 MB peak memory. A Claude adapter is **not planned**; revisit only if the owner funds it |
| Background removal | **Local U²-Netp** (a 4.6 MB ONNX model) run directly with `onnxruntime`, Pillow and numpy. **Not the `rembg` package.** Weights are baked into the image with a pinned checksum, never downloaded at runtime | $0 per image | No per-image cost and no photo leaves the container. `rembg` is rejected, see §3 |
| Avatar mesh | **Procedural mannequin**: capsules and ellipsoids scaled to the measurements, built with numpy and `trimesh`, exported to `.glb`. **Not Open3D** | $0 | No template asset or licence to manage. SMPL-X stays Phase 2; check its licence before using it |
| Avatar scale | **`heightCm` is required** for the photo flow; the other proportions come from the landmarks relative to it | $0 | Deterministic. Estimating scale from photos alone is not reliable |
| 2D try-on (`avatar:render-try-on`) | **Deferred.** No free path: every hosted option costs money, and a self-hosted model needs a GPU | n/a | If the owner funds it later, the candidate is Replicate IDM-VTON over REST with `httpx` (about $0.024 per run; **launch blocker:** CC BY-NC-SA 4.0, non-commercial only), behind the gate in §2 |
| 3D garment generation (`garment:generate-3d`) | **Deferred.** No free path (it needs a paid GPU) | n/a | Stage 1.5, behind a flag |
| Weather (BL-051) | **MET Norway Locationforecast**, fetched by the platform API and passed in the `outfit:recommend` payload. The worker never calls a weather service | $0 | No key; the terms name no commercial or subscription limit. Rules: an identifying `User-Agent` with the project name and a contact URL, coordinates cut to 4 decimals, obey `Expires` and `If-Modified-Since`, under 20 requests per second, credit MET Norway (CC BY 4.0), and a backend must make the calls, not the apps. Open-Meteo's free API is non-commercial only and treats apps with subscriptions or ads as commercial, so it is only a demo fallback |

### Budget

**$0 a month.** Nothing in the AI worker calls a paid provider. If the owner later funds one, the figures checked on 2026-12-05 were: Anthropic has no free tier and a $5 minimum purchase (Haiku 5.5 is $0.10 and $0.50 per million tokens); Replicate IDM-VTON is about $0.024 per run. Set a spend limit in the provider's console before enabling either.

## 2. Try-on gate (only if try-on is ever funded)

IDM-VTON expects a photo of a real person. The user's body photos are deleted after `avatar:generate`, and the Phase 1 avatar is a primitive mannequin. So try-on is **not settled**: before building `avatar:render-try-on`, render the mannequin's front view, run IDM-VTON on three outfits (about $0.10 in total) and have the owner judge the result. If it is not acceptable, try-on stays deferred.

## 3. Dependencies (BL-125)

| Package | Decision | Notes |
|---|---|---|
| `anthropic` | **Not needed now** | Nothing calls Claude (see §1). The commented pin in `requirements-ai.txt` stays commented. Approve again if a Claude adapter is ever funded |
| `Pillow` | **Approve** | In the base image since the imaging adapter |
| `scikit-learn` | **Approve** | `1.6.0` has a Python 3.12 wheel; pulls in scipy |
| `mediapipe` | **Approve, version chosen in decision 0002 (`1.5.0`)** | The pinned `0.10.18` requires `numpy<2` and cannot install next to the base image's `numpy==2.5.4` (pip: `ResolutionImpossible`, checked). `1.3.0` does resolve with it, but pulls `opencv-contrib-python` 5.1 and protobuf 7 and its inference was not tried. Choose the version, and whether to install it with `--no-deps`, when BL-109 is built |
| `opencv-python-headless` | **Approve** | |
| `onnxruntime` | **Approve** | MIT. Pinned `1.31.1` in the base image for FashionCLIP; the background remover would reuse it instead of `rembg` |
| `tokenizers` | **Approve** | Pinned `0.23.3` by the FashionCLIP work (owner-approved there); turns label sentences into CLIP tokens without `transformers` or PyTorch |
| `trimesh` | **Approve (new)** | MIT; needs only numpy for `.glb` export; replaces Open3D |
| `open3d` | **Reject** | A 400 MB wheel. The pinned `0.18.0` has no Python 3.12 wheel (`0.20.0` has) |
| `rembg` | **Reject** | 30 packages including numba, llvmlite, scikit-image and scipy, and the current release needs numpy 2.3 or newer, which clashes with the pinned `mediapipe` 0.10.18 (numpy below 2). The package count alone is enough to reject it |
| `replicate` (SDK) | **Reject** | The REST API through `httpx`, already a dependency, is enough |
| `@sentry/nextjs` (web) | **Approve** | Free Developer plan: 1 seat, 5k errors, 5M spans, 50 replays. Only one person sees the dashboard. No personal data (`sendDefaultPii` false, strip request bodies), session replay off |
| `@sentry/react-native` (mobile) | **Approve on conditions** | The mobile app must still start in Expo Go and on the current Expo SDK, same privacy settings. If Expo Go cannot run it, initialise it only in development builds |
| `@playwright/test`, `@axe-core/playwright` | **Approve** (recorded on issue #201 too) | Dev dependencies of `apps/web`. `@axe-core/playwright` is MPL-2.0, fine because it is never shipped |
| `@bull-board/api`, `@bull-board/nestjs` | **Approve** | MIT. Mounted only behind the admin guard; never public |

## 4. Verified and not verified

**Verified on 2026-12-05**, in a `python:3.12-slim` container and from the vendors' pages:
- PyPI: `open3d==0.18.0` has no cp312 wheel; `mediapipe==0.10.18` has one and requires `numpy<2`; the latest `mediapipe` (1.3.0) lists `numpy` without an upper bound.
- `pip install --dry-run` in `python:3.12-slim` with the base `requirements.txt` of `feature/SEV-0-garment-process-pipeline`: `mediapipe==0.10.18` fails with `ResolutionImpossible` (numpy 2.5.4); `mediapipe` 1.3.0 resolves (it would add `opencv-contrib-python` 5.1.0.95, protobuf 7.36.2 and matplotlib 3.11.2).
- `trimesh` and numpy alone build a mesh and export a valid `.glb` (5,376 faces, 97 KB).
- A slim `mediapipe` 0.10.18 install (`--no-deps` plus a few packages) on numpy 1.26.4 imported `PoseLandmarker` and sat in one image with `onnxruntime`, `trimesh`, `scikit-learn`, Pillow and `opencv-python-headless` (682 MB uncompressed). **That combination is not what the base image now pins** (numpy 2.5.4), so it is evidence for the size only.
- `u2netp.onnx` (4.6 MB) runs on CPU in about 0.3 to 0.4 s on a 320 by 320 input and returns a mask of the right shape, whose foreground area matched a synthetic square.
- Prices and limits (for the funded options only): Claude pricing page, Replicate model and pricing pages, Sentry pricing page, Open-Meteo pricing and terms, MET Norway terms of service. Licences: U-2-Net repository Apache-2.0, `rembg` MIT, `onnxruntime`, `trimesh`, the Sentry SDKs and `@bull-board` MIT, Playwright Apache-2.0.

**Not verified:**
- U²-Netp quality on real garment photos (if poor, try the larger U²-Net; also free).
- Real `mediapipe` inference (the `.task` model file was not downloaded) and the measurements it gives.
- FashionCLIP on footwear, accessories, outerwear, activewear and innerwear, and on phone photos (the branch's own list; it has not been run on real cut-outs because no remover exists).
- IDM-VTON on a mannequin render (the §2 gate); only relevant if try-on is funded.
- MET Norway's Locationforecast product page (its own caching rules); whether Replicate offers a spend limit; whether the weights' licence matches the U-2-Net repository's.
- `@sentry/react-native` in Expo Go and on the current Expo SDK.
- `mediapipe` 1.x inference (only resolved, not run) and Pillow `11.0.0` (the container resolved a newer Pillow).

## 5. Follow-ups (nothing here is done yet)

- ~~`requirements-ai.txt` still pins `open3d==0.18.0` and `mediapipe==0.10.18`.~~ Done in decision 0002: `mediapipe==1.5.0`, `open3d` removed (BL-110 adds `trimesh`).
- Background removal (BL-099, Chama's card) is the missing piece before `garment:process` can be registered; the choice above (local U²-Netp through `onnxruntime`) is a recommendation for her, not a build.
- The platform must require `heightCm` for the photo avatar flow (contract and app change).
- The platform fetches and caches the weather as above, with an identifying `User-Agent`.
- BL-152 (image size) measures the final worker image before the first handler merges.
