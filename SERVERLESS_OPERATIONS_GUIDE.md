# Running the serverless version

Commands use the staging names. Start in `deploy/serverless`, signed in with `gcloud auth login`.

## Every day: nothing

Cleanup runs every 15 minutes, the backup at 02:15 UTC, its check at 02:45. `deploy.sh alerts` watches two things:

| Warning | Means | Look at |
| --- | --- | --- |
| "the API does not answer" | Two of three places in the world got no answer for 5 minutes | The budget first: **at 100 % Google pauses Cloud Run**, see below |
| "errors in the log" | A backup, a schedule, a worker's start or the application failed | The log, as below |

**Without `ALERT_EMAIL` in `settings`, warnings appear only in Google's console** under Monitoring > Alerting. Enter an address, then repeat `bash deploy.sh alerts`.

## Is everything well?

```bash
bash deploy.sh verify
```

It tests from outside: the API, the private worker, database, storage, cleanup, queue, storage use, failed jobs, CORS, and that
no visitors' addresses are logged. Right after a first installation "cleanup" is wrong for up to 15 minutes.

## Reading the log

```bash
# What failed today
gcloud logging read 'resource.labels.service_name:"toolnest-staging" AND (severity>=ERROR OR jsonPayload.level="ERROR")' --freshness 1d
# The life of one job, with the time of each step
gcloud logging read 'jsonPayload.job_id="ID"' --freshness 1d
```

The log has no file names and no visitors' addresses, and none may ever be added.

## When something is wrong

| Problem | Do this |
| --- | --- |
| Jobs wait, "queue" is wrong | `gcloud tasks queues describe toolnest-staging-jobs --location asia-southeast1`: is it paused? Then `... queues resume ...` |
| A worker died during a job | Nothing. After 4 minutes the job starts again, at most twice |
| "No Cloud Run sandbox" in the log | The worker refuses to work without isolation. Roll back; **never switch the check off** |
| "Database unavailable" | Neon's status page, and the project's used hours: the free plan stops when they run out |
| Storage above 70 % | `verify` reports "usage". Cleanup should have deleted the files: read its log |
| A bad release | [SERVERLESS_ROLLBACK.md](SERVERLESS_ROLLBACK.md) |
| Abuse or rising cost | `gcloud tasks queues pause toolnest-staging-jobs --location asia-southeast1`. Visitors then see their job wait |

Pausing and resuming the queue takes Google up to about a minute.

## The budget

The budget in this project covers **Cloud Run only**, 1,000 rupees a month, with warnings at 50, 80 and 100 %. It has Google's **spend cap**, so at 100 % Cloud
Run stops **until the next month**, and the tools with it. That protects the owner's money; it also means that abuse can switch the service off.
Traffic, Neon and R2 are not covered. Decide before the launch whether the amount suits the expected number of visitors.

## Changing a secret

```bash
bash deploy.sh secret r2-secret-access-key      # asks for the value without showing it
IMAGE=$(gcloud run services describe toolnest-staging-api --region asia-southeast1 --format 'value(spec.template.spec.containers[0].image)') bash deploy.sh release
```

Services read secrets when they start, so the second command is needed. Disable the old key at its provider only after `verify`.

## Updates

Commit, push, wait for GitHub's tests, then `bash deploy.sh release` and `bash deploy.sh verify`. First staging, then production.
Once a month: new base images and packages, and the vulnerability list in `deploy/README.md`.
