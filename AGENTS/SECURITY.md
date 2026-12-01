# Séréndeva AI — Security

> Threat model, rules and operational controls for the AI engine. The platform's `AGENTS/SECURITY.md` covers auth, API and database security; this document covers what is specific to a **queue-consuming worker that holds a storage credential and processes sensitive photos**.

---

## 1. What We Are Protecting

| Asset | Sensitivity | Where it passes through the worker |
|---|---|---|
| Body photos (front/side) | **Highest** — biometric-adjacent; deleted after use | R2 read → memory → R2 delete |
| Body measurements | High — personal health-adjacent data | Computed in memory → result envelope |
| Garment photos and renders | Medium | R2 read/write |
| Style/preference snapshot (outfit job) | Medium | Job payload |
| `INTERNAL_SERVICE_SECRET` | Critical — forges callbacks | Env var |
| R2 worker credential | Critical — bucket access within its prefixes | Env var |
| Provider API keys (Anthropic, Replicate) | High — cost and abuse | Env var |

---

## 2. Trust Boundaries

```
 Internet / clients  ✗ no path to the worker
        │
 ┌──────┴─────────┐   trusted-but-verified   ┌──────────────────┐
 │ serendeva-api  │─────── BullMQ ──────────▶│ serendeva-ai     │
 └────────────────┘   (Redis ACL/TLS)        │  (this repo)     │
                                             └──┬────────┬──────┘
                                  scoped creds  │        │ outbound only
                                                ▼        ▼
                                           Cloudflare R2   Claude / Replicate
```

- **Inbound to the worker:** only Redis job messages (we connect out to Upstash) and health probes. There is no public listener.
- **A job message is not trusted.** It comes from our own API, but the worker still validates it against the schema, checks the version, and treats object keys as untrusted input (§4).
- **Outbound:** Upstash Redis (TLS), R2, model providers, and optionally the platform callback.

---

## 3. The Two Hard Rules

1. **The worker has no database access.** No driver in `requirements.txt`, no connection string in any env file, no import of one. A worker compromise therefore cannot read or alter accounts, wardrobes or measurements stored by the platform.
2. **The worker has no client-facing surface.** No route a mobile/web client can call; the only listener serves health probes and is not published beyond the host in production. Debug routes are gated by `DEBUG_ROUTES_ENABLED` and **must be `false` in every deployed environment**. `docker-compose.prod.yml` sets no published ports.

---

## 4. R2 Access

### 4.1 Credential scope

- A **dedicated** R2 API token for the worker, restricted to the platform's bucket, with object read/write/delete limited to `users/*`, `vendors/*`, `tmp/*`.
- It cannot list or touch `public/*` or any other prefix; it cannot administer the bucket.
- It is **not** the API's credential. The API's credential and the worker's must be separate so either can be rotated alone.
- **R2 cannot scope a token to a folder**, only to whole buckets, so the prefix limit above is enforced by `R2ObjectStore` (§4.2), not by R2. The platform's decision `docs/decisions/worker-bucket.md` makes it real with **two buckets and two worker tokens**: the worker's own bucket (`R2_BUCKET_NAME`, read and write) and the platform's assets bucket (`R2_ASSETS_BUCKET_NAME`, **read only**, its own credential, different from the first). With both configured the worker never writes to the assets bucket: every write and delete goes to its own bucket and the platform copies the results across after checking they belong to the job. `R2ObjectStore` reads `users/` and `vendors/` keys from the assets bucket and `tmp/` keys (body photos, staged by the platform) from its own. Settings that name the same bucket or the same access key for both are refused at start-up. **What stays open:** the read-only token can still read the whole assets bucket.

### 4.2 Defence in depth in code

`R2ObjectStore` re-checks every key before calling R2:

- Must start with `users/`, `vendors/` or `tmp/`.
- Must not contain `..` segments or a leading `/`.
- Violations raise a domain error and are never retried.

Do not bypass this by building keys from user-provided strings; derive keys from validated ids in the payload (`userId`, `garmentId`) and constants.

### 4.3 Keys are identifiers, not secrets — but still sensitive

Keys embed user ids. Treat them as sensitive in logs and error messages (§6), even though they are not credentials.

### 4.4 No signed URLs

The worker never asks for, stores or forwards a signed URL. Jobs reference keys; the platform signs when a client needs access. This also avoids URL expiry bugs in long jobs.

---

## 5. Queue & Message Security

- **Transport:** `rediss://` (TLS) to Upstash in production. Plain `redis://` is for local Docker only.
- **Credentials:** the Redis URL comes from env; use a token scoped to the queue keys if the provider supports it.
- **Prefix isolation:** use a distinct `QUEUE_PREFIX` per environment (dev / staging / prod) on shared Redis, so one environment's worker can never consume another's jobs.
- **Validation:** every message is validated against the pinned schema; invalid ⇒ `PermanentJobError` ⇒ no retry storm.
- **Version gate:** a different **major** contract version is answered with `CONTRACT_VERSION_MISMATCH` instead of being processed with wrong assumptions.
- **No eval-like behaviour:** never `eval`, `exec`, `pickle.loads` or `yaml.load` on message content. Payload fields are data.
- **Size:** the platform bounds payloads; do not rely on it for memory safety — large image decoding must have size/dimension limits (§7).

---

## 6. Logging & Error Hygiene

Applies everywhere, including exception handlers.

| Never in logs / error messages | Allowed |
|---|---|
| Job payload, snapshot contents | `jobId`, `traceId`, job type, queue |
| R2 keys, signed URLs | Attempt number, durations, counts |
| Measurements, image bytes | Contract error **codes** |
| Tokens, secrets, connection strings | Exception **type** name |
| Provider responses / prompts with user data | Model/adapter version |

Result `error.message` strings are fixed per code. The platform stores and logs them; they must not carry anything an operator should not see.

---

## 7. Hostile or Broken Inputs

User-uploaded photos are attacker-controlled bytes, decoded by native libraries.

- Enforce maximum file size and pixel dimensions **before** full decode (decompression bombs).
- Decode with pinned, maintained libraries (Pillow, OpenCV); keep them patched.
- Run inference in the worker's unprivileged container (§9); a decoder exploit is then confined to it.
- Treat a malformed image as `INPUT_ASSET_MISSING`/low-confidence, not as a crash: the worker must stay alive.
- Time-box every pipeline stage so a pathological image cannot hold a concurrency slot indefinitely.
- Validate numeric outputs (finite, within physical ranges) before returning; never return NaN/Inf.

---

## 8. The Signed Callback

- Algorithm: `hex(HMAC-SHA256(INTERNAL_SERVICE_SECRET, "${timestamp}.${rawBody}"))`, headers `X-Serendeva-Signature` and `X-Serendeva-Timestamp`.
- Sign the **exact bytes** that are sent (serialise once, sign, send the same bytes).
- The platform verifies with a timing-safe comparison and rejects timestamps more than 300 s old/new, defeating replay. Keep NTP on Droplet B.
- The client refuses to sign with an empty secret.
- The secret is long, random, and different per environment. Rotation: set the new value on both sides in one deploy window (the platform may accept both during rotation — coordinate in the platform repo).
- The callback URL is built from `PLATFORM_API_URL`. In production that is a private/known address of Droplet A; never take a callback target from a job payload.

---

## 9. Container & Host Hardening

Implemented in `Dockerfile.worker` / `docker-compose.prod.yml`:

- Base image `python:3.12-slim`; multi-purpose build arg keeps heavy AI libs out of the default image.
- **Runs as uid 10001**, not root.
- `.dockerignore` keeps `.env*`, `.git`, tests, docs and key material out of the image; `.gitignore` keeps them out of the repo.
- No published ports in production; only outbound connectivity is needed. Restrict inbound at the droplet firewall to SSH from known addresses.
- CPU/memory limits (4 vCPU / 8 GB) so a runaway job cannot starve the host.
- Log rotation so logs cannot fill the disk.
- Secrets are injected via env at deploy time (compose `environment` or an env file with `0600`), never baked into the image.

Recommended additions (not yet implemented): read-only root filesystem with a `tmpfs` for `/tmp`, `no-new-privileges`, dropped capabilities, and image scanning in CI.

---

## 10. Dependency & Supply Chain

- Pin exact versions (`==`). Review changelogs on upgrade, especially for `bullmq`, `boto3`, `pydantic`, image libraries.
- Add a dependency only with a stated reason; prefer well-maintained, widely used packages.
- The vendored schema is data, but it drives code generation: only replace it with a file produced by the platform's build, and verify `source.json` hashes (the generator enforces it).
- Never `pip install` from an unreviewed URL or a package suggested in a job payload or a log.

---

## 11. Secrets Handling

| Secret | Dev | Production |
|---|---|---|
| `INTERNAL_SERVICE_SECRET` | any local value, matched to the local API | random ≥ 32 bytes, shared only with Droplet A |
| `R2_ACCESS_KEY_ID` / `R2_SECRET_ACCESS_KEY` | a personal dev bucket token | worker-scoped token |
| `ANTHROPIC_API_KEY`, `REPLICATE_API_TOKEN` | personal keys with low spend limits | production keys with spend caps and alerts |
| `REDIS_URL` | local container | Upstash `rediss://` URL |

- Never commit `.env`; the `.gitignore` allows only `.env.example`, which must contain placeholders only.
- Never paste a secret into an issue, PR, log, chat, or commit message. If one leaks, **rotate it** — deletion from history is not enough.
- When writing docs or tests, use obviously fake values.

---

## 12. Incident Basics

| Event | First actions |
|---|---|
| R2 credential suspected leaked | Revoke the token in Cloudflare, issue a new scoped one, redeploy; review R2 access logs; the platform's other credentials are unaffected |
| `INTERNAL_SERVICE_SECRET` leaked | Generate a new one; deploy to both repos together; the old secret stops working immediately |
| Provider key leaked | Revoke at the provider, rotate, check usage |
| Worker host compromised | Stop it (the queue buffers jobs), rotate every secret it held, redeploy from a clean image; no database exposure by design |
| Poison message flood | Messages fail permanently without retry; investigate the producer on the platform side |

---

## 13. Pre-Deploy Security Checklist

- [ ] `DEBUG_ROUTES_ENABLED=false`; no ports published
- [ ] `rediss://` URL and an environment-specific `QUEUE_PREFIX`
- [ ] Worker-scoped R2 token, not the API's
- [ ] `INTERNAL_SERVICE_SECRET` set and equal to the API's
- [ ] No secret in the image, repo, logs or compose files committed to git
- [ ] Container runs as non-root; limits applied
- [ ] Dependency versions pinned and reviewed
- [ ] Logs reviewed for keys, payloads and measurements
