# The PDF processing platform

One engine runs every backend PDF tool: Rotate PDF, Compress PDF, Extract PDF Pages and Delete PDF Pages. All are
private pilots, off by default: see [FRONTEND_INTEGRATION.md](FRONTEND_INTEGRATION.md).

## What is shared and what is not

| Shared by every tool | Where |
| --- | --- |
| Upload checks: size, type, signature, ending | `app/files/validation.py` |
| Job states, retries, limits, expiry | `app/services/jobs.py`, `app/services/cleanup.py` |
| Queue and worker | `app/worker/` |
| Isolated process with time, memory, CPU and output limits | `app/worker/sandbox.py`, `app/tools/isolation.py` |
| Storage: local disk or Cloudflare R2 | `app/storage/` |
| Failure codes and their messages | `app/services/failures.py` |
| Opening, page selection and saving of PDFs, and copying pages to a new one, with the same refusals | `app/tools/pdf.py` |
| Requests, polling, retries, messages and buttons on the website | `lib/pdf-pilot.ts` |

| Written for each tool | Where |
| --- | --- |
| Settings and processing | `rotate_pdf.py`, `compress_pdf.py`, `extract_pages.py`, `delete_pages.py` in `app/tools/` |
| Registration | one entry in `app/tools/registry.py` |
| Words on the page | one entry in `TOOL_WORDS`, `lib/pdf-pilot.ts` |
| Switch | one entry in `lib/pilot-config.ts` |
| Hand-over | one `pilot` line in `public/toolnest.js` |

A tool with one PDF in and one PDF out is about 20 lines plus its own work:

```python
def my_tool(source, target, parameters, limits):
    with open_pdf(source, limits) as pdf:  # refuses damaged, protected and too long files
        ...
        save_pdf(pdf, target)  # notices content lost to the memory limit
```

### What future tools still need

These parts were left out on purpose, because no tool uses them yet:

- **Splitting:** `save_pages` makes each part, but the result is a ZIP. `FILE_TYPES` describes both uploads and results, so separate the two before
  adding ZIP, or visitors could upload ZIP files.
- **Merging:** a job has one input file. This needs a table that links a job to several files in order, a
  migration, and changes to job creation, deletion and cleanup.
- **Converting to images:** a page renderer, such as `pypdfium2`.

## Extract PDF Pages and Delete PDF Pages

`POST /api/v1/jobs` with `"tool": "extract-pdf-pages"` or `"delete-pdf-pages"` and `{"pages": "1-3, 5"}`: the pages to
keep, or the pages to remove. `pages` is required. Pages stay in their original order, each at most once.

Both use `save_pages` in `app/tools/pdf.py`, which copies the wanted pages into a **new document**. Removing the others
from the original would hide them but leave their content in the file, because bookmarks, links and form fields still lead
to it. People use these tools to remove private pages, so the tests put a mark in everything that belongs to a page and
search the whole result for the marks of the others.

- **Kept for the remaining pages:** content, size, rotation, links between them, bookmarks, layers and form fields.
- **Not carried over:** title and other document properties, page labels, attachments, accessibility tags, scripts of the
  document, and digital signatures, which cannot be valid for a new file. What a signature looks like stays on its page.
- A form field shown on several pages becomes one field for each page.

| Failure code | When |
| --- | --- |
| `invalid_pages` | A page does not exist |
| `no_pages_left` | Every page would be deleted |
| `password_protected`, `invalid_file`, `too_many_pages` | As for every tool |

**Do not rely on this alone for redaction.** Some PDFs give all pages one shared list of resources. Fonts and images that
only the removed pages used are dropped from it, but less common kinds, such as patterns, are not. The same goes for a page
whose content the library cannot read.

## Compress PDF

`POST /api/v1/jobs` with `{"file_id": "...", "tool": "compress-pdf", "parameters": {"level": "balanced"}}`

| `level` | JPEG quality | Photo size |
| --- | --- | --- |
| `balanced` (default) | 65 | 75% |
| `small` | 45 | 60% |
| `quality` | 80 | 90% |

These are the numbers of the website's own compressor. It works like that tool's "Keep text" method:

- Photos stored as JPEG are encoded again. Photos under 20 KB, and photos that would shrink by less than 10%, are kept.
  Unlike the browser version, it never reduces the longer side below 1,000 pixels, so scanned text stays legible.
- The file's structure is packed.
- Text, fonts, links, bookmarks, forms, metadata, page sizes and rotation are not touched.

The job status gives `input_size_bytes` and, once completed, `output_size_bytes`, for every tool.

| Failure code | When |
| --- | --- |
| `not_smaller` | The result would save less than 1%. No result is stored or offered |
| `signed_document` | The PDF has a digital signature, which any change would break. Checked before anything is changed, wherever the file stores the signature. An unsigned signature field is fine |
| `password_protected`, `invalid_file`, `too_many_pages` | As for every tool |

### Limits of the method

- Left as they are: JPEG 2000, fax and PNG-style images, CMYK photos, photos with colour-key masks or special
  decoding, transparency masks, photos over 50 megapixels, and damaged or malformed images. The rest of the file is
  still compressed. A file with only such images may give `not_smaller`.
- A photo that needs more memory than `JOB_MEMORY_LIMIT_MB` is left as it is too. 48 megapixels needed 536 MB in a
  measurement on Windows, so photos up to the 50 megapixel limit should fit in the default 1,024 MB.
- Compressing a result again can shrink it further, and each time costs some photo quality.
- Compress PDF and Rotate PDF refuse signed files with `signed_document`, because any change breaks the signature. The page
  tools make a new document without it. The browser versions of these tools do not check for signatures.
- The result needs PDF 1.5, so a PDF/A-1 file no longer meets that standard, although it still says so.
- Colour profiles and camera data inside a photo's JPEG are dropped. PDF viewers use the PDF's own colour space.

### Choice of library

pikepdf (qpdf) was already used and does the PDF work. Pillow does the photos. **No package was added:** pikepdf
already installs Pillow, which is now pinned in `requirements.txt` because this code uses it directly.

- **Trade-off:** Pillow now decodes untrusted photos. This happens only in the isolated process, only with the JPEG
  decoder, and only up to 50 megapixels. Pillow 13.0.0 has one known advisory (CVE-2026-137940). It concerns
  `ImageMath`, which is not used. Keep Pillow updated.
- **Ghostscript and PyMuPDF** compress more, but are under the AGPL or a paid licence. Ghostscript would also have to be
  started as a program, which the isolation forbids.
- **pypdfium2** could provide the "Scanned PDF" method. That method destroys selectable text, so it stays in the browser.

## Cloudflare R2

**Status:** `python -m app.storage` has passed with a real private bucket. On 2026-12-29 and 30 the real API, worker and cleanup also ran
against that bucket for 2 hours with unchanged limits, and every check passed: all four tools, cancellation, a refused save and a refused
deletion that were repeated, a killed worker, a killed upload, and deletion after the 1-hour and 2-hour limits.

R2 together with PostgreSQL, Redis and Linux isolation was tested on 2026-12-31 and 2027-01-01, including 32 seconds without R2. A longer outage is untested.

The 2-hour test ran on Windows with SQLite and a Redis imitation. The computer stopped the test for lack of memory after 66 minutes. It continued about a minute later with
the same database and files, and a new access token for the last result. The upload that was killed never reached R2, so
deleting an object that arrives without its record being completed is tested only with the simulated service.

### Setting it up

1. In the Cloudflare dashboard create a bucket. Leave the public `r2.dev` address off and connect no domain.
2. Create an [R2 API token](https://developers.cloudflare.com/r2/api/tokens/) with **Object Read & Write**, limited to
   that bucket.
3. Add a [lifecycle rule](https://developers.cloudflare.com/r2/buckets/object-lifecycles/) that deletes objects after
   1 day. The application's token cannot do this; use the dashboard. It is a safety net behind the cleanup process.
4. Put these in `backend/.env` on your computer, or in the server's environment. Never in the website's settings, in
   Git or in a chat:

   ```text
   STORAGE_PROVIDER=r2
   R2_ENDPOINT_URL=https://ACCOUNT_ID.r2.cloudflarestorage.com
   R2_BUCKET=your-bucket
   R2_ACCESS_KEY_ID=...
   R2_SECRET_ACCESS_KEY=...
   ```

   The address must not contain the bucket name. A bucket with a jurisdiction has an address of its own, which the
   dashboard shows.
5. From `backend/`, run the live check. It saves, reads and deletes one small object, checks that the bucket refuses
   requests without credentials, and prints no credentials. The object is deleted even if a step fails or you press
   Ctrl+C. If R2 cannot be reached for that, the command prints the object's name so that you can delete it:

   ```bash
   python -m app.storage
   ```

6. With the example systemd services, remove the two `IPAddress` lines from the worker service.

### How it behaves

- **Private:** the browser never talks to R2. Files pass through the API, which checks the access token each time.
  Presigned links were considered and left out: such a link works for anyone who has it until it expires, even after the
  job is deleted, and would need the bucket opened to the website by CORS. They would save server traffic, so think again
  if downloads become a bottleneck.
- **No fallback:** if R2 fails, uploads get 503 and jobs are tried again. Files are never put on the local disk instead.
  In production the backend does not start if R2 settings are present but `STORAGE_PROVIDER` is not `r2`.
- **Interrupted uploads:** the database record is written first, so cleanup finds a file even if R2 stored it but its
  answer was lost.
- **Deletion:** the cleanup process does it, by the expiry in the database. It must run every minute.

  | File | Deleted at the next cleanup after |
  | --- | --- |
  | Upload that no job used | 10 minutes |
  | Upload | 1 hour, or the end of an accepted job that is still using it |
  | Result | 1 hour, but at most 2 hours after the upload |
  | Of a cancelled job | the cancellation |
  | Whose saving failed | 3 minutes, in case it still arrives |

  Access ends exactly at the limit. The object can stay a few minutes longer: until the next run, until a result that is
  being saved has settled (3 minutes), or until a job of a dead worker is given up (4 minutes).
- **Failed deletion:** logged with the file's ID and tried again at every run, without holding up other files. While storage
  hangs, a run stops deleting after 2 minutes, so that jobs are still recovered. The record
  is kept until the object is gone, and `GET /api/v1/health/cleanup` reports the problem.
- **The 1-day lifecycle rule is only a backup.** Nothing in the code relies on it or can see it. It covers what the
  database does not know: objects left after the database was lost, or saved by a worker that was frozen past the limit and
  then died.
- **Interrupted downloads:** the job starts again; a partial file is never processed.
- **Short outages:** each request is tried 3 times in total.
- **Missing bucket or wrong key:** reported as a failure, never as a deleted file.
- **Monitoring:** `GET /api/v1/health/storage` with `X-Health-Token` gives 503 if the bucket cannot be read. It does not
  test writing; `python -m app.storage` does.
