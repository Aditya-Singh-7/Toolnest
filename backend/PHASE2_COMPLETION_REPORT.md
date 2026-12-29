# ToolNest backend: Phase 2 completion report

Date: 2026-12-29. Branch: `backend-phase-2`, based on commit `97c9b93`. Nothing is committed.

**Outcome:** all Phase 2 code is written and passes every test that can run here. **Phase 2 is not
complete:** PostgreSQL, Redis and R2 were never available, so nothing has been proven on them.

## What was verified, and how

| Level | What it covers |
| --- | --- |
| Verified with the real component | API, Dramatiq library, worker, sandbox process, local storage, validation, PDF rotation |
| Verified with a stand-in | Database code (SQLite instead of PostgreSQL), queue (fakeredis instead of Redis) |
| Verified with stubbed responses | Cloudflare R2 adapter |
| Generated but not executed | PostgreSQL migration SQL |
| Not verified | Real PostgreSQL, Redis and R2; Python 3.12; Linux, including the sandbox's memory and CPU limits |

## Test results

Python 3.14.11 on Windows 11.

| Suite | Passed | Failed | Skipped |
| --- | --- | --- | --- |
| Unit tests | 178 | 0 | 0 |
| Phase 1 integration tests | 0 | 0 | 6 |
| Phase 2 integration tests | 0 | 0 | 26 |

The 71 Phase 1 tests are included and pass. One was changed on purpose: it asserted that browsers may
not send `DELETE`, which the new API needs. It now asserts that for `PUT`.

20 of the unit tests are end-to-end cases, and the integration suite repeats them on real services. It
also covers stored types, connection cleanup, and the worker and cleanup commands as separate processes,
including a killed worker.

`.github/workflows/backend-tests.yml` runs everything on Ubuntu with Python 3.12, PostgreSQL 17 and
Redis 7. **It has not run yet.** The integration tests were rehearsed on Windows with the stand-ins below
to find mistakes in the tests, which is not a substitute for running them on the real services.

A live run used separate API, worker and cleanup processes in production mode, with the stand-ins above:

- Upload, job, processing and download gave a correctly rotated PDF.
- A 25 MiB file completed. One byte over the limit was refused.
- API memory grew by about 3 MiB during a 25 MiB upload.
- With 40 jobs waiting, the worker was killed and the queue wiped. All 40 completed after a restart.
  Recovery waiting times were shortened for this check.
- The worker stopped cleanly on request. Logs held no secrets, tokens or tracebacks.

The live-run scripts are not in the repository. Lint, formatting, a clean installation and dependency
checks passed, and the packages resolve for Python 3.12 on Linux.

## Milestones

| Milestone | Status |
| --- | --- |
| 1. Preparation and Phase 1 integration checks | Preparation done; the 6 tests are blocked |
| 2. Models and migration | Done; real PostgreSQL pending |
| 3. Upload, validation, local storage | Done |
| 4. Queue and worker | Done; real Redis pending |
| 5. R2 adapter | Done; real bucket pending |
| 6. Rotate PDF end to end | Done with stand-ins |
| 7. Security and tests | Done; Linux limits pending |
| 8. Frontend preparation and documentation | Done; see [FRONTEND_INTEGRATION.md](FRONTEND_INTEGRATION.md) |

## Architecture

| Layer | Location | Responsibility |
| --- | --- | --- |
| API | `app/api/v1/` | Requests, access checks, responses |
| Services | `app/services/`, `app/files/` | Validation, uploads, job states, cleanup |
| Database | `app/db/` | File and job records |
| Queue | `app/worker/queue.py` | Sends job IDs through Redis |
| Worker | `app/worker/` | Runs jobs and stores results |
| Tools | `app/tools/` | The processing itself |
| Storage | `app/storage/` | Local disk or R2 behind one interface |

**Why Dramatiq:** it is maintained, synchronous like the rest of the code, redelivers work from dead
workers, and runs on Windows. RQ's standard worker needs process forking, which Windows lacks. Celery is
larger than one queue needs. Dramatiq's own retries are switched off, because retry state belongs in
PostgreSQL where it survives losing Redis.

### Job lifecycle

```text
queued -> processing -> completed
              |
              v
            failed -> queued   (temporary faults only, until retries run out)
queued -> failed               (expired or deleted before starting)
```

- Every change is a conditional update, so only one worker can claim a job, however often its message is
  delivered.
- `retry_count` identifies the attempt. A worker that was presumed dead cannot overwrite a newer attempt.
- Storage, database and disk faults are retried up to 2 times, after 10 and 30 seconds. Bad files and
  timeouts are not retried. A retry passes through `failed` in one transaction, so clients never see it.
- If a worker dies, cleanup requeues the job once its time limit plus 3 minutes has passed. If a
  message is lost, cleanup sends it again after 5 minutes.
- On shutdown a worker finishes its current jobs.
- Repeating an identical request returns the existing job. A partial unique index enforces this.

### Cleanup

Files expire 1 hour after upload, extended when a job is created. Results expire 1 hour after
completion. Files used by queued or running jobs are kept. A file is marked `deleting`, removed from
storage, then marked `deleted`, so an interrupted run continues next time. File names are erased with
the file. Records are removed 7 days later.

## Database schema

Migration `0001` creates both tables.

- **`files`**: `id`, `kind`, `original_filename`, `safe_filename`, `mime_type`, `detected_type`,
  `size_bytes`, `storage_provider`, `storage_key` (unique), `access_token_hash`, `deletion_status`,
  `created_at`, `expires_at`, `deleted_at`
- **`jobs`**: `id`, `tool`, `parameters`, `dedupe_key`, `input_file_id`, `output_file_id`, `status`,
  `progress`, `error_code`, `retry_count`, `created_at`, `queued_at`, `started_at`, `completed_at`,
  `expires_at`, `deleted_at`

IDs are UUIDs and times are UTC. Constraints reject unknown states, progress outside 0 to 100, completed
jobs without output and failed jobs without a reason.

## API

| Endpoint | Success | Main errors |
| --- | --- | --- |
| `POST /api/v1/files/upload` | 201 | 413 too large, 415 wrong type, 422 empty, 503 busy or storage down |
| `POST /api/v1/jobs` | 202, or 200 if it exists | 401, 404, 422 invalid parameters, 503 queue full |
| `GET /api/v1/jobs/{job_id}` | 200 | 401, 404 |
| `GET /api/v1/jobs/{job_id}/download` | 200 | 401, 404, 409 not completed, 410 gone |
| `DELETE /api/v1/jobs/{job_id}` | 204 | 401, 404 |

`progress` moves in steps (0, 10, 30, 80, 100), not in proportion to time. Commands and examples are in
[README.md](README.md); every setting is in `.env.example`.

## Storage

Keys are random and contain nothing from the user. Local files are written under a temporary name and
then renamed, so a partial file is never visible. The R2 adapter uses `boto3`, sends no public
permissions, and disables optional checksums that S3-compatible services may refuse. That last choice is
a precaution to confirm with a real bucket. README explains the setup.

## Security model

- **Access:** each upload returns a random 256-bit token. It controls that file and all its jobs. Only a
  SHA-256 hash is stored, comparison takes constant time, and the token is accepted only in a header.
  A wrong token and a missing job give the same 404. **Anyone holding the token has full access, and a
  lost token cannot be recovered.**
- **Uploads:** size, extension, declared type and file signature are checked. Only PDF is accepted, and
  the signature must be at the very start of the file.
- **Processing:** untrusted PDFs are never opened in the API or worker process. Each job gets a separate
  process with a time limit, its own directory, and no credentials in its environment.
- **Files:** the upload is never modified. Downloads are always sent as attachments.
- **Errors and logs:** users see fixed messages. Logs hold IDs and codes, not tokens or file names.
- **Limits:** upload size, simultaneous uploads, waiting jobs, pages, output size, time and free disk.

### Security limitations

- No rate limit per client. Someone could fill the disk or queue up to the configured limits.
- The sandbox process can still read files its user can read, including `backend/.env`, and use the
  network. In production, pass secrets another way and restrict the worker with systemd or a container.
- No memory limit for processing on Windows.
- PDF contents such as scripts and links are preserved, not removed. There is no virus scan.
- Pillow 13.0.0, installed by pikepdf, has a moderate advisory (CVE-2026-137940) with no fixed release.
  It affects a function this code never calls, and the rotate tool does not load Pillow. The other 47
  packages had no known vulnerabilities.

## Acceptance criteria

| # | Criterion | Status |
| --- | --- | --- |
| 1 | Secure upload | PASS |
| 2 | File validation | PASS |
| 3 | Metadata in PostgreSQL | PENDING: SQLite only |
| 4 | Jobs queued in Redis | PENDING: imitation only |
| 5 | Workers run independently | PASS with stand-ins |
| 6 | Status updates | PASS with stand-ins |
| 7 | Retry and failure handling | PASS with stand-ins |
| 8 | Local storage | PASS |
| 9 | R2 adapter, as far as credentials permit | PASS with stubs; real bucket PENDING |
| 10 | Temporary file expiry | PASS with stand-ins |
| 11 | Rotate PDF end to end | PASS with stand-ins |
| 12 | Secure download | PASS |
| 13 | Unauthorized access rejected | PASS |
| 14 | Automated tests pass | PENDING: 178 passed, 32 not run |
| 15 | Documentation | PASS |
| 16 | Phase 1 tests still pass | PASS for 71 unit tests; 6 integration tests PENDING |
| 17 | Frontend still functional | Files unchanged; not built, as `node_modules` is not installed |

## To complete Phase 2

1. Push the branch so that GitHub Actions runs the 32 integration tests on real PostgreSQL and Redis.
   Expect to fix something: they have never run there.
2. Test the R2 adapter with a private test bucket.
3. Confirm the sandbox's memory and CPU limits on Linux.
4. Add rate limiting before any public use.
