# PDF pilots: connecting the website to the backend

Private pilots of Rotate PDF, Compress PDF, Extract PDF Pages and Delete PDF Pages for local development. They are off by default, and **they are not
production-secure**. With a pilot off, its page works entirely in the browser, exactly as before. All use the same
code; this page describes Rotate PDF and lists what differs for [Compress PDF](#compress-pdf) and the
[page tools](#extract-pdf-pages-and-delete-pdf-pages).

## Turning it on and off

The pilot runs only if all of these are true:

1. The site runs with `npm run dev`, or it was built with `BACKEND_IN_PRODUCTION=true`. Without that exact value,
   `npm run build` leaves out all code for the backend, whatever the other settings say.
2. The tool's own switch is exactly `true`: `NEXT_PUBLIC_ROTATE_PDF_BACKEND_PILOT`,
   `NEXT_PUBLIC_COMPRESS_PDF_BACKEND_PILOT`, `NEXT_PUBLIC_EXTRACT_PDF_PAGES_BACKEND_PILOT` or
   `NEXT_PUBLIC_DELETE_PDF_PAGES_BACKEND_PILOT`.
3. `NEXT_PUBLIC_API_BASE_URL` has no path. With `npm run dev` it is a `localhost` or `127.0.0.1` address, in a
   published build a public `https` address.

`NEXT_PUBLIC_API_TRANSFER=presigned` sends files straight to and from storage. It must match the API's
`TRANSFER_MODE`. See [SERVERLESS_ARCHITECTURE.md](../SERVERLESS_ARCHITECTURE.md).

If a value is not valid, the pilot stays off and the terminal running `npm run dev` says why. There is no
switch on the page.

**To disable it,** set the flag to `false` or delete `.env.development.local`, then restart `npm run dev`.

## Running it locally

1. Start PostgreSQL and Redis, set up `backend/.env`, and apply the migrations, as described in
   [README.md](README.md). Keep `CORS_ORIGINS=http://localhost:3000`.
2. From `backend/`, start the API, the worker and the cleanup process, each in its own terminal:

   ```bash
   python -m uvicorn app.main:create_app --factory --reload
   python -m app.worker
   python -m app.cleanup --interval 60
   ```

3. In the repository root, create `.env.development.local`. Git ignores it.

   ```text
   NEXT_PUBLIC_ROTATE_PDF_BACKEND_PILOT=true
   NEXT_PUBLIC_COMPRESS_PDF_BACKEND_PILOT=true
   NEXT_PUBLIC_EXTRACT_PDF_PAGES_BACKEND_PILOT=true
   NEXT_PUBLIC_DELETE_PDF_PAGES_BACKEND_PILOT=true
   NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
   ```

4. In the repository root, run `npm install` once, then `npm run dev`.
5. Open http://localhost:3000/rotate-pdf/, or `/compress-pdf/`, `/extract-pdf-pages/` or `/delete-pdf-pages/`, and choose a PDF. The page says "Secure cloud processing" when it is on.
   Use `localhost`, not `127.0.0.1`: the API accepts only the exact origin in `CORS_ORIGINS`.

Never put a password, token or key in a variable that starts with `NEXT_PUBLIC_`.

## Where the code is

| File | Purpose |
| --- | --- |
| `lib/pilot-config.ts` | Checks the settings, with one switch for each tool |
| `lib/processing.ts` | The texts about where files are processed. They follow the same switches |
| `lib/pdf-pilot.ts` | Requests, polling, messages and the added buttons, for every tool |
| `app/[slug]/pdf-pilot.tsx` | Loads the pilot on a tool's page |
| `app/[slug]/page.tsx` | Decides whether to load it |
| `public/toolnest.js` | Small additions that hand the chosen file to the pilot if it is loaded |
| `scripts/test-pilot.mjs` | Automated tests without a browser |
| `scripts/test-pilot-browser.mjs` | The complete workflow in Chrome, run by GitHub Actions |

## What happens

Nothing is sent when a file is chosen. When the user clicks Rotate PDF:

| Step | Request | Shown |
| --- | --- | --- |
| Check pages and size (25 MiB) | None | An error, if there is one |
| Upload | `POST /api/v1/files/upload`, field `file` | "Uploading your PDF…" |
| Create the job | `POST /api/v1/jobs` with the body below | "Uploaded. Waiting to start…" |
| Poll | `GET /api/v1/jobs/{job_id}` every second, after 10 seconds every 3 | The same, then "Rotating pages…" |
| Download | `GET /api/v1/jobs/{job_id}/download` | "Getting the rotated PDF…" |
| Check the result and offer it | None | "Done" and the usual download button |
| Remove the server's copies | `DELETE /api/v1/jobs/{job_id}` | Nothing |

```json
{"file_id": "...", "tool": "rotate-pdf", "parameters": {"angle": 90, "pages": "1-3, 5"}}
```

- No percentage is shown, because `progress` moves in steps and says nothing about the time left.
- The button is disabled during a run, so repeated clicks do not start a second job.
- **Cancel**, choosing another file, or leaving the page stops the run and asks the server to delete the
  job. If no job exists yet, an upload cannot be deleted and expires after 10 minutes.
- After a refresh nothing resumes: the file has to be chosen again.
- After 1 minute the page says that it is still working. Polling stops after 6 minutes. Trying again continues with the same job.

## Compress PDF

The steps, buttons and failures are the same. The differences:

- The body is `{"file_id": "...", "tool": "compress-pdf", "parameters": {"level": "balanced"}}`. The page's Level
  menu gives `balanced`, `small` or `quality`.
- When done, the page shows the original size, the new size and the percentage in its usual boxes. They are measured
  from the two files.
- If the server cannot make the file smaller, the page says "No reduction" and offers no download. The upload is
  kept, so another level can be tried without uploading again.
- The **Scanned PDF** method always runs in the browser, and nothing is uploaded.
- A digitally signed PDF is refused, because compressing would break the signature. The browser version does not check
  for this.

## Extract PDF Pages and Delete PDF Pages

- The body's `parameters` are `{"pages": "1-3, 5"}`: the pages to extract, or the pages to delete.
- The page checks the selection first. An empty or wrong one, or deleting every page, uploads nothing.
- The finished file must have the number of pages selected at the click, also if the selection was changed meanwhile.
- The server's result also keeps bookmarks, working form fields and layers, which the browser version drops.

## When something fails

| Situation | Message and choices |
| --- | --- |
| Over 25 MiB | Not uploaded. Browser processing is offered; its 50 MB limit is unchanged |
| Not reachable, or a 5xx answer | Try again, or use the browser |
| 429 | Too many uploads or requests, or the file has unfinished jobs: wait, then try again |
| 401, 404 or 410 | The copy has expired. Trying again uploads the file again |
| 413 or 415, or a damaged or protected PDF | Use the browser |
| Temporary processing fault or timeout | Try again, or use the browser |

The page never retries an upload or switches to the browser by itself. **Rotate in my browser instead**
runs the original code on the same file. Trying again reuses the upload while the server still has it.

## Privacy and security

- The access token is kept in a private variable and sent only in the `X-Access-Token` header. It is
  never put in a URL, browser storage, the page or a log.
- The file's name is not sent; the server receives `document.pdf`.
- Server messages are not shown. The page has its own text for each case.
- Requests carry no cookies and do not follow redirects.

## Tests

```bash
npm run test:pilot
```

This needs Node 22.18 or newer, but no browser, server or installed packages.

The job "PDF pilots in Chrome" in `.github/workflows/backend-tests.yml` runs on every push to
`backend-phase-2` and on pull requests. It starts PostgreSQL 17, Redis 7, the API, the worker, the cleanup
process and the site, then runs `scripts/test-pilot-browser.mjs`:

- upload, job, processing, download, saving the file, and removal of all server copies from disk;
- cancelling, and browser processing of a file the server refuses;
- an expired copy and an unreachable server, each followed by a successful second try;
- a file over 25 MiB, which must not be uploaded and still rotates in the browser;
- compressing a photo, a file that cannot get smaller, and the Scanned PDF method, which must not upload;
- extracting and deleting pages, wrong selections, which must not upload, and the browser versions of both;
- the label on each page, which must say "cloud" with the pilot and "browser" in a published build;
- a published build made with every flag set to `true`, which must not contain the pilot;
- no access token or file name in logs or URLs.

It uses local storage. The same 18 tests passed on a laptop on 2027-01-01 with a real R2 bucket, PostgreSQL, Redis and Linux workers.

To run it yourself, start everything as described above with an empty storage directory and
`RATE_LIMIT_UPLOADS_PER_MINUTE=60`, because the tests upload more than 10 files a minute, send the output of
the three backend processes to `.log` files, set the variables listed at the top of the script, and run
`npm run test:pilot:browser`. On Windows, set `CHROME_PATH` if Chrome is in `C:\Program Files (x86)`.

On 2026-12-29 a wider set was run by hand in Chrome, with SQLite and a Redis imitation in place of
PostgreSQL and Redis. It covered success, page selection, repeated clicks, invalid,
damaged and oversized files, failures of the upload, the job and the API, expiry, cancelling, changing the
file, refreshing, and browser processing after a failure. Those scripts are not in the repository.

To check by hand: rotate selected pages; stop the API and try again; choose a PDF over 25 MiB; refresh during
a run; then turn the pilot off and rotate again.

## Known limitations

- It has not been tried in Firefox or Safari.
- An upload without a job cannot be deleted early.
- Deleting on refresh or close is a best effort. If the request is lost, the files expire within 2 hours.
- The page opens the PDF in the browser first, so files the browser cannot read never reach the server.

## Before any public use

1. Have the [privacy text](DEPLOYMENT_READINESS.md#privacy-text) checked. It changes by itself once `cloudTools` in
   `lib/pilot-config.ts` lists a tool, so a production connection must go through that function.
2. Deploy the backend on Linux with HTTPS, and set up the proxy as [README.md](README.md#rate-limits) describes.
3. Replace the development-only checks deliberately, after a security review.

Rotate PDF gains little from a server. A tool that browsers do badly, such as Compress PDF, is a better first
public candidate.
