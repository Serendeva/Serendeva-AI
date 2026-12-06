# Foundation Layer — logger.py, config.py, exceptions.py

> **Note:** these three files originally lived in a flat `app/` folder.
> After restructuring into the `worker/` + `fim/` modular monolith (see
> `ARCHITECTURE.md`), `logger.py` and `exceptions.py` moved to `shared/`
> since both services use them unchanged. `config.py` split into a
> `shared/config.py` base class plus a service-specific `worker/config.py`
> / `fim/config.py` that extends it. The explanations below are otherwise
> unchanged — the reasoning still applies exactly the same way.

These three files are the base every other layer depends on. They contain
zero business logic — no clothing detection, no outfit scoring, no AI calls.
They exist to solve problems every backend project has, regardless of what
the project actually does.

Read this after `ARCHITECTURE.md`. This document explains the *how* and
*why* of these three specific files in detail.

---

## Why these three files exist before anything else

Following the build order in `ARCHITECTURE.md`, these are written first
because every layer built afterward — usecases, adapters, routes — will
import from them. Writing them first means logging, config access, and
error handling are available from the very first line of business logic
you write, instead of retrofitting them in later.

```
logger.py        → used by literally every file in the project
config.py         → used wherever a setting is needed (S3 keys, API keys, etc.)
exceptions.py     → used by usecases and adapters to signal domain errors
```

None of these three files import from each other, and none of them import
from anything else in `app/`. This is intentional — they sit at the very
bottom of the dependency graph.

---

## 1. `shared/logger.py`

### What problem it solves

Without a shared logging setup, every file would configure its own
`print()` statements or its own ad-hoc logger, resulting in inconsistent
formatting, no way to filter by severity, and no way to turn logs off in
production. `logger.py` solves this once, for the whole project.

### Spring Boot equivalent

```
Spring Boot: logback.xml configures logging once, LoggerFactory.getLogger(X.class)
             is called in every class
Séréndeva:   logger.py configures logging once, setup_logger(__name__)
             is called in every file
```

### Why it's a function, not a class

A class exists to bundle **state** with **behavior**. `setup_logger()` has
no state to remember between calls — it takes a name, builds a logger,
returns it. There is nothing to persist. Compare this to a usecase like
`DetectClothingUseCase`, which DOES need a class, because it needs to
remember its injected `classifier` and `storage` adapters across multiple
method calls.

```
Rule: does this need to remember something between calls?
  YES → class
  NO  → function
```

### The function signature explained

```python
def setup_logger(name: str, level: int = logging.INFO) -> logging.Logger:
```

**`name: str`** — required, no default. Always pass `__name__`, a built-in
Python variable every file automatically has, holding that file's dotted
module path (e.g. `"app.usecases.detect_clothing"`). This is what makes
every log line show exactly which file produced it.

**`level: int = logging.INFO`** — optional, defaults to `INFO`. Controls a
filter threshold, not what you're allowed to call. Python's logging module
defines these as increasing integers:

```
DEBUG    = 10   most verbose
INFO     = 20   normal operational messages   ← our default
WARNING  = 30   something unexpected but not broken
ERROR    = 40   something failed
CRITICAL = 50   the app is about to crash
```

Setting `level=INFO` means `logger.debug(...)` calls are silently filtered
out (10 < 20), while `.info()`, `.warning()`, `.error()` all print.

**`-> logging.Logger`** — the return type. Confirms the function hands back
Python's built-in `Logger` object, the one with `.info()` / `.warning()` /
`.error()` methods.

### Key implementation details

```python
if logger.handlers:
    return logger
```
Prevents duplicate handlers if `setup_logger()` is accidentally called more
than once for the same module name — important during FastAPI's
`--reload` development mode, which can re-import modules.

```python
handler = logging.StreamHandler(sys.stdout)
```
Logs go to stdout, never to a file. In a containerised environment (Docker,
AWS), stdout is what gets captured automatically by the platform's log
aggregation (CloudWatch, etc). Writing to a file inside a container is an
anti-pattern since the container's filesystem doesn't persist.

```python
logger.propagate = False
```
Without this, messages could bubble up to Python's root logger and print
twice if the root logger also has a handler configured.

### Usage anywhere in the project

```python
from shared.logger import setup_logger
logger = setup_logger(__name__)

logger.info("Starting clothing detection for user_abc123")
logger.warning("Claude API response took longer than expected")
logger.error("Failed to download image from S3")
```

Output:
```
2026-06-30 14:32:01 | INFO     | app.usecases.detect_clothing | Starting clothing detection for user_abc123
```

---

## 2. `shared/config.py`

### What problem it solves

Secrets (API keys, AWS credentials) can never be committed to the repo.
But the server still needs those values at runtime. `config.py` reads
them from a local `.env` file (never committed) and exposes them as a
typed, validated Python object.

### `.env` vs `config.py` — they are not the same thing

```
.env         → plain text file, holds actual secret VALUES,
               gitignored, different per developer/environment

config.py    → Python code, defines the STRUCTURE and RULES
               for what settings exist and their types,
               committed to git, contains zero secrets
```

```
.env                              config.py
──────────────────                ─────────────────────────────
DEBUG=true                   →    debug: bool = False
AWS_BUCKET_NAME=serendeva    →    aws_bucket_name: str  (required)
ANTHROPIC_API_KEY=sk-ant-.. →    anthropic_api_key: str  (required)
```

### Spring Boot equivalent

```
.env                →  application.properties (the values)
config.py            →  @Value / @ConfigurationProperties (the reading logic)
```

### `BaseSettings` vs `BaseModel`

Your schemas (`ClothingDetectRequest`, etc.) use pydantic's `BaseModel` —
which validates data you pass to it manually. `config.py` uses
`BaseSettings` instead — a specialised pydantic class that automatically
reads from environment variables and `.env` files without you passing
anything in manually.

### Required vs optional fields — same rule as schemas

```python
aws_access_key_id: str          # no default → REQUIRED
                                 # missing from .env → server refuses to start

debug: bool = False             # has default → OPTIONAL
                                 # missing from .env → falls back to False
```

This mirrors exactly how `Field(...)` in your schemas meant "required" and
a default value meant "optional."

### Automatic type conversion

Environment variables are always strings — `.env` has no concept of a
boolean or integer. Pydantic converts based on the type hint:

```
.env file:        DEBUG=true          (literal text "true")
config.py hint:   debug: bool
result:           settings.debug is the actual Python bool True,
                  not the string "true"
```

### The single shared instance

```python
settings = Settings()
```

This line runs exactly once — the first time any file does
`from shared.config import settings`. Every other file that imports
`settings` afterward gets the same object. Never write `Settings()`
anywhere else in the project.

### Usage anywhere in the project

```python
from shared.config import settings

print(settings.aws_bucket_name)
print(settings.debug)
```

---

## 3. `shared/exceptions.py`

### What problem it solves

Without custom exceptions, code either raises generic `Exception` (which
carries no meaning about what went wrong) or forces every route to
`except` a long list of specific error types individually. `exceptions.py`
gives every domain-specific error a meaningful name and a shared parent
class.

### The base class pattern

```python
class SerendevaException(Exception):
    pass

class ImageDownloadError(SerendevaException):
    pass

class ClassificationFailedError(SerendevaException):
    pass
```

Every custom exception inherits from `SerendevaException`, which itself
inherits from Python's built-in `Exception`. This creates a chain:

```
ImageDownloadError → SerendevaException → Exception
```

### Why this matters — one except block catches everything

```python
try:
    result = await usecase.execute(request)
except SerendevaException as e:
    # catches ImageDownloadError, ClassificationFailedError,
    # InvalidQRDataError, OutfitScoringError — ALL current and
    # future custom exceptions, without listing them individually
    raise HTTPException(status_code=400, detail=str(e))
except Exception as e:
    # only catches genuinely unexpected Python errors —
    # bugs, typos, null references — things not designed for
    raise HTTPException(status_code=500, detail="Internal server error")
```

This was verified directly: a real Python bug (`division by zero`) does
NOT get caught by `except SerendevaException` — it correctly bubbles up
as its own error type, so genuine bugs are never accidentally hidden
behind a generic "domain error" message.

### Spring Boot equivalent

```java
public class SerendevaException extends RuntimeException { ... }
public class OrderNotFoundException extends SerendevaException { ... }
```

Same pattern — a base exception class, specific exceptions inheriting
from it, one `@ExceptionHandler` catching the base type.

### The rule for usecases and adapters

Usecases and adapters must ONLY raise exceptions defined in this file.
They must never raise FastAPI's `HTTPException` directly — that would
mean business logic knows about HTTP, breaking the "usecases are pure
Python, framework-agnostic" rule from `ARCHITECTURE.md`. Only `routes/`
is allowed to import and raise `HTTPException`.

### Current exception types, organised by domain

```python
SerendevaException                    # base — never raised directly

# clothing detection
ImageDownloadError
ClassificationFailedError

# outfit suggestion
OutfitScoringError
EmptyWardrobeError

# body scan
LandmarkDetectionError
BodyFittingError

# QR parsing
InvalidQRDataError

# storage
StorageUploadError
```

### Why this stays one file, not a folder

All six exception classes together are roughly 20 lines of code, with no
real logic — just class definitions. Splitting this into a folder would
mean several tiny files each importing a shared `base.py` just to get the
parent class. The comment-based grouping by domain (clothing / outfit /
body scan / QR / storage) already exists inside the single file — if this
ever grows past ~20-30 classes, that same grouping becomes the natural
folder split.

---

## Summary — the shape of the dependency graph so far

```
logger.py         ← no dependencies, used by everything
config.py          ← no dependencies, used wherever settings are needed
exceptions.py       ← no dependencies, used by usecases and adapters

Nothing built so far imports from anything else in app/.
This is correct — these three are the foundation everything else
will be built on top of.
```

Next in the build order: `ports/outbound/` — the abstract contracts that
usecases and adapters will depend on.