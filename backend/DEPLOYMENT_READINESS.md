# Deployment readiness

**Status on 2027-01-01: ready for private staging, not ready for public use.** Nothing has been bought, set up or deployed.
[STAGING_PLAN.md](STAGING_PLAN.md) has the plan and order of work; this page says what is proven and what is missing.

## Evidence so far

| Area | State |
| --- | --- |
| API, worker and cleanup with PostgreSQL 17 and Redis 7 | Passed in [GitHub Actions](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/53028504111) at `6d58a43`, with the pilots in Chrome |
| Isolation of PDF processing on Linux | All 24 escape attempts are blocked, outside Docker and [inside the container](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/53028504188). All succeed without the isolation, so Docker hides none |
| Docker setup ([../deploy/](../deploy/README.md)) | Passed at `6d58a43` in production mode: a PDF from upload to deletion, restrictions, networks, secrets, limits per visitor, crash and restart. **Not on a real server** |
| Real Cloudflare R2 with PostgreSQL, Redis and Linux workers in containers | Tested on a laptop on 2026-12-31 and 2027-01-01: all services reach it, all four tools work from the website, and all objects were deleted |
| Real 1-hour and 2-hour limits with R2 | Tested on 2026-12-29 and 30 on Windows. Files were deleted within about 75 seconds of their limit, or once a late job had finished. [Details](PDF_PLATFORM.md#cloudflare-r2) |
| Load with R2 | 414 jobs on a laptop, none lost: 410 finished and 4 failed for a correct reason. Three threads: about 3 small jobs a second |
| Storage limits | Tested on 2027-01-01 with two API processes, three addresses, a small storage cap and Redis stopped: every limit held, and it recovered by itself |
| Failures | R2 unreachable for 32 seconds, PostgreSQL stopped, Redis stopped, worker killed: no job lost. Interrupted jobs finished after up to 4 minutes 20 seconds |
| Backup and restore | A copy restored into new volumes had identical data. An encrypted copy, sent away and opened again, too; changed copies and wrong keys are refused |
| Known vulnerabilities | All four images scanned. The 18 newest entries were [reviewed on 2027-01-01](../deploy/README.md#review-of-2027-01-01). `CVE-2026-95619` is still not ruled out |
| Website texts | Each tool page says where files are processed, and the text follows the tool's real mode. See [Privacy text](#privacy-text) |
| A real server, and long operation | **Not tested** |

## Before public use

| Item | State | Blocks the public start? |
| --- | --- | --- |
| Privacy text for both ways of processing | **Done**, except for a legal check and naming the server company | The legal check |
| Worker size, vulnerability review | **Done** | No |
| Caddy with Go 1.27.5 | **Done:** [built by `compose.yml`](../deploy/README.md#caddy-with-the-fixed-go) | No |
| [Abuse of storage](#abuse-of-storage) | **Done** | No |
| Encrypted backups elsewhere | [`backup.sh send`](../deploy/README.md#a-copy-in-another-place) is built and tested with a folder in place of a bucket. Pending: the bucket and key, which you create | **Yes** |
| Alarms by email | Pending: [`monitor.py`](../deploy/README.md#monitoring) works, but needs an outside service, which you choose | **Yes** |
| The website's connection to the API | Pending: works only in local development, deliberately. Needs a reviewed change | **Yes** |
| Security review by someone else | Pending | **Yes** |
| Load test on the real server | Pending: possible once staging runs | **Yes** |
| Plan for incidents and for changing passwords | Pending | **Yes** |
| [Jobs that take long](#long-waits) | **Done** | No |
| Scans between pushes | Pending: needs the workflow on `main` | No |

**Before staging** nothing in the code is missing. `docker-tests.yml` must have passed for the version that is installed, and the
[decisions in the plan](STAGING_PLAN.md#your-decisions) are still open.

## Abuse of storage

**The problem.** All files together may use 5 GiB (`MAX_STORED_BYTES`). Before these limits, 4 addresses could fill it within an hour with uploads. A single address could do it with **one** upload:
every change of the settings made another stored result, without any limit.

**Built and tested on 2027-01-01:**

| Limit | Default | Setting | Answer |
| --- | --- | --- | --- |
| Uploads for each address | 300 MB within 60 minutes, besides 10 a minute and 60 an hour | `UPLOAD_BYTES_PER_HOUR` | 429 `upload_allowance_used`, with the minutes to wait |
| At the same time for each address | 3 | `MAX_CONCURRENT_UPLOADS_PER_VISITOR` | 429 `uploads_in_progress` |
| At the same time in total | 20 | `MAX_CONCURRENT_UPLOADS` | 503 `too_many_uploads` |
| An upload that no job uses | Expires after 10 minutes. The first job extends it to 1 hour after the upload | `UNUSED_UPLOAD_SECONDS` | 404 |
| Results of one upload, together | Twice its size plus 10 MB | Fixed | The job fails with `too_many_results` |
| Uploads in total | 90% of the storage. The rest is kept for results of jobs already accepted | `UPLOAD_STORAGE_PERCENT` | 503 `storage_full` |
| Alarm | 70% | `STORAGE_ALERT_PERCENT` | `monitor.py` reports `storage_filling_up` |

- **Counting:** in Redis, so the limits hold across several API processes. Bytes are reserved before the body is read. Only stored files count in the end, so a failed upload costs no allowance.
- **Sliding hour:** the allowance comes back bit by bit, so nobody gets two of them around the full hour.
- **Without Redis:** no uploads. Other requests are still limited, but each API process then counts by itself.
- **After a crash:** a place among the simultaneous uploads frees itself after 150 seconds.
- **Normal visitors:** 11 files of the largest size, or 60 small ones, fit into an hour. An office or a mobile network that shares one address shares the allowance too; raise the setting if that becomes a problem.

**What remains.** 16 or more addresses together can still fill the uploads' part within an hour, or fewer that also store many results. Then new uploads are refused, accepted jobs still finish, the alarm reports it, and it
empties by itself within 1 to 2 hours. No limit for each address stops someone with hundreds of them. If that really happens, use Cloudflare Turnstile or its proxy; both bring in another company and need the privacy text
changed. `MAX_STORED_BYTES` can go up to 9 GB within R2's free 10 GB.

## Security review

Our own review of 2027-01-01, from the code, the tests and the running containers. It does **not** replace the review by someone else.

| Area | State |
| --- | --- |
| Access | No accounts. Each upload has a random 256-bit token, stored only as a hash and compared in constant time. A wrong token and a missing job give the same answer. All endpoints are listed and checked in `test_access.py` |
| Uploads | One PDF up to 25 MB, checked by content. Everything else about it is examined only in the isolated process |
| Limits | [Abuse of storage](#abuse-of-storage), jobs, requests and body sizes. They hold without Redis and across processes |
| PDF processing | All 24 escape attempts are blocked. No network, no secrets, limits on memory, time and output |
| Storage | Private bucket, random names without user data, files only through the API, always as a download |
| Errors and logs | Fixed messages. Tests check that no token, file name, address or internal detail appears |
| Secrets | Mounted files only. `smoke_test.py containers` looks for their **values** in every process, `docker inspect`, logs and image history |
| Database and Redis | Internal network, no ports, passwords. The application's account cannot change tables |
| HTTPS | Caddy, with certificates always checked, also towards R2 |
| Python packages, images | [Reviewed](../deploy/README.md#known-vulnerabilities). `CVE-2026-95619` is not ruled out |
| Website packages | `npm audit`: 4 issues in PostCSS, highest severity high, through Next.js. PostCSS runs only during the build, on our own CSS, and is not part of the published files. The offered fix is a jump to Next.js 16, so it was not made |

**Open, for the production server:** switch on HSTS once HTTPS is certain to stay, consider a Content-Security-Policy for the website, and ask the reviewer to look first at `app/tools/isolation.py`, `app/middleware/rate_limit.py`,
`CVE-2026-95619` and the libraries inside `pikepdf`.

## Long waits

The website waits up to 6 minutes for a job (`WAIT_LIMIT_MS` in `lib/pdf-pilot.ts`) and says after 1 minute that it is still working. A job whose worker was killed finishes after up to 4 minutes 20 seconds, so visitors
now get its result. After 6 minutes nothing is lost either: trying again continues the same job without a new upload. Recovering faster would risk starting a job twice that is only slow.

## Server

- **Recommended:** 2 processor cores, 8 GB memory, 100 GB disk, x86-64, Ubuntu 24.04 (Linux 6.2 or newer with Landlock).
- Memory limits: worker 3.5 GB for 3 jobs at once, PostgreSQL 1 GB, API 512 MB, cleanup, Redis and Caddy 256 MB each: 5.75 GB together. [Reasons and measurements](../deploy/README.md#worker-size).
- Processor: a typical job needs 0.2 to 0.5 seconds, the heaviest one measured 2 seconds.

## Packaging and services

- One image for API, worker and cleanup, plus PostgreSQL 17, Redis 7 and Caddy. No root, read-only system, no extra privileges.
- One API process is enough. The limits also hold across several, if they use the same Redis. Several workers
  are fine. Cleanup must always run; two at once are harmless.
- Run migrations as a separate step before the update. There are two so far, and both can be undone.
- PostgreSQL and Redis get no public ports. Redis must refuse new data when full (`noeviction`), and save to disk. Losing Redis is
  survivable: waiting jobs are sent again from the database.

## HTTPS and reverse proxy

- Only the proxy is public. The API listens on an internal address.
- Rate limits depend on the visitor's address. uvicorn trusts the forwarded address only from `127.0.0.1` by default; in containers set
  `--forwarded-allow-ips` to the proxy's address, **never to `*`**. Test that two visitors get separate limits.
- The proxy must allow uploads of 26 MB that take up to 2 minutes, and must not store requests or responses.

## Settings and secrets

| Setting | Where | Secret? |
| --- | --- | --- |
| `SITE_DOMAIN`, `API_DOMAIN`, `ALLOWED_ADDRESSES`, `ROBOTS_TAG`, `SITE_DIR`, `SECRETS_DIR`, `IMAGE_TAG`, `COMPOSE_FILE` | `deploy/.env` | No, and never put one there |
| `DATABASE_URL`, `REDIS_URL`, `HEALTH_TOKEN` | `app.env` or `app-r2.env` in `SECRETS_DIR`, made by the [setup script](../deploy/README.md#first-setup-on-a-server) | **Yes** |
| `R2_ENDPOINT_URL`, `R2_BUCKET`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` | `app-r2.env` only | **Yes** |
| `ENVIRONMENT=production`, `CORS_ORIGINS` (https only), `STORAGE_PROVIDER`, `WORKER_THREADS` | Set by the Compose files | No |
| `NEXT_PUBLIC_SITE_URL` | When the website is built | No: it is part of the pages |

- [.env.example](.env.example) lists the optional limits. Their defaults are meant for production.
- Create new values for the server. Use a separate bucket and key for development, staging and production.
- With Docker they are files mounted into the services that need them, never in the image, in Git or in the containers' environment.
  Docker administrators can still read them: see [Secrets](../deploy/README.md#secrets).

## Cloudflare R2

- Private bucket, no public address, key limited to the bucket, and the 1-day lifecycle rule as a backup.
- With the example systemd services, which the Docker setup replaces, remove the worker's two `IPAddress` lines: it needs access to R2.

## Monitoring and backups

- Every 5 minutes: `monitor.py`, with an outside service that notices when its signal stops.
- Every night: `backup.sh create`, then `backup.sh send` to another private bucket, kept 8 days. Practise a restore on the server before launch.
- A copy keeps the names of files that were stored at that moment for up to 8 days. The website sends `document.pdf` instead of the real name, so this matters only if something else uses the API.
- Never back up user files. Turn off server snapshots, or make sure that no user files are on the disk.

## Costs

Checked on 2026-12-30. Confirm at checkout.

| Item | Expected |
| --- | --- |
| Server, for example Hostinger KVM 2 | about $9 a month at first, $15 after renewal, before tax |
| R2 storage | $0. The app stores at most 5 GiB, below the free 10 GB; more costs $0.015 per GB and month |
| R2 requests | $0 at first. Free each month: 1 million writes and 10 million reads. Then $4.50 and $0.36 per million |
| R2 downloads | Free |

**Billing risks:** a job needs 2 writes and about 3 reads, so the free writes last for about 500,000 jobs a month. The app limits storage but
not the total number of requests, and objects it lost track of do not count towards its limit; the lifecycle rule removes those after a day. Do not
raise `MAX_STORED_BYTES` above 9 GB without expecting a bill, use Standard storage only, and set a usage notification in the Cloudflare dashboard.

## Recovery

| What fails | What happens | What to do |
| --- | --- | --- |
| Worker or a job | Cleanup restarts the job, up to 2 times | Nothing |
| Redis loses its data | Waiting jobs are sent again from the database | Nothing |
| PostgreSQL stops | The API answers 503; jobs finish after it returns | Look at its log |
| R2 is unreachable | New uploads get 503; running jobs are repeated | Check Cloudflare's status |
| Database damaged | Up to a day of records is lost. No visitor's file has to be recovered, because files live 2 hours at most | [Restore a copy](../deploy/README.md#backups) |
| Server lost | Everything stops until a new server is set up | Needs the backup elsewhere, and the secrets kept in a password manager |

## Privacy text

`lib/processing.ts` decides which text the website shows. It asks the same switch that connects a tool to the backend, so a page cannot promise something that the tool does not do:

- **Published website today:** all 39 tools work in the browser, and every page says so. The privacy policy says that no tool uses cloud processing at the moment.
- **As soon as a tool is connected:** its page says "Secure cloud processing", with upload and deletion, and the homepage, category pages, FAQ, About page, Terms, privacy policy and search descriptions change by themselves.

This can be seen now with the [pilots](FRONTEND_INTEGRATION.md#turning-it-on-and-off). The times in it are the defaults of `UNUSED_UPLOAD_SECONDS`, `FILE_RETENTION_SECONDS`, `FILE_MAX_LIFETIME_SECONDS` and
`METADATA_RETENTION_SECONDS`. **Change the text together with those settings.**

Before a tool is connected: have the text checked for the countries you serve, name the server company, and give a contact for questions and abuse.
