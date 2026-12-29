# Connecting the Rotate PDF page to the backend

A plan only. No website file has been changed, and the page still works entirely in the browser.

## How the page works today

The tool is in `public/toolnest.js` (`'rotate-pdf'`, built on `pdfShell`).

- One PDF is opened in the browser with `pdf-lib`; thumbnails come from a preview library.
- `#rg` holds the page ranges and `#an` the angle. The thumbnails and `#rg` update each other.
- `#go` runs the rotation, and `#out` shows a download link named `rotated.pdf`.
- Errors appear in `#out`. The page states a 50 MB limit.

## Recommendation

**Keep browser processing as the default for this tool.** It is private, immediate and already works.
Rotate PDF on the server proves the pipeline but gives visitors nothing new. Connect the site first
for a tool that browsers do badly, and use this plan as the pattern.

## Before connecting any tool

1. **Update the privacy text.** `lib/site.ts` says "The tool code does not send your files to our
   servers." `lib/content.ts` says files are processed in the browser and not uploaded. Both would be
   untrue for a connected tool. Say what is uploaded, why, and that files are deleted after an hour.
2. **Tell the user on the page**, before they start, that this tool uploads the file.
3. Pass the integration tests in GitHub Actions, deploy the backend with HTTPS, and add rate limiting.
4. Add the site's origin to `CORS_ORIGINS`.

## Requests

The base address would come from a build setting such as `NEXT_PUBLIC_API_URL`. When it is empty, the
page behaves exactly as today.

| User action | Request | Keep from the response |
| --- | --- | --- |
| Clicks Rotate PDF | `POST /api/v1/files/upload`, multipart field `file` | `file_id`, `access_token` |
| (continues) | `POST /api/v1/jobs` with the body below | `job_id` |
| (waits) | `GET /api/v1/jobs/{job_id}` | `status`, `progress`, `error` |
| (completed) | `GET /api/v1/jobs/{job_id}/download` | The PDF, as a blob |
| Changes file or leaves | `DELETE /api/v1/jobs/{job_id}` | Nothing |

```json
{"file_id": "...", "tool": "rotate-pdf", "parameters": {"angle": 90, "pages": "1-3, 5"}}
```

- Every request after the upload needs the `X-Access-Token` header. Keep the token in a variable only:
  not in the URL, local storage or analytics.
- `angle` must be a number, so convert the value of `#an`. `pages` accepts the same format as `#rg`.
- Upload on click, not on file selection, so that nothing is sent while the user is only looking.

## Polling

Wait 1 second, then check every second for 10 seconds, then every 3 seconds. Stop after 3 minutes with
a message. Pause while the tab is hidden, and cancel when the user picks another file.

## Download

A plain link cannot send the token header. Fetch the result as a blob and pass it to the page's
existing `mk(blob, name)` helper, so the result looks the same as today.

## Loading and error states

| Situation | What the page shows |
| --- | --- |
| Uploading | The existing busy state, with "Uploading" |
| `queued` | "Waiting to start" |
| `processing` | "Rotating", with `progress` |
| `failed` | `error.message`, which is safe to display |
| 413 or 415 | `error.message` from the response |
| 422 | "Check the pages and angle", next to the fields |
| 404 on a job | "This file has expired. Please add it again" |
| 429 when creating a job | Wait for the file's other jobs to finish, then try again |
| 503, or no connection | Fall back to browser processing |

## Fallback

For a tool that also exists in the browser, use the browser version when the API address is not set,
the API is unreachable or returns 503, or the file exceeds the server's 25 MiB limit but not the
page's 50 MB. Do not fall back after `failed`: the browser would refuse the same file.

## Checks when it is built

Test the page with the API on, off and failing halfway; selected and all pages; a protected and a
damaged PDF; and a file between 25 and 50 MB. Run `npm run build` and `npm run verify:seo`, and confirm
that no other tool page changed.
