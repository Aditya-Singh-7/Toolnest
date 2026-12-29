# ToolNest backend: Phase 2 completion report

Date: 2026-12-29. Branch: `backend-phase-2`.

**Outcome:** the code of Phase 2 is written and, at commit `5b1a252`, passed every test on real PostgreSQL
and Redis. R2 has never been used for real. A private frontend pilot exists for local development only.
**The backend is not suitable for public deployment yet.**

## What was verified, and how

| Level | What it covers |
| --- | --- |
| Verified on real services, at `5b1a252` | Migrations, file and job records, queue, worker, retries, recovery after a killed worker, cleanup, Rotate PDF, job limit per file, maximum lifetime, Linux memory and CPU limits; on Ubuntu with Python 3.12, PostgreSQL 17 and Redis 7 |
| Tested in Chrome by a separate GitHub Actions job, with PostgreSQL and Redis | The private Rotate PDF pilot: upload, job, processing, download, cleanup. See the Actions page for the result |
| Tested locally, with SQLite and fakeredis | More failure cases of the pilot, in Chrome |
| Simulated | Cloudflare R2, with stubbed responses |
| Pending | Cloudflare R2 with a real bucket; heavy load |
| Not suitable for public deployment yet | No rate limit per client; worker not isolated from the server's files and network; privacy text |

## Test results

| Where | Unit | Integration |
| --- | --- | --- |
| [GitHub Actions](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/52489437602), `12a42ab`, Ubuntu, Python 3.12 | 178 passed | 32 passed |
| [GitHub Actions](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/52493347664), `5b1a252`, Ubuntu, Python 3.12 | 189 passed | 44 passed |

GitHub shows the log only to signed-in users. The counts come from the tests in each commit, the success of
both steps, and a workflow setting that turns a missing service into a failure instead of a skip.

The 71 Phase 1 unit tests are included. One was changed on purpose: it asserted that browsers may not send
`DELETE`, which the new API needs. It now asserts that for `PUT`.

The integration suite repeats the end-to-end cases on real services. It also covers stored types,
connection cleanup, simultaneous job requests, the worker and cleanup commands as separate processes,
and the sandbox limits.

An earlier live run on Windows used separate API, worker and cleanup processes in production mode, with
SQLite and a Redis imitation:

- A 25 MiB file completed, and one byte over the limit was refused. API memory grew by about 3 MiB.
- With 40 jobs waiting, the worker was killed and the queue wiped. All 40 completed after a restart.
  Recovery waiting times were shortened for this check.
- Logs held no secrets, tokens or tracebacks.

## Improvements in `5b1a252`

- **Job limit per file.** One upload could fill all 100 job places. A file can now have 3 unfinished
  jobs. The count is made while holding a lock on the file's row, so simultaneous requests cannot
  exceed it.
- **Maximum lifetime.** Each new job used to give its upload another hour. The upload's expiry is now
  fixed, and results never outlive the upload time plus 2 hours. Cleanup locks files before checking
  them, so it cannot delete one that a new job has just been given.
- **Lost content.** When a PDF reached the memory limit, the PDF library left out what it could not load
  and still reported success, so the user would have received an incomplete document. Such jobs now fail.
- **Tests of the Linux limits.** A small PDF that inflates to 700 MiB is processed under a 512 MiB limit.
  The job must fail while two workers and the API carry on and nothing is left behind. Two more tests
  replace the tool with code that exceeds the memory or CPU limit. All three pass on Linux.
  In normal use the time limit ends a job before the CPU limit does, so the CPU limit is a second line
  of defence.

## Milestones

| Milestone | Status |
| --- | --- |
| 1. Preparation and Phase 1 integration checks | Done |
| 2. Models and migration | Done |
| 3. Upload, validation, local storage | Done |
| 4. Queue and worker | Done |
| 5. R2 adapter | Done; real bucket pending |
| 6. Rotate PDF end to end | Done |
| 7. Security and tests | Done |
| 8. Frontend preparation and documentation | Done, with a private pilot; see [FRONTEND_INTEGRATION.md](FRONTEND_INTEGRATION.md) |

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

Files expire 1 hour after upload, whatever jobs are created. Results expire 1 hour after completion, and
at most 2 hours after the upload. Files used by queued or running jobs are kept until those jobs end. A file is marked `deleting`, removed from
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
| `POST /api/v1/jobs` | 202, or 200 if it exists | 401, 404, 422 invalid parameters, 429 too many unfinished jobs for the file, 503 queue full |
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
- **Limits:** upload size, simultaneous uploads, unfinished jobs in total and per file, pages, output size, time and free disk.

### Security limitations

- No rate limit per client. Someone who uploads many files, or holds upload connections open, can still
  fill the queue, the upload slots or the disk up to the configured limits.
- The total job limit is not exact: simultaneous requests for different files can pass it slightly.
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
| 3 | Metadata in PostgreSQL | PASS in GitHub Actions |
| 4 | Jobs queued in Redis | PASS in GitHub Actions |
| 5 | Workers run independently | PASS in GitHub Actions |
| 6 | Status updates | PASS in GitHub Actions |
| 7 | Retry and failure handling | PASS in GitHub Actions |
| 8 | Local storage | PASS |
| 9 | R2 adapter, as far as credentials permit | PASS with stubs; real bucket PENDING |
| 10 | Temporary file expiry | PASS in GitHub Actions |
| 11 | Rotate PDF end to end | PASS in GitHub Actions |
| 12 | Secure download | PASS |
| 13 | Unauthorized access rejected | PASS |
| 14 | Automated tests pass | PASS in GitHub Actions |
| 15 | Documentation | PASS |
| 16 | Phase 1 tests still pass | PASS: 71 unit and 6 integration tests |
| 17 | Frontend still functional | PASS: with the pilot off, the built pages match the previous version and Rotate PDF works in Chrome |

## To complete Phase 2

1. Test the R2 adapter with a private test bucket, if R2 will be used.
2. Before any public use: add rate limiting, isolate the worker, and update the website's privacy text.
