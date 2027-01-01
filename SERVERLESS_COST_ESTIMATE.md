# Cost estimate

Prices read on 1 January 2027, in US dollars without tax; Cloud Run's from Google's price list for **Singapore**. Times were measured on staging. Still
**an estimate, not a bill**: Google's first bill for this project has not been seen.

## One job

| | Measured | Used below |
| --- | --- | --- |
| Worker, 1 CPU and 2 GiB | 1.6 s billed | 2.5 s |
| API, 1 CPU and 0.5 GiB | 176 s billed for 2,654 requests, about 1 s for a job | 1 s |
| Result | – | 4 MB, an assumption |
| Cloud Tasks; R2 writes, reads | 1 or 2; 2, 4 | 3; 2, 4 |

## Prices

| | Price | Free each month |
| --- | --- | --- |
| Cloud Run CPU | $0.0000336 per second | together worth about $5.20: 180,000 s and 360,000 GiB-s at Iowa's lower prices |
| Cloud Run memory | $0.0000035 per GiB-second | |
| Cloud Run requests | $0.40 per million | 2 million |
| **Traffic from Google to the internet, R2 included** | **$0.12 per GiB** within Asia | 1 GiB |
| Cloud Tasks | $0.40 per million | 1 million |
| Cloud Scheduler | $0.10 per job | 3 jobs, which is what we use |
| Uptime check, every 5 minutes from 3 places | $0.30 per 1,000 | 1 million; we use 26,000 |
| Alerts | free until at least September 2027, then about $0.70 a month | |
| Secrets | $0.06 per version | 6; we use 7 |
| R2 writes, reads | $4.50, $0.36 per million | 1 million, 10 million |
| R2 storage | $0.0185 per GB-month | 10 GB |
| Neon (Launch) | $0.106 per CU-hour | Free plan: 100 CU-hours |

## Result

| Jobs a month | Cloud Run | Traffic | Neon | **Expected** | Lowest: 2 MB results, Neon free | Higher: 10 MB results, 6 s each |
| --- | --- | --- | --- | --- | --- | --- |
| 1,000 | $0 | $0.35 | $0 | **under $1** | $0.20 | $1 |
| 5,000 | $0 | $2.20 | $0 to $19 | **$2 to $21** | $1 | $25 |
| 10,000 | $0 | $4.60 | $7 to $19 | **$12 to $24** | $2 | $31 |
| 50,000 | $2 | $23 | $19 | **about $44** | $12, but Neon will need its paid plan | $88 |
| 100,000 | $9 | $47 | $19 | **about $75** | $26, as above | $163 |

- **Traffic is the largest part**, because each result leaves Google for R2. It grows with file size: with 10 MB results, 100,000
  jobs cost about $117 in traffic alone. A VPS usually includes traffic, so above roughly 20,000 jobs a month it is probably cheaper.
- **Neon** sleeps after 5 minutes without queries. Cleanup alone wakes it for about 250 hours a month, 62 of the 100 free CU-hours.
  With visitors all day the free plan runs out, and **the database then stops until the next month**. Use Launch for the
  public site: at most 183 CU-hours for its smallest size, $19.
- One job costs about $0.0005 in traffic and $0.0001 in computing, before free amounts.
- Not included: domain, image storage and secrets (probably under $1), a load balancer, a paid security review.

## The most it can cost

The budget of 1,000 rupees (about $11) a month is for Cloud Run and **has Google's spend cap**: at 100 % Cloud Run stops until the next month. By the table that is enough
for about 100,000 jobs. Without the cap, staging's limits (5 workers, 2 APIs) would allow about $710 a month. The cap acts on Cloud Run only. Google may act with some delay, so a little
more can be charged. Traffic leaves from Cloud Run, but whether it counts towards the cap was not tested.

## What exists on staging

Everything is in `toolnest-serverless`, `asia-southeast1`. No virtual machine, no database and no load balancer at Google.

| | |
| --- | --- |
| Cloud Run services | `toolnest-staging-api` (0 to 2 instances), `toolnest-staging-worker` (0 to 5, private) |
| Cloud Run jobs | `-migrate`, `-backup-create`, `-backup-check` |
| Cloud Tasks, Scheduler | queue `-jobs`; `-cleanup`, `-backup-create`, `-backup-check` |
| Secret Manager | 7 secrets |
| Artifact Registry, Cloud Storage | images, the newest 10 kept; Cloud Build's own bucket with the uploaded source |
| Accounts | 6, one for each part |
| Monitoring | 1 uptime check, 2 alerts |
| Neon | database `toolnest_staging` with 2 accounts of its own, in the existing project |
| Cloudflare | buckets `toolnest-private` and `toolnestbackup`; Pages project `toolnest-staging`, **empty** |
