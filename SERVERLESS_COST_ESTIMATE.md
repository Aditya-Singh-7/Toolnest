# Cost estimate

Prices read on 1 January 2027 from the providers' pages, in US dollars without tax. **An estimate, not a bill**: nothing has run on
Cloud Run yet, so its times are assumptions, chosen high.

## Assumptions for one job

| | Value | Basis |
| --- | --- | --- |
| Result | 4 MB | assumption; compare your own files |
| Worker | 3 s with 1 CPU and 2 GiB | 0.3 s measured for a 4 MB rotation, without network, sandbox and starts |
| API | 13 requests, 1 s with 1 CPU and 0.5 GiB | counted requests, high time |
| Cloud Tasks | 3 operations | create, deliver, one retry |
| R2 | 2 writes, 4 reads | counted |

## Prices

| | Price | Free each month |
| --- | --- | --- |
| Cloud Run CPU | $0.000024 per second | 180,000 s |
| Cloud Run memory | $0.0000025 per GiB-second | 360,000 GiB-s |
| Cloud Run requests | $0.40 per million | 2 million |
| **Traffic from Google to the internet, R2 included** | **$0.12 per GiB** | 1 GiB |
| Cloud Tasks | $0.40 per million | 1 million |
| Cloud Scheduler | $0.10 per job | 3 jobs, which is what we use |
| R2 writes, reads | $4.50, $0.36 per million | 1 million, 10 million |
| R2 storage | $0.0185 per GB-month | 10 GB |
| Neon (Launch) | $0.106 per CU-hour | Free plan: 100 CU-hours |

Cloud Run and traffic are the prices Google shows first, for Iowa. I could not confirm the traffic price for Mumbai; check the
calculator for your region.

## Result

| Jobs a month | Cloud Run | Traffic | R2, Tasks | Neon | **Total** |
| --- | --- | --- | --- | --- | --- |
| 1,000 | $0 | $0.35 | $0 | $0 | **under $1** |
| 5,000 | $0 | $2.20 | $0 | $0 to $19 | **$2 to $21** |
| 10,000 | $0 | $4.60 | $0 | $7 to $19 | **$12 to $24** |
| 50,000 | $1 | $23 | $0 | $19 | **about $43** |
| 100,000 | $6 | $47 | $0 | $19 | **about $72** |

- **Traffic is the largest part**, because each result leaves Google for R2. It grows with file size: with 10 MB results, 100,000
  jobs cost about $117 in traffic alone. A VPS usually includes traffic, so above roughly 20,000 jobs a month it is probably cheaper.
- **Neon** sleeps after 5 minutes without queries. Cleanup alone wakes it for about 250 hours a month, 62 of the 100 free CU-hours.
  With visitors all day the free plan runs out, and **the database then stops until the next month**. Use Launch for the
  public site: at most 183 CU-hours for its smallest size, $19.
- One job costs about $0.0006, of which $0.0005 is traffic. Without free amounts computing is $0.0001.
- Not included: domain, image storage and secrets (probably under $1), a load balancer, a paid security review.

## The most it can cost

The instance limits cap computing: 5 workers and 3 APIs busy for a whole month would be about $580. Traffic has no cap of its own,
but 300 MB per visitor and hour, and 5 jobs at once, slow abuse down. **The budget alert only sends e-mails. It stops nothing.**
