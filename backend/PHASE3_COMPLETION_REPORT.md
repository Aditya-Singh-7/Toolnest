# ToolNest backend: Phase 3 completion report

Date: 2026-12-29. Branch: `backend-phase-2`. Not deployed.

**Outcome:** Rotate PDF and the new Compress PDF run on one shared PDF engine, each with its own private pilot that is
off by default. The Cloudflare R2 adapter is complete. It had not been used with a
real bucket when this report was written; it has since, see [its status](PDF_PLATFORM.md#cloudflare-r2).
[PDF_PLATFORM.md](PDF_PLATFORM.md) describes all three.

## What changed

| Area | Change |
| --- | --- |
| Engine | What Rotate PDF did to open, check and save a PDF moved to `app/tools/pdf.py`. The queue, worker, isolation, limits and cleanup were already shared and did not change |
| Compress PDF | `app/tools/compress_pdf.py`, with two new failure codes: `not_smaller` and `signed_document` |
| API | The job status has `input_size_bytes` and `output_size_bytes`. New `GET /api/v1/health/storage`. No database migration |
| R2 | Live check `python -m app.storage`; address checks; no start in production with R2 settings but another provider; clear error codes in the check; 3 tries in total, where the old setting made 4 and could outlast the upload limit |
| Website | `lib/rotate-pilot.ts` became `lib/pdf-pilot.ts`, for every tool. The browser compressor works as before |
| Packages | None added. Pillow, already installed by pikepdf, is now pinned |

## Tests run on 2026-12-29

On Windows 11 with Python 3.14.3, Node.js 24.6.0 and Chrome 159.

| Suite | Passed | Failed | Skipped | Services |
| --- | --- | --- | --- | --- |
| Backend unit | 418 | 0 | 2 | SQLite, fakeredis, stubbed and imitated R2 |
| Pilots without a browser | 15 | 0 | 0 | None |
| Pilots in Chrome | 12 | 0 | 0 | SQLite and fakeredis; real API, worker and cleanup processes; local storage |
| Backend integration | 0 | 0 | 63 | Not run on Windows: needs PostgreSQL and Redis. See below |

### GitHub Actions

Commit `0ecdc89` passed on the first run, on 2026-12-29:
[run 52584486542](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/52584486542).

| Job | Result | What it covers |
| --- | --- | --- |
| Python 3.12, PostgreSQL 17, Redis 7 | Passed in 2 min 8 s | Lint, migrations, unit tests, and the integration tests that were not run on Windows |
| PDF pilots in Chrome | Passed in 1 min 21 s | Rotate PDF and Compress PDF from the page to the download, with real services, and removal of all files |

It runs on Linux, so it also covers both tools inside the isolated process. The workflow fails if PostgreSQL or Redis is
missing. The exact counts are on the run's page, under "Test results".

### Notes on the local run

The 2 skipped tests need a Windows privilege for symbolic links. The build made 57 pages. The SEO check had no errors,
and neither a default build nor one made with both flags on contains pilot code.

## Fixed in the review before the first commit

- Signatures stored directly inside a form field were not noticed. Every layout is now found before anything is changed.
- One malformed image made the whole job fail. It is now skipped, and the rest of the file is compressed.
- `python -m app.storage` could stop at an interrupted read and leave its test object behind.

## After this phase

Added later, and not part of the run above: Extract PDF Pages, Delete PDF Pages, and tests of large photos with the real
memory limit in `tests/integration/test_limits.py`. A photo that does not fit in memory no longer fails the job; it is left
as it is. [PDF_PLATFORM.md](PDF_PLATFORM.md) describes the tools.

## Pending

- **Cloudflare R2:** together with PostgreSQL, Redis and Linux isolation. The whole workflow and cleanup have since passed with a real
  bucket on Windows, see [PDF_PLATFORM.md](PDF_PLATFORM.md#cloudflare-r2).
- Heavy load, and other browsers than Chrome.
- Before any public use: the privacy text, and everything in [STAGING_PLAN.md](STAGING_PLAN.md).
