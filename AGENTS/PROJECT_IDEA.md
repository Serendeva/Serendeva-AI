# Séréndeva AI — Project Idea

> What the AI engine is for and where it is going. The product vision (users, wardrobe, avatar, marketplace) is in `serendeva-platform/AGENTS/PROJECT_IDEA.md`; this document is the AI half of it.

---

## 1. Product in One Paragraph

Séréndeva is a digital wardrobe and fashion-intelligence app. Users photograph their clothes, scan their body once, see themselves on a 3D avatar, get outfit suggestions that fit their wardrobe, the weather and their style, and (later) shop from vendors with size recommendations. The AI engine is the part that **understands images and fashion**: it turns a photo into a structured garment, photos into measurements, measurements into an avatar, and a wardrobe into outfits.

---

## 2. What the AI Engine Does

| Capability | Job type | What the user gets | Status |
|---|---|---|---|
| Digitise a garment | `garment:process` | Clean cut-out, category, colours, pattern, material, tags | Pending |
| 3D garment | `garment:generate-3d` | A `.glb` they can put on the avatar | Pending |
| Body measurement | `body:measure` | Measurements from two photos + a reference object; photos then deleted | Pending |
| Avatar | `avatar:generate` | A 3D body from the measurements | Pending |
| Virtual try-on | `avatar:render-try-on` | Render of garments on the avatar | Pending |
| Outfit suggestions | `outfit:recommend` | Ranked outfits, each with a reason | **Built** (mock scorer) |
| Vendor catalog processing | `catalog:process` | Vendor products normalised for browsing/recommendation | Stage 2, pending |

The engine never decides *whether* something may be done (quota, ownership, auth) — the core backend does. The engine decides *how well* it is done.

---

## 3. Why It Is a Separate Repo and Host

- **Different runtime:** Python and heavy ML/CV libraries versus a TypeScript monorepo.
- **Different scaling and cost profile:** CPU/RAM/GPU bound and bursty, deployed on its own droplet, restarted independently, replaceable by GPU later.
- **Different risk profile:** it processes the most sensitive images, so it gets **no database and no client exposure** — a compromise cannot reach accounts.
- **Failure isolation:** if it is down, the rest of the app works and AI jobs wait in the queue.
- **Independent iteration:** models change weekly; the API does not.

The cost of the split is the contract, which is why it is versioned, schema-generated and tested (`CONTRACTS_AND_EVENTS.md`).

---

## 4. Design Philosophy

1. **Boundary first.** Everything crosses the queue as a validated, versioned message.
2. **Ports and adapters.** Any model or provider can be replaced by writing one adapter.
3. **Real or nothing.** No fabricated results in production paths; unhandled job types wait.
4. **Privacy by construction.** Delete sensitive inputs at the earliest moment, attest it, log nothing sensitive.
5. **Re-runnable.** At-least-once delivery is assumed everywhere.
6. **Start with managed APIs, move toward owned models** as data and budget justify (three phases below).
7. **Explainable.** Every recommendation carries a human-readable reason (SRS NFR-28).

---

## 5. Three Phases of Intelligence

| Phase | Approach | Examples | Why |
|---|---|---|---|
| **1 — Launch** | Managed APIs and light libraries | Claude Vision classification, MediaPipe landmarks, rule-based outfit scoring, Replicate for 3D | Ships fast; quality good enough; little infrastructure |
| **2 — Own the stack** | Open-source models on our hardware | FashionCLIP embeddings, SAM background removal, Polyvore-GNN scoring, SMPL-X body model | Lower marginal cost, more control, offline capability |
| **3 — Own the data** | Models trained on our users' data | Custom compatibility/style models fine-tuned on feedback | Differentiation; needs scale and consent |

Each step is intended to be an adapter swap behind an unchanged port.

---

## 6. Roadmap for This Repo

Ordered by dependency (a later item needs the earlier ones):

1. **Done:** contract alignment, queue consumer, dispatcher/retry protocol, `outfit:recommend` handler (mock scorer), R2 adapter (not yet run against a real bucket), signed-callback client, Docker/compose, local end-to-end verification, `AGENTS/` docs.
2. **Groundwork:** wire the object store, run it against a real bucket, replace the pre-contract ports with typed ones, add platform-shaped fixtures and CI (`HANDLER_GUIDE.md` §2).
3. **`garment:process`:** background removal + classification (Claude adapter), thumbnails, tests, rig run. The platform already enqueues it on every upload and listens to the `garment` queue, so this is the first user-visible blocker.
4. **Real recommendation:** replace `MockScorer` with the rule-based scorer (slot-aware combinations, colour harmony, occasion/season/weather match, preferences, diversity, wear-recency), real `reasoning` text, a real `modelVersion`. Needs a wider recommender port.
5. **`avatar:generate`:** the live avatar flow, photo-based or measurements-based: MediaPipe landmarks, a Phase 1 mesh builder, photo deletion with the `photosDeleted` attestation, final objects written last.
6. **`avatar:render-try-on`:** provider-backed try-on render (needs 3 and 5).
7. **`garment:generate-3d`** (optional, behind a platform flag), **`catalog:process`** with Stage 2 (needs the platform's vendor module and a `catalog` listener).
8. **`body:measure`:** the platform now produces it (`POST /users/me/body-metrics/detect`, platform PR #99, merged 2026-11-01) and listens to the `body` queue, so a photo measurement request waits in the queue until this handler exists. Share the landmark adapter with `avatar:generate`.
9. **Phase 2 models**, observability, Droplet B hardening.

Per-job build plans: [`HANDLER_GUIDE.md`](./HANDLER_GUIDE.md). The authoritative status is `PROGRESS.md`.

---

## 7. Success Measures

| Area | Measure |
|---|---|
| Reliability | ≥ 99% of jobs end in a terminal state within the platform timeout when the worker is healthy; zero lost jobs across redeploys |
| Latency | Outfit job p95 within a few seconds on CPU; garment processing within the UX budget agreed with the app |
| Quality | Classification accuracy and recommendation acceptance rate tracked per `modelVersion` |
| Privacy | 100% of `body:measure` successes have `photosDeleted: true`; no sensitive data found in log audits |
| Cost | Per-job provider and compute cost tracked; Upstash command usage within plan |

---

## 8. Glossary

| Term | Meaning |
|---|---|
| FIM | Fashion Intelligence Model — the outfit scoring/ranking service in `fim/` |
| Envelope | The versioned JSON wrapper around every job input and result |
| Contract | The Zod-defined, JSON-Schema-exported shapes both repos obey |
| Port / Adapter | Interface the application needs / implementation of it for a provider |
| Job type | BullMQ job name, e.g. `outfit:recommend` |
| Droplet A / B | Platform host / AI worker host |
| Snapshot | The user/wardrobe data the API embeds in a job so the worker needs no database |
| Commit point | The final R2 write after which nothing can fail |
