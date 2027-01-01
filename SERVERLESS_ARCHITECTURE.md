# Serverless architecture

The backend runs in two ways from one code base. Settings choose between them; no logic exists twice.

| | VPS version (`deploy/`) | Serverless version (`deploy/serverless/`) |
| --- | --- | --- |
| Queue (`QUEUE_PROVIDER`) | `redis`, with Dramatiq | `cloud_tasks` |
| Files (`TRANSFER_MODE`) | `direct`: through the API | `presigned`: browser to R2 and back |
| Limits per visitor | counted in Redis | counted in PostgreSQL |
| Worker | `python -m app.worker` | `app.worker.http`, a private web service |
| PDF isolation (`ISOLATION`) | `landlock`, with seccomp | `cloud_run_sandbox` |
| Cleanup | `python -m app.cleanup` | Cloud Scheduler calls the worker |

The defaults are the VPS version. Its exact state before this work is the tag
`vps-backend-baseline-2027-01-01`.

**Status: runs on staging at Google. The website is not online, and nothing is public.**

## The way of a job

```text
Browser ── static pages ──────────── Cloudflare Pages
  │ 1 POST /files/uploads            Cloud Run API ── limits, records ── Neon PostgreSQL
  │ 2 PUT file ───────────────────── Cloudflare R2
  │ 3 POST /jobs                     Cloud Run API ── task ── Cloud Tasks
  │                                                             │ 4 signed token (OIDC)
  │                                  R2 ── file ── private Cloud Run worker ── status ── Neon
  │ 5 GET /jobs/ID (polling)         Cloud Run API
  │ 6 GET /jobs/ID/download-link, then the result from R2
  └ 7 DELETE /jobs/ID
Cloud Scheduler ── every 15 minutes: worker /internal/cleanup; every night: backup jobs
```

1. The API checks name, type, size and the visitor's limits, and returns a link for one upload.
2. R2 accepts exactly the announced size and type, once. The link works for 5 minutes.
3. Before it creates the job, the API looks at the size and the last 2 KB of the file in R2.
4. Cloud Tasks calls the worker. The message holds only the job's ID.
5. The page shows real states and the real upload percentage. It asks every 0.4 s at first, then less often.
6. The link to the result works for at most 5 minutes, and never beyond the job's expiry.

## When something goes wrong

| Event | What happens |
| --- | --- |
| A task arrives twice | The first one takes the job in the database; the others do nothing |
| A job fails for a temporary reason | It is sent again after a delay, at most twice (`JOB_MAX_RETRIES`) |
| The worker dies during a job | Cloud Tasks asks again. After 4 minutes the first attempt counts as lost and the job restarts |
| Cloud Tasks cannot be reached | The job stays in the database; the next cleanup sends it |
| A file never arrives | Its record expires after 10 minutes |
| The database cannot be reached | No upload is accepted. Nothing is let through without limits |

## Limits on size and cost

- API: at most 3 instances (staging 2), 40 requests each, 1 CPU, 512 MiB.
- Worker: at most 5 instances, **one job each**, 1 CPU, 2 GiB. Cloud Tasks sends at most 5 at once.
- Database connections: at most 3 × 5 + 5 × 2 = 25. Both use Neon's direct address, because its pooler refuses the
  statement timeout that is set for every connection.
- No instance is kept running (`min-instances 0`), so the first job after a pause waits for a start.

The 2 GiB hold `/tmp`, which is memory on Cloud Run: up to 25 MB of input, 100 MB of output, and a tool that may use 1 GiB.

## PDF isolation

PDFs come from strangers, so the process that opens one must not reach anything else. The VPS version uses Landlock, which
Cloud Run does not offer according to an independent test. Google's own answer is
[Cloud Run sandboxes](https://docs.cloud.google.com/run/docs/configuring/services/sandboxes): no network, no environment
variables, no credentials, read-only files. **They are a preview feature, without Google's usual guarantees.**

- A sandbox can read its container's files. That is why an instance never has two jobs, and holds no secret in a file.
- The job's own folder is mounted at its own path, because a sandbox cannot create a new one.
- At start the worker tries to break out: network, metadata server, writing, environment, files of other jobs. If anything works, **it does not start**.
- After a timeout the instance is replaced, since what still runs in a sandbox cannot be seen.

It works on staging since 1 January 2027. If Google changes the feature, the worker can stay on a VPS with Landlock. Do not switch the check off.
