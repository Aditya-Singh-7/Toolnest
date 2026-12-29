# ToolNest backend: Phase 1 completion report

Date: 2026-12-29. Originally written on `backend-phase-1`; the code is committed on
`backend-phase-2`.

**Outcome:** the foundation is complete. The checks that were pending when Phase 1 closed have since passed
in [GitHub Actions](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/52489437602) at commit `12a42ab`: PostgreSQL 17, Redis 7 and Python 3.12 on Ubuntu.
It is not suitable for public deployment on its own.

## Project overview

Phase 1 delivers a FastAPI application in `backend/`, separate from the Next.js website. It provides
the configuration, connections, error handling, logging and tests that later file processing will
build on. It processes no files and the website does not use it.

## Implemented components

- Application factory with startup and shutdown handling, and routes under `/api/v1`
- Settings validated at startup, with errors that never show secret values
- Public liveness endpoint, and PostgreSQL and Redis diagnostics protected by a token
- One JSON format for successes and errors, with central exception handling
- Request IDs, structured JSON logs and secret redaction
- Restrictive CORS, request size limit and request timeout
- SQLAlchemy 2 engine and sessions using Psycopg 3
- Redis client with timeouts and a single retry
- Alembic environment. Phase 1 had no migrations or tables
- Unit tests, integration tests and a definition of disposable test services

## Test results

When Phase 1 closed, with Python 3.14.11 on Windows 11:

| Automated tests | Count |
| --- | --- |
| Total | 77 |
| Passed | 71 |
| Failed | 0 |
| Skipped | 6 |

The 6 skipped tests need PostgreSQL (4) and Redis (2). They later passed in GitHub Actions, as part of the
178 unit and 32 integration tests that Phase 1 and Phase 2 have together.

| Other check | Status |
| --- | --- |
| Syntax, Ruff lint, Ruff formatting, `pip check` | PASS |
| 28 checks against a live production-mode server | PASS |
| Documented setup steps compared with the settings code | PASS |
| Alembic `heads`, `history` and offline SQL | PASS |
| Python 3.12 | PASS in GitHub Actions |
| Website build | PENDING: `node_modules` is not installed |

The live-server and documentation checks used temporary scripts that are not in the repository.

## Security verification

Checked, with no defects found:

- No credentials, keys or `.env` files are tracked or present in source. Matches were placeholders
  and invented test values.
- Startup is refused if a required setting is missing, the health token is weak or a placeholder,
  or, in production, the database password is empty or `change-me`.
- An unset `ENVIRONMENT` behaves as production, and production hides the API docs.
- Error responses and production logs contained no exception messages, tracebacks or passwords in
  the failures tested.
- Diagnostics reject missing and wrong tokens before contacting any service.
- CORS headers are sent only to configured origins.
- Oversized bodies are rejected, with or without a declared length.
- Blocking routes time out, and liveness stays responsive while diagnostics wait on a silent service.
- The OSV database listed no known vulnerabilities for the 34 installed packages on this date.

This was a review and functional testing, not a penetration test.

## Database and Redis status

| Behaviour | Evidence |
| --- | --- |
| Client options, session rollback, shutdown | Unit tests with mocks |
| Diagnostic success responses | Unit tests with mocks only |
| Service refuses connections | Live server: 503 in about 2 s (PostgreSQL) and 4 s (Redis) |
| Service accepts but never answers | Live server: 503 in about 3 s (PostgreSQL) and 4 s (Redis) |
| Real queries, statement timeout, online migrations | Real PostgreSQL 17 in GitHub Actions |
| Real Redis reads and writes | Real Redis 7 in GitHub Actions |

## Frontend status

No website file was changed: all 24 tracked files match commit `97c9b93` and `main`. The static export
setting in `next.config.mjs` is intact. The website was not built or run as part of Phase 1.

## Known limitations

- The website build is still unchecked.
- No rate limiting (added after Phase 2), and no enforced Redis password.
- Transitive dependencies are not locked.
- One global size limit and timeout, and `GET`-only CORS. Phase 2 changed all three for uploads.
- A timed-out blocking request keeps its thread until its own work ends.

## Phase 1 acceptance checklist

| Item | Status | Note |
| --- | --- | --- |
| Backend foundation | PASS | |
| Configuration | PASS | |
| Database connectivity foundation | PASS | Real PostgreSQL in GitHub Actions |
| Redis connectivity foundation | PASS | Real Redis in GitHub Actions |
| Alembic foundation | PASS | Applied, undone and applied again on PostgreSQL |
| API health endpoint | PASS | |
| Protected diagnostics | PASS | |
| Logging and error handling | PASS | |
| Security checks | PASS | |
| Unit tests | PASS | 71 of 71 |
| Integration tests | PASS | 6 of 6, in GitHub Actions |
| Python 3.12 | PASS | In GitHub Actions |
| Documentation | PASS | |
| Frontend unchanged | PASS | |
| Backup | PASS | `toolnest-phase1-final.zip`; an archive cannot contain its own checksum, so that is reported separately |
| Deployment | NOT APPLICABLE | Outside Phase 1 |
