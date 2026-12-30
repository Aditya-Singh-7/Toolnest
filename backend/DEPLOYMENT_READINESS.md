# Deployment readiness

**Status on 2026-12-30: not ready for public use. Packaged with Docker; all container tests passed in GitHub Actions at `1574db5`.** Nothing has been bought,
set up or deployed. [STAGING_PLAN.md](STAGING_PLAN.md) has the plan and order of work; this page says what is proven and what is
missing.

## Evidence so far

| Area | State |
| --- | --- |
| API, worker and cleanup with PostgreSQL 17 and Redis 7 | Tested in [GitHub Actions](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/52751481301) at `1574db5`: 522 unit and 73 integration tests, and the pilots in Chrome |
| Isolation of PDF processing on Linux | Tested at `1574db5`, outside Docker and [inside the container](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/52751481329). All 24 escape attempts are blocked, and all succeed without the isolation, so Docker hides none |
| Docker setup ([../deploy/](../deploy/README.md)) | Tested at `1574db5` in production mode with local storage: a PDF from upload to deletion, restrictions, networks, secrets, database account, limits per visitor, crash and restart. **Not on a real server**, and with Caddy's own test certificates |
| Networks with R2 switched on | Tested at `1574db5` with made-up keys: only the API, worker and cleanup get out |
| Known vulnerabilities in all four images | [Scanned](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/52751481329) at `1574db5`: 427 entries, none new. The review identified no confirmed visitor-exploitable vulnerabilities in the tested configuration. However, the exploitability of CVE-2026-95619 could not be ruled out. See the [detailed assessment](../deploy/README.md#known-vulnerabilities). |
| Real Cloudflare R2, with the real 1-hour and 2-hour limits | Tested from a Windows laptop on 2026-12-29 and 30, with SQLite and a Redis imitation. Files were deleted within about 75 seconds of their limit, or once a late job had finished. [Details](PDF_PLATFORM.md#cloudflare-r2) |
| Real R2 together with PostgreSQL and Redis on Linux, or inside containers | **Not tested** |
| The pipeline with PostgreSQL 17, Redis 7 and an S3-compatible server (SeaweedFS) in containers | Tested on 2026-12-31 on a laptop, including crashes and cleanup. **Not Cloudflare R2** |
| Backup and restore | Tested on 2026-12-31 on a laptop: a copy restored into new volumes had identical data |
| Load | Tested on 2026-12-31 on a laptop with small PDFs: 331 of 331 jobs, 5.5 a second; when overloaded it refused new jobs and finished the accepted ones |
| Long operation | **Not tested** |

## Blockers

**Before staging**

None in the code. `docker-tests.yml` must have passed for the version that is installed. The server, its domain and the
[decisions in the plan](STAGING_PLAN.md#your-decisions) are still open.

**Before public use**

1. **Privacy text.** The website says that files are not sent to our servers. That is true today, and would be false once a backend
   tool is public. See [the draft](#privacy-text) below.
2. **Backups elsewhere.** [`backup.sh`](../deploy/README.md#backups) makes copies and proves that they can be restored, but they are not encrypted and stay on the
   same server. A timer has to be set up on the server.
3. **Alarms.** [`monitor.py`](../deploy/README.md#monitoring) checks everything, but someone must be told: choose an outside service and set up the timer.
4. **Abuse from many addresses.** Limits are per visitor. `MAX_STORED_BYTES` protects storage, but a few dozen addresses can
   fill it and block everyone else.
5. **The website's connection.** The pilots work only in local development and accept only a local API. Going public needs a
   deliberate, reviewed change.
6. **Dependencies.** The image uses lock files with hashes for all Python packages. `docker-tests.yml` scans all four images at each push
   and marks new findings, but nothing scans between pushes. The [known ones](../deploy/README.md#known-vulnerabilities) were reviewed on
   2026-12-30. Still needed: a Caddy image built with Go 1.27.5 or later, and another review before the start.
7. A load test on the real server, a security review by someone else, and a plan for changing passwords and handling incidents.

## Server

- 2 processor cores, 8 GB memory, about 100 GB disk, x86-64, Linux 6.2 or newer with Landlock. Ubuntu 24.04 fits.
- Memory limits: worker 2.5 GB, API 512 MB, cleanup 256 MB, PostgreSQL 1 GB, Redis 256 MB: about 4.5 GB.

## Packaging and services

- One image for API, worker and cleanup, plus PostgreSQL 17, Redis 7 and Caddy. No root, read-only system, no extra privileges.
- Run exactly **one API process per server** or accept that the limits on simultaneous uploads apply to each process. Several workers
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

- Required: `ENVIRONMENT=production`, `DATABASE_URL`, `REDIS_URL`, `HEALTH_TOKEN`, `CORS_ORIGINS` (https only), `STORAGE_PROVIDER=r2` and the
  four `R2_` values. [.env.example](.env.example) lists the rest.
- Create new values for the server. Use a separate bucket and key for development, staging and production.
- With Docker they are files mounted into the services that need them, never in the image, in Git or in the containers' environment.
  Docker administrators can still read them: see [Secrets](../deploy/README.md#secrets).

## Cloudflare R2

- Private bucket, no public address, key limited to the bucket, and the 1-day lifecycle rule as a backup.
- The worker needs outgoing access to R2: remove the two `IPAddress` lines from the example service.

## Monitoring and backups

- Every 5 minutes: `monitor.py`, with an outside service that notices when its signal stops.
- Every night: `backup.sh create`, then an encrypted copy in another private bucket, kept 7 days. Practise a restore on the server before launch.
- **Decide before launch:** a copy keeps the names of files that were stored at that moment for up to 7 days. The privacy text below must say so, or `KEEP_DAYS` must be lower.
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

## Privacy text

A draft for the day a backend tool becomes public. **Not published. Have it checked for the countries you serve.**

> Most ToolNest tools work inside your browser and do not upload your files. Tools marked "Processed on our server" are different. When you start one,
> your file is sent over an encrypted connection to our server and stored with Cloudflare R2. It is used only to make your result. Uploads are deleted
> about 1 hour after they arrive, results about 1 hour after they are made, and nothing is offered for longer than 2 hours after the upload.
> You can delete a result earlier. Deletion can take a few minutes. File names are erased together with the file; technical records without names
> or contents are kept for about 7 days. Your address is used in scrambled form for up to an hour to prevent abuse. Do not upload documents that you are not
> allowed to share.

The Terms, the About page and each tool's own text make the same "in your browser" promise and need the same change. Name the server company too,
and give a contact for questions and abuse.
