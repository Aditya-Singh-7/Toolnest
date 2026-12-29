# ToolNest backend: Phase 3 completion report

Date: 2026-12-29. Branch: `backend-phase-2`. Not deployed.

**Outcome:** Rotate PDF and the new Compress PDF run on one shared PDF engine, each with its own private pilot that is
off by default. The Cloudflare R2 adapter is complete but **has never been used with a real bucket**.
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
| Backend integration | 0 | 0 | 63 | **Not run:** needs PostgreSQL and Redis |

The 2 skipped tests need a Windows privilege for symbolic links. The build made 57 pages. The SEO check had no errors,
and neither a default build nor one made with both flags on contains pilot code.

## Fixed in the review before the first commit

- Signatures stored directly inside a form field were not noticed. Every layout is now found before anything is changed.
- One malformed image made the whole job fail. It is now skipped, and the rest of the file is compressed.
- `python -m app.storage` could stop at an interrupted read and leave its test object behind.

## Pending

- **PostgreSQL and Redis:** the 63 integration tests, which now include 3 for compression.
- **GitHub Actions:** the results above are from Windows only. The Actions page shows whether the workflow has passed.
- **Linux:** compression inside the isolated process, and its behaviour at the memory limit. Windows has no isolation, so
  this is the first thing to check there.
- **Cloudflare R2:** `python -m app.storage` with a real private bucket, then the whole workflow with
  `STORAGE_PROVIDER=r2`.
- Heavy load, and other browsers than Chrome.
- Before any public use: the privacy text, and everything in [STAGING_PLAN.md](STAGING_PLAN.md).
