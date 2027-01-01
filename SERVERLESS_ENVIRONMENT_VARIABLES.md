# Settings of the serverless version

Names and meanings only. No value of a secret is in this file or anywhere in Git.

## 1. For the deployment: `deploy/serverless/settings`

Git ignores this file. Copy `settings.example`, which explains each line. It holds no secrets.

| Name | Meaning |
| --- | --- |
| `PROJECT`, `REGION`, `NAME` | Google project, region, and the start of every name. Staging uses `toolnest-serverless`, `asia-southeast1`, `toolnest-staging` |
| `ENVIRONMENT` | Always `production`, which is the strictest |
| `SITE_ORIGIN` | The only website that may use the API |
| `R2_ENDPOINT_URL`, `R2_BUCKET`, `BACKUP_BUCKET` | Cloudflare R2; two different buckets |
| `BACKUP_PUBLIC_KEY`, `BACKUP_KEEP_DAYS` | Public half of the age key; 30 days |
| `API_MAX_INSTANCES`, `WORKER_MAX_INSTANCES` | The most that can run at once |
| `QUEUE_MAX_CONCURRENT`, `QUEUE_MAX_PER_SECOND` | Jobs sent to the worker at once, and started per second |
| `ALERT_EMAIL` | Where `deploy.sh alerts` sends warnings. Empty: only shown in Google's console |
| `BILLING_ACCOUNT`, `BUDGET` | Creates a budget. Empty if one exists |

## 2. Secrets: Google Secret Manager

Each is called `NAME-` and the name below. Store one with `bash deploy.sh secret NAME`.

| Secret | Read by | Becomes |
| --- | --- | --- |
| `database-url` | API, worker | `DATABASE_URL`, an account that cannot change tables |
| `database-owner-url` | migration, backup | `DATABASE_URL` or `DATABASE_OWNER_URL` |
| `health-token` | API, worker, migration | `HEALTH_TOKEN`, for the diagnostics. `setup` creates it |
| `r2-access-key-id`, `r2-secret-access-key` | API, worker, migration | `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` |
| `backup-access-key-id`, `backup-secret-access-key` | backup | A key for the backup bucket only |

## 3. What `deploy.sh release` sets on the services

| Name | Value | On |
| --- | --- | --- |
| `QUEUE_PROVIDER`, `TRANSFER_MODE`, `STORAGE_PROVIDER` | `cloud_tasks`, `presigned`, `r2` | both |
| `TASKS_QUEUE`, `WORKER_URL`, `TASKS_SERVICE_ACCOUNT`, `SCHEDULER_SERVICE_ACCOUNT` | from the settings above | both |
| `CORS_ORIGINS` | `SITE_ORIGIN` | both |
| `TRUSTED_PROXY_HOPS` | `1`: on a `run.app` address, Cloud Run adds the last address of `X-Forwarded-For` | both |
| `CLEANUP_MAX_AGE_SECONDS` | `2700`, because cleanup runs every 15 minutes | both |
| `DB_CONNECT_TIMEOUT_SECONDS` | `10`, because Neon may have to wake up | both |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | 3 and 2; worker 2 and 0 | each |
| `WORK_DIR`, `LOCAL_STORAGE_DIR` | In `/tmp`, which is memory on Cloud Run | both |
| `ISOLATION`, `WORKER_THREADS` | `cloud_run_sandbox`, `1` | worker |

Everything else keeps its default from `backend/app/core/config.py`. The ones that matter most:

| Name | Default | Meaning |
| --- | --- | --- |
| `MAX_UPLOAD_BYTES` | 25 MB | Largest file |
| `RATE_LIMIT_UPLOADS_PER_MINUTE`, `RATE_LIMIT_UPLOADS_PER_HOUR`, `UPLOAD_BYTES_PER_HOUR` | 10, 60, 300 MB | For each visitor |
| `MAX_CONCURRENT_UPLOADS_PER_VISITOR` | 3 | |
| `MAX_STORED_BYTES` | 5 GB | For all files together |
| `JOB_TIMEOUT_SECONDS`, `JOB_MAX_RETRIES`, `JOB_MEMORY_LIMIT_MB` | 60, 2, 1024 | For each job |
| `FILE_RETENTION_SECONDS`, `FILE_MAX_LIFETIME_SECONDS` | 1 hour, 2 hours | |

## 4. For building the website

Read by `npm run build` and **visible to everybody** in the result, so never put a secret here.

| Name | Meaning |
| --- | --- |
| `NEXT_PUBLIC_SITE_URL` | The website's address |
| `BACKEND_IN_PRODUCTION` | `true` puts the cloud tools into the build. Without it, the site never contacts the API |
| `NEXT_PUBLIC_API_BASE_URL` | The API's address |
| `NEXT_PUBLIC_API_TRANSFER` | `presigned` |
| `NEXT_PUBLIC_ROTATE_PDF_BACKEND_PILOT`, `..._COMPRESS_PDF_...`, `..._EXTRACT_PDF_PAGES_...`, `..._DELETE_PDF_PAGES_...` | `true` for each tool that may use the cloud |
