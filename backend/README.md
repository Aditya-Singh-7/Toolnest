# ToolNest backend

The file-processing backend for ToolNest: an API, a background worker and a cleanup process. It is a
separate application from the Next.js site in the repository root. The site stays a static export,
processes files in the browser, and does not use this backend. Private pilots, off by default, connect
the pages of four PDF tools to it in local development: see [FRONTEND_INTEGRATION.md](FRONTEND_INTEGRATION.md).
This README describes the version for a server of your own, which is the default. The same code also runs on
Google Cloud: see [../SERVERLESS_ARCHITECTURE.md](../SERVERLESS_ARCHITECTURE.md).

Four tools are available: `rotate-pdf`, `compress-pdf`, `extract-pdf-pages` and `delete-pdf-pages`. [PDF_PLATFORM.md](PDF_PLATFORM.md) explains what they
share, how each works and how to set up Cloudflare R2. See [verification status](#verification-status) before relying
on this. It is not ready for public deployment.

## Architecture

Python 3.12+, FastAPI, SQLAlchemy 2 with Psycopg 3, Alembic, Redis with Dramatiq, pikepdf, Pydantic
Settings, Pytest.

```text
client -> API -> storage (local disk or Cloudflare R2)
           |  -> PostgreSQL (files, jobs)
           |  -> Redis (job IDs only) -> worker -> sandbox process (one per job)
cleanup process: deletes expired files, recovers interrupted jobs
```

PostgreSQL is the source of truth. Redis only tells workers which job to look at, so losing Redis
delays jobs but does not lose them. [PHASE2_COMPLETION_REPORT.md](PHASE2_COMPLETION_REPORT.md)
describes the job lifecycle, database schema and security model.

Each request passes through these layers, outermost first:

1. **Request context**: request ID, baseline headers, access log.
2. **CORS**: only the origins in `CORS_ORIGINS`.
3. **Error boundary**: request timeout, and a safe 500 for unexpected exceptions.
4. **Rate limits** per visitor.
5. **Upload concurrency limit** and **body size limit**, with a larger size for uploads only.
6. **Exception handlers and routes**.

Design choices worth knowing:

- Database and Redis access is synchronous. FastAPI runs plain `def` routes in a thread pool, async
  Psycopg does not work with the default Windows event loop, and the worker shares the code.
  Use `def`, not `async def`, for routes that touch either service.
- Connections open on first use. The API starts, and liveness succeeds, while either service is down.
- `ENVIRONMENT` defaults to `production`, so forgetting it cannot expose the API docs.

## Folder structure

```text
backend/
  app/
    main.py            Application factory and lifecycle
    api/deps.py        Shared dependencies: sessions, Redis, health token
    api/v1/            Versioned routes
    core/              Configuration, logging, errors, response format
    cleanup.py         Cleanup process
    db/                SQLAlchemy models, engine and sessions
    files/             Upload validation and file names
    middleware/        Request context, limits, error boundary
    redis/             Redis client
    services/          Uploads, job states, access tokens, cleanup
    storage/           Storage interface, local disk and Cloudflare R2
    tools/             One module per tool, what PDF tools share, and the sandbox entry point
    worker/            Queue, worker process and job execution
  Dockerfile           One image for the API, worker, cleanup and migrations. Compose files: ../deploy/
  requirements*.lock   All packages with hashes, for the image. Generated: see ../deploy/README.md
  deploy/systemd/      Example services, not deployed
  migrations/          Alembic environment and versions
  tests/unit/          No services needed
  tests/pipeline_cases.py  End-to-end cases shared by both suites
  tests/integration/   Needs disposable PostgreSQL and Redis
```

## Prerequisites

- Python 3.12 or newer
- PostgreSQL and Redis, to upload and process files. Unit tests need neither.

## Installation

Run every command in this README from `backend/`.

Windows PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

Linux or macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

Production needs only `requirements.txt`.

## Environment setup

Copy `.env.example` to `.env` (`Copy-Item .env.example .env` or `cp .env.example .env`).

Three variables are required. They have no defaults, and the application does not start if any of
them is missing or invalid:

| Variable | Placeholder in `.env.example` | What to set |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+psycopg://toolnest:change-me@127.0.0.1:5432/toolnest` | Your PostgreSQL user, password, host and database |
| `REDIS_URL` | `redis://127.0.0.1:6379/0` | Your Redis address, with its password if it has one |
| `HEALTH_TOKEN` | `change-me` | A random value of at least 32 characters |

The values in `.env.example` are placeholders, not working credentials. The `HEALTH_TOKEN`
placeholder is always rejected, so generate your own:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

The two URL placeholders are correctly formatted, so development startup accepts them, but they
work only if they match your own services.

Startup checks the format of these values, not the connections. The application can therefore start,
and `GET /api/v1/health` succeeds, while PostgreSQL or Redis is unreachable. Each service must be
reachable for its own diagnostic endpoint and operations to succeed; until then its diagnostic
returns 503. Applying migrations also needs PostgreSQL.

`.env.example` documents every setting. Real environment variables override `.env`. Invalid
configuration stops startup with a message that names the setting without printing its value.
`.env` is ignored by Git; never commit it.

### PostgreSQL

Create a role and database, for example in `psql` as an administrator:

```sql
CREATE ROLE toolnest LOGIN PASSWORD 'choose-a-strong-password';
CREATE DATABASE toolnest OWNER toolnest;
```

Then set `DATABASE_URL=postgresql+psycopg://toolnest:PASSWORD@127.0.0.1:5432/toolnest`, replacing the
placeholder `PASSWORD` with the one you chose. Percent-encode special characters in it. Production
rejects an empty password and the example value `change-me`.

### Redis

Set `REDIS_URL=redis://127.0.0.1:6379/0`, or `redis://:PASSWORD@HOST:6379/0` with a password
(`PASSWORD` and `HOST` are placeholders). Use `rediss://` for TLS. Never expose Redis or PostgreSQL to
the public internet.

### Storage

`STORAGE_PROVIDER=local` (the default) keeps files in `backend/var/storage`. It suits development, or
one server where the API, worker and cleanup process share a disk.

`STORAGE_PROVIDER=r2` uses Cloudflare R2:

1. Create a private bucket. Never enable public access or a public domain for it.
2. Create an R2 API token with object read and write permission for that bucket only.
3. Set `R2_ENDPOINT_URL`, `R2_BUCKET`, `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY`.
4. As a safety net, add a lifecycle rule that deletes objects after 1 day. Keep it longer than
   `FILE_MAX_LIFETIME_SECONDS`.
5. Run `python -m app.storage`, which saves, reads and deletes a small object and checks that the bucket is
   private. Details: [PDF_PLATFORM.md](PDF_PLATFORM.md#cloudflare-r2).

Files belong to the provider that stored them. After switching, old files cannot be read or cleaned
up, so let them expire first. Otherwise cleanup reports `files_unreachable` and counts as failed once they
expire. Then switch back, run `python -m app.cleanup` once, and switch again.

## Running

Apply migrations once, then start three processes, each in its own terminal:

```bash
python -m alembic upgrade head
python -m uvicorn app.main:create_app --factory --reload
python -m app.worker
python -m app.cleanup --interval 60
```

Without `--interval`, cleanup runs once and exits, which suits cron. It must run regularly: it enforces
the retention period and recovers jobs after a crash. Stop any process with Ctrl+C; the worker
finishes its current jobs first.

Have monitoring call `GET /api/v1/health/cleanup`. It gives 503 `cleanup_overdue` if cleanup has not succeeded
for `CLEANUP_MAX_AGE_SECONDS` (10 minutes): the process has stopped, a step fails, or a file cannot be
deleted, also because it is in storage that is no longer configured. Access to expired files ends on time even then, but the files stay on disk.

Also call `GET /api/v1/health/queue`. It gives 503 `queue_overdue` if a job has waited longer than `QUEUE_MAX_WAIT_SECONDS`
(3 minutes) for a worker: the worker has stopped, hangs or cannot keep up. A stopped worker shows only once a job is waiting.

With Docker, [`deploy/monitor.py`](../deploy/README.md#monitoring) calls all of them.

Production-style API command:

```bash
python -m uvicorn app.main:create_app --factory --no-server-header --host 127.0.0.1 --port 8000
```

Outside production, interactive docs are at http://127.0.0.1:8000/docs.

| Endpoint | Access | Purpose |
| --- | --- | --- |
| `GET /api/v1/health` | Public | The process is running |
| `GET /api/v1/health/database` | `X-Health-Token` | PostgreSQL connectivity |
| `GET /api/v1/health/redis` | `X-Health-Token` | Redis connectivity |
| `GET /api/v1/health/storage` | `X-Health-Token` | The disk or R2 bucket can be reached |
| `GET /api/v1/health/cleanup` | `X-Health-Token` | Cleanup succeeded recently |
| `GET /api/v1/health/queue` | `X-Health-Token` | No job has waited too long for a worker |
| `GET /api/v1/health/usage` | `X-Health-Token` | Stored files take less than 70% of the limit |
| `GET /api/v1/health/failures` | `X-Health-Token` | Fewer than 10 jobs failed within an hour because of the service |
| `POST /api/v1/files/upload` | Public | Upload a PDF; returns its ID and access token |
| `POST /api/v1/jobs` | `X-Access-Token` | Create a job |
| `GET /api/v1/jobs/{job_id}` | `X-Access-Token` | Status, progress and failure reason |
| `GET /api/v1/jobs/{job_id}/download` | `X-Access-Token` | Download the result |
| `DELETE /api/v1/jobs/{job_id}` | `X-Access-Token` | Delete the job and its files |

### Example

```bash
curl -F "file=@document.pdf;type=application/pdf" http://127.0.0.1:8000/api/v1/files/upload

curl -H "X-Access-Token: TOKEN" -H "Content-Type: application/json" \
  -d '{"file_id": "FILE_ID", "tool": "rotate-pdf", "parameters": {"angle": 90, "pages": "1-3, 5"}}' \
  http://127.0.0.1:8000/api/v1/jobs

curl -H "X-Access-Token: TOKEN" http://127.0.0.1:8000/api/v1/jobs/JOB_ID
curl -H "X-Access-Token: TOKEN" -o rotated.pdf http://127.0.0.1:8000/api/v1/jobs/JOB_ID/download
```

`angle` is 90, 180 or 270 degrees clockwise. Leave out `pages` to rotate every page. In Windows
PowerShell use `curl.exe`, because `curl` is an alias for another command.

To compress instead, send `"tool": "compress-pdf"` with `{"level": "balanced"}`, `small` or `quality`. The job fails with
`not_smaller` if the file cannot be reduced. `extract-pdf-pages` and `delete-pdf-pages` take `{"pages": "1-3, 5"}`.

### Limits per file

- **Unfinished jobs:** a file can have `MAX_ACTIVE_JOBS_PER_FILE` (3) queued or running jobs. Another
  request gets 429 `too_many_active_jobs` with `Retry-After`. Completed, failed and deleted jobs do not
  count. A job waiting for a retry does.
- **Lifetime:** an upload that no job uses expires after `UNUSED_UPLOAD_SECONDS` (10 minutes). The first job
  extends that to `FILE_RETENTION_SECONDS` (1 hour) after the upload; further jobs do not change it. An accepted job may still finish after its upload has expired. Results are kept
  for the same period after completion, but never beyond `FILE_MAX_LIFETIME_SECONDS` (2 hours) after
  the upload.

- **Results:** the results kept for one upload may take twice its size plus 10 MB. The next job fails with
  `too_many_results`. Deleting a job makes room again once cleanup has run.
- **Damage:** an upload without a PDF ending gets 422 `damaged_file`. Everything else about the content is
  checked in the isolated process, and the job fails with a reason.

Access ends at the expiry time. The files themselves go at the next cleanup run, or once the last job
using them has ended. A file whose saving failed is deleted 3 minutes later, in case it still arrives.

### Storage limit

Uploads and results together can take up to `MAX_STORED_BYTES` (5 GiB), counted until cleanup has deleted
the files. Uploads may fill 90% of it (`UPLOAD_STORAGE_PERCENT`) and then get 503 `storage_full`; the rest is
kept for results. If that is full too, jobs are tried again later. **Cost:** this
is also the most that a Cloudflare R2 bucket is asked to store. On a server, leave that much disk space, plus
`STORAGE_MIN_FREE_BYTES` and room for work files. See
[Abuse of storage](DEPLOYMENT_READINESS.md#abuse-of-storage) for what this protects against and what not.

### Rate limits

Each visitor is limited, before the request body is read. The answer is 429 with `Retry-After`: `rate_limited`,
or for uploads also `upload_allowance_used` or `uploads_in_progress`.

| Requests | Default limit |
| --- | --- |
| Uploads | 10 a minute, 60 an hour, 300 MB within 60 minutes, 3 at the same time |
| Uploads of all visitors | 20 at the same time, then 503 `too_many_uploads` |
| New jobs | 20 a minute |
| Status, download, delete and diagnostics | 240 a minute together |

`GET /api/v1/health` has no limit, so monitoring keeps working. `.env.example` lists the settings.

- **Counting:** in Redis, in fixed windows, so a visitor can briefly reach twice the limit where two
  windows meet. Refused requests count too. The 300 MB are a sliding hour, and only stored files count.
  All limits hold across API processes.
- **Visitor:** the IP address, or the /64 network for IPv6. People who share an address share its limits.
  Redis holds a keyed hash of the address for at most 2 hours. Addresses are not logged.
- **Without Redis:** uploads get 503 `uploads_unavailable`. Existing uploads and jobs stay reachable. Their
  limits still apply, but each API process counts by itself.
- **Behind a reverse proxy:** the proxy must append the visitor's address to `X-Forwarded-For`, or all
  visitors share one limit. In nginx: `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`. Uvicorn
  accepts that header only from `127.0.0.1`; for a proxy elsewhere, set `--forwarded-allow-ips` to its exact
  address, never to `*`. Behind a CDN, let the proxy restore the visitor's address first.

### Response format

```json
{"success": true, "data": {"status": "ok"}, "request_id": "..."}
```

```json
{
  "success": false,
  "error": {"code": "validation_error", "message": "...", "details": [{"field": "...", "message": "..."}]},
  "request_id": "..."
}
```

Raise `AppError` for expected failures; its message is shown to clients. The one exception to this
format is a rejected CORS preflight, which only browsers see and is plain text.

### Logging

Logs are JSON lines on standard output, each with the request ID that is also returned in
`X-Request-ID`. Query strings, bodies, headers and client addresses are not logged, and known
secrets are redacted. Production logs give an exception's type and location but no message or
traceback; reproduce the problem in development to see those.

## Production configuration

Nothing has been deployed yet. Before a deployment:

- Set `ENVIRONMENT=production`. This hides the API docs, removes tracebacks from logs, and requires
  a database password and `https` CORS origins.
- Generate a new `HEALTH_TOKEN` and database password; do not reuse development values.
- Set a Redis password. The application does not enforce one.
- Set `CORS_ORIGINS` to the exact website origin, or leave it empty if browsers do not call the API.
- Run the API, worker and cleanup process under a supervisor such as systemd, as a user without
  other privileges, on Linux 6.2 or newer. `deploy/systemd/` has examples. Allow the worker `JOB_TIMEOUT_SECONDS` plus 30 seconds to stop.
- Set Redis `maxmemory-policy` to `noeviction`, so queued messages are not discarded.
- Make the reverse proxy pass on the visitor's address: see [Rate limits](#rate-limits). A connection
  limit in the proxy is a useful second layer, because it acts before Python does any work.
- Let the proxy accept bodies slightly larger than `MAX_UPLOAD_BYTES`.
- Use the production-style command above behind a reverse proxy that provides HTTPS. Keep the API,
  PostgreSQL and Redis off public interfaces.
- Provide secrets through the server environment or a `.env` readable only by the service user.

### Worker isolation

Each job runs in its own process. On Linux 6.2 or newer (x86-64), before it opens the file, that process
permanently gives up everything it does not need:

- **Files (Landlock):** it can read its input and the installed program, and write only its output and a
  small result file. It cannot read `.env`, other uploads or anything else, or create files.
- **Network and processes (seccomp):** it cannot open a socket, start a program or process, or signal,
  inspect or change another process.
- **Resources:** limits on memory, CPU time, output size and open files, and a lower CPU priority.
- **Lifetime:** it ends when its worker ends, even if the worker is killed.

The worker then accepts only ordinary files as output, never links. In production the worker does not
start, and a job does not run, on a system that cannot do this. In development it logs a warning
instead: Windows and macOS have the separate process and time limit, but no isolation.

**Docker** is the planned way to run this on a server: see [../deploy/README.md](../deploy/README.md). It adds its own restrictions
around each service and leaves the isolation above as it is.

`deploy/systemd/` has example services for a server without Docker. They are templates; nothing is deployed. They give the
services a separate user and a read-only system, and cap the worker as a whole at 2.5 GB of memory
and 1.5 processor cores.

**Server cost without Docker:** `WORKER_THREADS` x `JOB_MEMORY_LIMIT_MB` (2 x 1 GB by default) can be in use at once, plus
about 1 GB for the worker, API, PostgreSQL and Redis with room to spare on top. Plan for a server with 4 GB
of memory. For a smaller one set `WORKER_THREADS=1` and lower `MemoryMax` to match.

## Tests and lint

```bash
python -m pytest tests/unit
python -m ruff check .
python -m ruff format --check .
```

The unit suite includes the whole pipeline with SQLite in place of PostgreSQL and an in-memory
imitation of Redis. The integration suite runs the same cases on the real services.

Integration tests are skipped unless `TEST_DATABASE_URL` and `TEST_REDIS_URL` are set. They never
read `DATABASE_URL`, `REDIS_URL` or `.env`, and they refuse a non-local server or a database whose
name does not end in `_test`. They empty the `files` and `jobs` tables of that database. With Docker, start disposable services:

```bash
docker compose -f docker-compose.test.yml up -d --wait
```

PowerShell:

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://toolnest_test:toolnest_test@127.0.0.1:55432/toolnest_test"
$env:TEST_REDIS_URL = "redis://127.0.0.1:56379/0"
python -m pytest tests/integration
```

Bash:

```bash
export TEST_DATABASE_URL=postgresql+psycopg://toolnest_test:toolnest_test@127.0.0.1:55432/toolnest_test
export TEST_REDIS_URL=redis://127.0.0.1:56379/0
python -m pytest tests/integration
```

Afterwards: `docker compose -f docker-compose.test.yml down`.

### Continuous integration

`.github/workflows/backend-tests.yml` runs lint, migrations and both suites on Ubuntu with Python 3.12,
PostgreSQL 17 and Redis 7. It runs on pushes to `backend-phase-2` and `serverless-backend`, and on pull requests to that branch or
`main`. It uses throwaway credentials and no repository secrets, and sets `REQUIRE_INTEGRATION=1`, which
makes a missing service a failure instead of a skip.

R2 is tested with stubbed responses and, over real HTTP, against the small imitation in `tests/fake_s3.py`. An automated live test stays pending until there is a private test bucket
with its own token. Those credentials must never be in the workflow file or available to pull requests
from forks.

## Migrations

Alembic reads `DATABASE_URL` through the same settings as the API. The first migration creates `files`
and `jobs`.

```bash
python -m alembic current
python -m alembic revision --autogenerate -m "describe the change"
python -m alembic upgrade head
python -m alembic upgrade head --sql   # print the SQL without a database
```

Add models to `app/db/models.py`. Review autogenerated migrations before applying them.

## Adding a tool

1. Create a module in `app/tools/` with a parameters model, a `process` function and a `Tool`.
   `rotate_pdf.py` is the example to follow. For PDFs use `open_pdf` and `save_pdf` from `app/tools/pdf.py`.
2. Add it to `TOOLS` in `app/tools/registry.py`.
3. Add any new failure codes to `app/services/failures.py`.
4. If it needs a new file type, add it to `FILE_TYPES` in `app/files/validation.py`.

The API, queue, worker and storage need no changes. Tools with several input files are not supported
yet.

## Troubleshooting

- **`Invalid configuration` at startup**: fix the settings it names. If `.env` seems ignored, check
  that it is `backend/.env` and that no environment variable overrides it.
- **401 from a diagnostic**: `X-Health-Token` must equal `HEALTH_TOKEN`. Restart after changing it.
- **`database_unavailable`**: run `python -m alembic current`, which prints the underlying
  connection error.
- **`redis_unavailable`**: check that Redis is running and that the host, port and password match.
- **Browser CORS error**: add the exact origin, without a trailing slash, to `CORS_ORIGINS`.
- **Jobs stay `queued`**: check that a worker is running and Redis is reachable. If Redis was down when
  the job was created, the cleanup process sends it again after 5 minutes.
- **Uploads return 503 `storage_full`**: `MAX_STORED_BYTES` is reached, or less disk space than
  `STORAGE_MIN_FREE_BYTES` is free. It empties as files expire; check that cleanup runs.
- **Uploads return 503 `storage_unavailable`**: check permissions or the R2 settings. `python -m app.storage`
  names the step that fails.
- **Files are not deleted, or `cleanup_overdue`**: check that the cleanup process is running, and its log.
- **`Activate.ps1` is blocked**: skip activation and use `.venv\Scripts\python.exe` instead of
  `python`.
- **Port in use**: pass a different `--port`.

## Current limitations

- Uploads are anonymous. Rate limits slow down one visitor, not someone with many addresses.
- Jobs are isolated only on Linux 6.2 or newer on x86-64. Elsewhere there is only a time limit.
- An isolated process can still use a flaw in the Linux kernel itself, so keep the server updated.
- PDFs with structural damage are refused, even if some viewers can open them.
- The Docker image installs locked packages with hashes. An installation from `requirements.txt` pins only the direct ones.
- A timed-out API request keeps its thread until its own work ends.

## Verification status

As of 2026-12-30.

- **Verified on real services:** [GitHub Actions](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/52493347664) passed at commit `5b1a252` on Ubuntu with Python
  3.12, PostgreSQL 17 and Redis 7: 189 unit tests, 44 integration tests, and migrations applied, undone
  and applied again. This includes the job limit per file, the maximum lifetime, and the Linux memory and
  CPU limits.
- **Security and production readiness:** the changes after that commit are tested by the same workflow, which
  adds escape attempts from an isolated process. See the Actions page for the result of the latest commit and
  the [Phase 2 report](PHASE2_COMPLETION_REPORT.md#security-and-production-readiness) for what is covered.
- **Private Rotate PDF pilot:** the job "PDF pilots in Chrome" (called "Rotate PDF pilot in Chrome" before) tests the complete workflow with real
  PostgreSQL and Redis on every push. Its result is on the repository's Actions page. More failure cases were
  tested locally, with SQLite and a Redis imitation.
- **Compress PDF, the shared PDF engine and the completed R2 adapter:** tested with real
  PostgreSQL, Redis and isolation at `0ecdc89`. See [PHASE3_COMPLETION_REPORT.md](PHASE3_COMPLETION_REPORT.md).
- **Extract PDF Pages, Delete PDF Pages, the tests with large photos and the file cleanup:** tested the same way at `7c69009`
  ([GitHub Actions](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/52601516317)).
- **Docker:** the complete setup, the escape attempts inside the container and scans of all four images passed at `1574db5`
  ([GitHub Actions](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/52751481329)), with 522 unit and 73 integration tests in the
  [backend workflow](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/52751481301). See [../deploy/README.md](../deploy/README.md).
- **Cloudflare R2:** the whole workflow and cleanup passed with a real bucket and the real time limits, on Windows with SQLite and a
  Redis imitation. See [PDF_PLATFORM.md](PDF_PLATFORM.md#cloudflare-r2). The automated tests use a simulated service.
- **R2 with PostgreSQL, Redis and Linux isolation, load and failures:** tested on a laptop on 2026-12-31 and 2027-01-01.
- **Not suitable for public deployment yet:** see [DEPLOYMENT_READINESS.md](DEPLOYMENT_READINESS.md#before-public-use).

Details: [Phase 2 report](PHASE2_COMPLETION_REPORT.md), [Phase 1 report](PHASE1_COMPLETION_REPORT.md).
