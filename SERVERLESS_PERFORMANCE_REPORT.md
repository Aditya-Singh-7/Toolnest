# Performance report

Measured on 1 January 2027 on a laptop: Docker, **1 CPU for all parts together**, which is less than in the cloud, PostgreSQL 17 beside
it. Google is a stand-in. **These are not Cloud Run numbers.** Starts, the sandbox, and Google's queue are missing here
and will make the real service slower. Repeat with `python -m tests.bench`; see `backend/tests/serverless_stack.py`.

## Rotate PDF: both versions

Whole way from upload to downloaded result, 20 jobs each, all completed. No real network: the VPS version keeps its files on
disk, the serverless version in a stand-in for R2. Milliseconds.

| File | VPS median | VPS 95 % | Serverless median | Serverless 95 % | After the change below, median | 95 % |
| --- | --- | --- | --- | --- | --- | --- |
| 1 MB | 335 | 399 | 325 | 364 | **301** | 379 |
| 4 MB | 353 | 415 | 349 | 411 | **291** | 358 |
| 9 MB | 437 | 538 | 418 | 458 | **361** | 396 |
| 24 MB | 572 | 695 | 445 | 528 | **434** | 514 |
| 400 pages of text | 382 | 446 | 345 | 422 | **341** | 376 |

The large file gains because it no longer passes through the API. Small differences are within the spread of such measurements.

## One improvement, for both versions

Python notices the end of a process up to 50 ms late. The worker now waits on the process itself. The processing step
fell from 246 to 219 ms on average, **11 %**. Skipping a search for plug-ins was tried too and gained nothing, so it was left out.

## Where the time goes (Rotate PDF, serverless, medians in ms)

| Step | 4 MB, no network | 4 MB, **real R2** from a home connection |
| --- | --- | --- |
| Upload link | 15 | 16 |
| Browser to R2 | 3 | 1,199 |
| Create the job | 18 | 169 |
| Queue | 8 | 16 |
| R2 to worker | 4 | 1,225 |
| Processing | 206 | 213 |
| Worker to R2 | 16 | 2,340 |
| Database | 4 | 4 |
| Result to browser | 10 | 1,357 |
| **Whole way** | **291** | **6,763** |

With real files, **transfers take 90 % of the time**. In the cloud the worker's two will be much shorter; the visitor's own connection will not.

## The other tools (serverless, 6 jobs each, medians in ms)

| Tool | 9 MB | 24 MB | 400 pages of text | CPU seconds, 24 MB |
| --- | --- | --- | --- | --- |
| Extract PDF Pages | 306 | 355 | 303 | 0.36 |
| Delete PDF Pages | 353 | 467 | 410 | 0.45 |
| Compress PDF | 1,016 | 2,097 | 288 | 2.12 |

## Several jobs at once (Rotate PDF, 4 MB, 5 workers, 4 CPUs shared with the tests, 40 jobs)

| At once | Median ms | 95 % | Waiting in the queue | Jobs a minute | Failed |
| --- | --- | --- | --- | --- | --- |
| 1 | 292 | 415 | 8 | 189 | 0 |
| 3 | 359 | 421 | 12 | 457 | 0 |
| 5 | 520 | 629 | 19 | 521 | 0 |
| 10 | 911 | 1,731 | 171 | 520 | 0 |

More than 5 at once wait their turn. Nothing failed.

## Memory

All parts together peaked at 788 MiB, with Compress PDF and files up to 24 MB. A tool may use 1 GiB and files in `/tmp` count too, so
the worker starts with 2 GiB. Lower it only after measuring on Cloud Run.

## Targets to check on staging (proposed, not measured)

From "Create the job" to "completed", without the visitor's transfers: Rotate, Extract and Delete within 2 s up to 10 MB and 3 s up
to 25 MB; Compress within 5 s. After a pause add up to 10 s for a start. If starts are the problem, **one worker kept
ready would help, but costs money every hour**, so that is a decision for the owner.

## Not measured

Cold starts, Cloud Tasks' own delay, the sandbox's overhead, Neon waking up, CPU and cost on Cloud Run. No benchmark of the VPS version
on a real server exists either.
