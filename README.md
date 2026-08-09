# FK Book Crawler

A production-grade crawling, change-detection and REST API service for
[books.toscrape.com](https://books.toscrape.com), built for the filerskeepers
Python developer technical assessment.

## Contents

- [Architecture](#architecture)
- [Folder structure](#folder-structure)
- [Requirements](#requirements)
- [Setup](#setup)
- [Configuration](#configuration)
- [Running the crawler](#running-the-crawler)
- [Running the scheduler](#running-the-scheduler)
- [Running the API](#running-the-api)
- [Docker](#docker)
- [API reference](#api-reference)
- [Testing](#testing)
- [Design notes](#design-notes)

## Architecture

```
                     ┌─────────────┐
                     │  Scheduler   │  (APScheduler, daily cron)
                     └──────┬───────┘
                            │ triggers
                            ▼
┌────────────┐      ┌──────────────┐      ┌────────────────┐
│ books.to    │◄─────┤   Crawler    │─────►│    MongoDB      │
│ scrape.com  │ async│ (httpx +bs4) │ async│ books /         │
└────────────┘ HTTP  └──────────────┘ Motor│ change_log /    │
                            │               │ crawl_checkpoints│
                            ▼               └────────┬────────┘
                    raw HTML snapshots               │
                    (data/raw_html/*.html)            ▼
                                              ┌────────────────┐
                                              │   FastAPI API   │
                                              │ (API key +      │
                                              │  rate limiting)  │
                                              └────────────────┘
```

* **Crawler** (`app/crawler`) walks the paginated catalogue, fetches every
  book detail page concurrently (bounded by a semaphore), parses it with
  BeautifulSoup, and persists a validated `BookRecord` to MongoDB. Progress
  is checkpointed so an interrupted run resumes instead of restarting.
* **Change detection** (`app/scheduler/change_detector.py`) compares a
  SHA-256 fingerprint of each book's mutable fields against what's stored;
  a mismatch produces field-level change-log entries. This runs inline as
  part of every crawl, so `/changes` is always up to date.
* **Scheduler** (`app/scheduler/scheduler.py`) runs the crawl once a day via
  APScheduler, then writes a JSON/CSV report and (optionally) sends an email
  alert.
* **API** (`app/api`) is a FastAPI app exposing `/books`, `/books/{id}` and
  `/changes`, protected by API-key auth and a per-key sliding-window rate
  limiter.

## Folder structure

```
app/
  config.py            # Pydantic Settings - all configuration, env-driven
  logging_config.py    # console + rotating file logging
  models/               # Pydantic schemas (Book, ChangeLogEntry, ...)
  db/                   # Motor connection, indexes, repository layer
  crawler/               # HTTP client, HTML parser, checkpoint state, orchestrator
  scheduler/             # change detector, APScheduler job, reports, email alerts
  api/                   # FastAPI app, routers, auth, rate limiter
  utils/                 # generic decorators (retry, timing) and hashing helpers
scripts/                 # CLI entry points (run_crawler.py, run_scheduler.py)
tests/                    # pytest suite (unit + integration, mocked I/O)
docs/                     # sample Mongo documents, Postman collection
```

## Requirements

- Python **3.12** (developed/tested against 3.12; 3.11 should also work)
- MongoDB **6.0+** (a `docker-compose.yml` is provided if you don't have one)
- See `requirements.txt` for pinned dependency versions

## Setup

```bash
git clone <this-repo-url>
cd fk_crawler
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# edit .env: set API_KEYS to a real generated key, and MONGO_URI if not using
# the default local instance

# start MongoDB (skip if you already have one running)
docker compose up -d mongo
```

Generate a strong API key:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

## Configuration

All configuration lives in `app/config.py` (a Pydantic `Settings` class) and
is read from environment variables / `.env`. See `.env.example` for the full,
documented list. Nothing sensitive is ever hardcoded in source.

Key variables:

| Variable | Purpose |
|---|---|
| `MONGO_URI`, `MONGO_DB_NAME` | Database connection |
| `CRAWLER_CONCURRENCY` | Max concurrent in-flight HTTP requests |
| `CRAWLER_MAX_RETRIES`, `CRAWLER_BACKOFF_BASE` | Retry/backoff tuning |
| `SCHEDULER_CRON_HOUR`, `SCHEDULER_CRON_MINUTE` | Daily crawl time (UTC) |
| `API_KEYS` | Comma-separated list of accepted API keys |
| `RATE_LIMIT_REQUESTS`, `RATE_LIMIT_WINDOW_SECONDS` | e.g. `100` / `3600` = 100 req/hour |

## Running the crawler

Run a single crawl (resumes automatically if a previous run was interrupted):

```bash
python -m scripts.run_crawler
```

Force a clean run, ignoring any saved checkpoint:

```bash
python -m scripts.run_crawler --no-resume
```

Each run prints a summary (new/updated/unchanged/removed/error counts),
writes raw HTML snapshots to `data/raw_html/`, and writes a JSON + CSV change
report to `data/reports/`.

## Running the scheduler

Starts a long-lived process that triggers the crawl daily at
`SCHEDULER_CRON_HOUR:SCHEDULER_CRON_MINUTE` UTC:

```bash
python -m scripts.run_scheduler
```

(Alternatively, drive `scripts/run_crawler.py` from system cron or a Docker
scheduled task if you'd rather not run a long-lived process - the crawl
logic is identical either way.)

## Running the API

```bash
uvicorn app.api.main:app --reload
```

Swagger UI: <http://localhost:8000/docs> — click **Authorize** and enter your
`X-API-Key` to try endpoints interactively.
ReDoc: <http://localhost:8000/redoc>

## Docker

Bring up MongoDB, the API, and the scheduler together:

```bash
docker compose up --build
```

The API will be available on `http://localhost:8000`. To run a one-off crawl
inside the stack: `docker compose run --rm api python -m scripts.run_crawler`.

## API reference

All endpoints except `/health` require an `X-API-Key` header and are subject
to the configured rate limit (default: 100 requests/hour per key, returns
`429` with a `Retry-After` header once exceeded).

### `GET /books`

Query params: `category`, `min_price`, `max_price`, `rating` (1-5),
`sort_by` (`rating` | `price` | `reviews`), `page`, `page_size`.

```bash
curl -H "X-API-Key: $API_KEY" \
  "http://localhost:8000/books?category=Poetry&min_price=10&max_price=60&sort_by=price"
```

### `GET /books/{book_id}`

```bash
curl -H "X-API-Key: $API_KEY" "http://localhost:8000/books/3c9f1a2b4d5e6f708192"
```

### `GET /changes`

Query params: `since` (ISO timestamp), `change_type`
(`new_book` | `field_updated` | `removed`), `page`, `page_size`.

```bash
curl -H "X-API-Key: $API_KEY" "http://localhost:8000/changes?change_type=field_updated"
```

A ready-to-import Postman collection is at `docs/postman_collection.json`. A
sample document from each MongoDB collection is at
`docs/sample_mongo_documents.jsonc`.

## Testing

```bash
pytest --cov=app --cov-report=term-missing
```

The suite covers: Pydantic model validation, HTML parsing (including
malformed-page fallbacks), change detection (new/updated/unchanged/removed),
the retry decorator, the sliding-window rate limiter, the repository layer
(against an in-memory `mongomock-motor` database - no real MongoDB needed to
run tests), and end-to-end API behaviour (auth, filtering, pagination, rate
limiting) via an in-process ASGI transport. CI (`.github/workflows/ci.yml`)
runs the full suite with coverage on every push/PR.

## Design notes

- **Deduplication** - a book's Mongo `_id` is `sha256(source_url)[:24]`, so
  re-crawling the same URL always upserts the same document; no separate
  "does this exist" query is needed before writing.
- **Change detection** - rather than diffing every field on every crawl, each
  book's mutable fields are hashed into one `content_hash`. Equal hash means
  skip the diff entirely (O(1)); a mismatch triggers a cheap field-by-field
  comparison purely to produce a readable change log.
- **Resumability** - crawl progress (pending/completed/failed URLs, current
  listing page) is checkpointed to Mongo every 25 books. A crash or `kill`
  mid-run means the next invocation resumes rather than restarting;
  URLs that merely *failed* to fetch are never mistaken for "removed from
  the site" (see `BookCrawler.run`).
- **Resilience** - transient errors (timeouts, connection errors, 429/5xx)
  are retried with exponential backoff + full jitter (`app/utils/decorators.py`);
  a genuinely broken page (missing fields, unexpected markup) degrades to
  safe defaults with a warning log rather than aborting the whole run
  (`app/crawler/parser.py`).
- **Security** - API keys are compared with `secrets.compare_digest` to
  avoid timing attacks, are never logged, and are read only from the
  environment. An empty `API_KEYS` list fails closed (503) rather than
  silently disabling auth.
- **Scaling the rate limiter** - the current limiter is in-memory and
  therefore per-process. It is written against a small interface
  (`check(key) -> RateLimitStatus`), so swapping in a Redis-backed sliding
  window (e.g. via a Lua script or `redis` sorted sets) for a
  multi-worker/multi-replica deployment is a drop-in change, not a rewrite.
- **Scaling the crawl** - concurrency is controlled by one setting
  (`CRAWLER_CONCURRENCY`), bounded by an `asyncio.Semaphore`, so throughput
  can be tuned without code changes. The two-phase design (discover all
  URLs, then fetch them concurrently) also makes it straightforward to
  shard phase two across multiple worker processes/machines by splitting
  `pending_book_urls` - the checkpoint schema already supports that.

## Questions

If anything above is unclear, please reach out - contact details are in the
original assignment email.
