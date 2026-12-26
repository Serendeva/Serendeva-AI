# 0003. Background removal: BiRefNet, with U²-Netp as the fallback

**Decided 2026-12-21** by Chamath (BL-099). It replaces the background-removal row of [decision 0001](0001-phase-1-providers-and-dependencies.md), which chose U²-Netp and listed "U²-Netp quality on real garment photos" as not verified. That check has now been run, and U²-Netp fails it on the photos users will actually take.

## Decision

- **`BACKGROUND_REMOVER_ADAPTER=birefnet`** (the default): BiRefNet, the `ZhengPeng7/BiRefNet_512x512` checkpoint, through its ONNX export `onnx-community/BiRefNet_512x512-ONNX` pinned to commit `b0b30af` (MIT, fp32, 940 MB). Run directly with `onnxruntime`, Pillow and numpy, like U²-Netp. No new dependency, no hosted service, no photo leaves the container. Adapter: `worker/adapters/birefnet/`.
- **`BACKGROUND_REMOVER_ADAPTER=u2netp`**: the existing U²-Netp adapter, kept unchanged as the fallback for a box that cannot give the worker the memory below.
- The weights are **mounted, not baked** (940 MB), like FashionCLIP. `scripts/fetch_model_weights.py` downloads them with the others; U²-Netp stays baked into the image.
- The adapter runs **one inference at a time**, even with the `garment` queue's concurrency of 2. A second job waits for its turn instead of doubling the memory.

**What the server needs:** about **3.5 GB** for BiRefNet (3.0 GB peak in the comparison, 3.5 GB through the adapter itself; the file is under 1 GB of that, the rest is the network's activations), on top of the worker's other models. Two photos sent at once still peaked at 3.5 GB: the second waited for the first. The production compose file gives the worker 8 GB.

## Why

U²-Netp's cut-outs are as good as BiRefNet's on clean shop photos, but they break on the photos a user takes at home: a garment on a patterned bedsheet, on a carpet, or on a hanger in a room. A broken cut-out is not only ugly: it is saved in the wardrobe and is what the colour extraction and the classifier read, so a grey blazer with carpet left around it gets a reddish colour.

## Evidence

Two runs of the same comparison script (`compare.py`, outside the repository), in the worker image (`serendeva-ai-worker:develop`: onnxruntime 1.31.1, Pillow 11.0.0, numpy 2.5.4) on an Apple M4 under Docker (4 threads per model, 7.7 GB for Docker). U²-Netp was run with the production adapter's own `cut_out`; the others with the pipeline this adapter now implements. Peak memory is the whole process (Python, onnxruntime and the model). The photos are not committed (they were collected for this test, and some show people).

**Round 1, 10 shop photos (models on a person, flat lays):** a first cut of the four candidates.

| Model | Median per photo | Peak memory | Result |
|---|---|---|---|
| U²-Netp | 0.23 s | 0.3 GB | Left a ghost of a dream-catcher beside a model's head; turned jeans half transparent; kept a wall shadow |
| BiRefNet-Lite (1024) | 9.0 s | 6.4 GB | Clean, but no better than the 512 checkpoint, and twice its cost |
| **BiRefNet 512** | **3.8 s** | **3.0 GB** | Clean on all ten |
| BEN2 Base (1024) | about 18 s | not measured | Docker's VM ran out of memory during the run; dropped |

**Round 2, 100 photos: 59 flat lays, 29 on hangers, 8 on mannequins, 4 on people**, many of them taken at home on beds, carpets and in rooms. Each file name carries the true category, so FashionCLIP (`fashion-clip@7e3ba62`) was scored on the original and on each cut-out.

| | Original photo | U²-Netp | **BiRefNet 512** |
|---|---|---|---|
| Median / slowest per photo | – | 0.19 s / 3.2 s | 4.0 s / 17.1 s |
| Peak memory | – | 0.5 GB | 3.0 GB |
| Load time | – | 0.03 s | 2.9 s |
| Failed (no garment found) | – | 0 | 0 |
| FashionCLIP right | 86 / 100 | 83 / 100 | **87 / 100** |
| Kept without asking (confidence ≥ 0.6) | 46 | 49 | **53** |
| Wrong and kept | 3 | 4 | 3 |
| Broken cut-outs, checked by eye | – | **6** | 0 |

The six broken U²-Netp cut-outs were found by comparing the two masks (overlap below 0.85; the median overlap was 0.99) and then looking at each one:

- a grey hoodie on a hanger: **only its yellow waistband was kept**, the rest of the hoodie was thrown away;
- a blazer on a red patterned carpet: holes in the blazer, pieces of carpet kept;
- a hoodie on a cartoon bedsheet: holes, and pieces of the bedsheet kept;
- a striped sweater and a leather jacket on hangers in a room: ragged edges, parts of the sleeves lost;
- a dress on a lit stage: see-through pieces of the stage kept.

BiRefNet cut all six out cleanly. On the other 94 the two masks are close to identical.

## Rejected

| Option | Why not |
|---|---|
| Keep U²-Netp only | 6 broken cut-outs in 100, all on the home photos the app is for |
| BiRefNet-Lite at 1024 | Same quality as the 512 checkpoint on these photos, 2.4 times slower and twice the memory |
| BEN2 Base | 18 s a photo, and the run ran out of memory |
| **U²-Netp first, BiRefNet only when U²-Netp looks broken** | Tested on the same 100 photos: re-running with BiRefNet when U²-Netp kept under 10 % of the picture or more than 12 % of what it kept was half transparent sent 7 photos to BiRefNet and caught 5 of the 6 broken ones (it missed the striped sweater). It saves time but **not memory** (the box still needs BiRefNet's 3 GB), the thresholds were tuned on the very photos they were tested on, and real home photos would send many more than 7 % to BiRefNet. Two models and two thresholds to maintain for a speed gain nobody waits for: garment processing runs in the background |
| `rembg`, a hosted API | Decision 0001, unchanged |

## Adapter check

The adapter (`BiRefNetBackgroundRemover`) was run on ten of the photos, the six hard ones and four easy ones: every cut-out matched the comparison's (mask overlap 1.000), 3.1 to 4.1 s each, load 3.9 s including the SHA-256 check. Its opt-in test (`tests/worker/test_birefnet_real.py`) passes with the pinned file.

## Not solved (next steps)

- **A person wearing the garment.** BiRefNet, like every salient-object model, keeps the whole person. That needs a garment segmenter (a clothes-segmentation model, or a detector plus SAM). Planned separately; this decision does not cover it.
- **Hangers and mannequin stands.** BiRefNet sometimes keeps a hanger's hook or a stand, because they are part of the object in front of the background. Same next step.

## Not verified

- **Speed and memory on the deploy server.** The numbers are an Apple M4; a cloud CPU is slower. The adapter's timeout is 120 s (the slowest photo took 17 s here; the platform's stale-job sweep is 15 minutes). Measure on the box before relying on the 3 GB figure (BL-120).
- The whole worker's peak memory with BiRefNet, FashionCLIP and MediaPipe loaded together (only the adapter alone was measured).
- The fp16 export of the same checkpoint (half the file) was not tried; on CPU, onnxruntime often runs fp16 no faster.
- The licences of BiRefNet's training data (the code and the weights are MIT).
- A real `garment:process` run on the integration rig with BiRefNet. The rig's weights folder needs the new file first (`docker compose run --rm weights`); without it the worker stops at start-up and names `birefnet-512@b0b30af`.
