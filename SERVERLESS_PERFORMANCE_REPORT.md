# Performance report

## On the real Cloud Run

Measured on 1 January 2027 on staging in Singapore (`asia-southeast1`) with Neon and the real R2, **from a home connection in India**. Made-up files, 152 jobs; all ended
as they should. Medians in ms, 4 jobs for each line. The limits for each visitor were raised for the measurement and then restored.

| Tool, file | Whole way | Upload | **Create to "completed"** | of it processing | Result to the visitor |
| --- | --- | --- | --- | --- | --- |
| Rotate, 1 MB | 3,194 | 488 | **1,512** | 764 | 576 |
| Rotate, 4 MB | 4,684 | 1,190 | **1,553** | 763 | 1,342 |
| Rotate, 9 MB | 8,453 | 2,551 | **2,327** | 798 | 2,777 |
| Rotate, 23 MB | 16,506 | 6,039 | **3,349** | 883 | 6,608 |
| Compress, 1 MB | 2,953 | 479 | **1,396** | 880 | 392 |
| Compress, 4 MB | 4,614 | 1,246 | **2,106** | 1,188 | 659 |
| Compress, 9 MB | 6,620 | 2,445 | **2,551** | 1,653 | 1,122 |
| Compress, 23 MB | 13,256 | 6,035 | **4,301** | 2,850 | 2,388 |
| Extract, 9 MB (3 jobs) | 5,379 | 2,493 | **1,716** | 743 | 594 |
| Delete, 9 MB (3 jobs) | 7,389 | 2,526 | **1,736** | 780 | 2,423 |

- Also in the whole way: the upload link (0.16 s) and creating the job (0.35 to 0.47 s). Queue: about 0.1 s. Database: 0.04 s.
- **With large files, the visitor's own connection takes most of the time.** No server can change that.
- Google's sandbox adds about 0.5 s to each job, compared with the laptop below. It is the price of the isolation.
- One upload of a tiny file took about 15 s, between two fast answers of the API. It was not seen again in the 152 jobs, and its cause is unknown.

**Several at once** (1 MB):

| At once | Jobs | Rotate: median, 95 % | Compress: median, 95 % | Jobs a minute | Failed |
| --- | --- | --- | --- | --- | --- |
| 3 | 18 | 3,382, 10,667 | 3,515, 3,859 | 40 to 49 | 0 |
| 5 | 30 | 4,818, 7,002 | 4,834, 6,242 | 53 to 55 | 0 |
| 10 | 60 | 4,177, 10,268 | 3,688, 6,146 | 99 to 128 | 0 |

**Starts.** An instance needs about 5 s (Google's median for API and worker), at worst 10.5 s. The longest wait of a job for a worker was 10.3 s. One worker kept
ready would avoid most of it, and cost about $27 a month (1 CPU and 2 GiB idle, $0.0000035 a second each), so that is the owner's decision.

**Resources** as Google reports them, 99th percentile of one-minute samples: worker 33 % of its CPU and 5 % of 2 GiB, API 28 % and 20 % of 512 MiB. Short peaks and the
memory inside a sandbox may be missing from these, so the 2 GiB stay. Billed: 262 s for 167 calls of the worker, **1.6 s each**.

**Targets:** up to 10 MB, Rotate, Extract and Delete took at most 2.3 s (target 2 s, **missed slightly at 9 MB by Rotate**); at 23 MB Rotate took 3.3 s (target 3 s, **missed slightly**).
Compress met its 5 s. More CPU would not help much: the missing time is transfer between Google and R2.

## On a laptop

Measured on 1 January 2027 on a laptop: Docker, **1 CPU for all parts together**, which is less than in the cloud, PostgreSQL 17 beside
it. Google is a stand-in. **These are not Cloud Run numbers**; they compare the two versions. Repeat with `python -m tests.bench`; see `backend/tests/serverless_stack.py`.

### Rotate PDF: both versions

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

### One improvement, for both versions

Python notices the end of a process up to 50 ms late. The worker now waits on the process itself. The processing step
fell from 246 to 219 ms on average, **11 %**. Skipping a search for plug-ins was tried too and gained nothing, so it was left out.

### Where the time goes (Rotate PDF, serverless, medians in ms)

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

### The other tools (serverless, 6 jobs each, medians in ms)

| Tool | 9 MB | 24 MB | 400 pages of text | CPU seconds, 24 MB |
| --- | --- | --- | --- | --- |
| Extract PDF Pages | 306 | 355 | 303 | 0.36 |
| Delete PDF Pages | 353 | 467 | 410 | 0.45 |
| Compress PDF | 1,016 | 2,097 | 288 | 2.12 |

### Several jobs at once (Rotate PDF, 4 MB, 5 workers, 4 CPUs shared with the tests, 40 jobs)

| At once | Median ms | 95 % | Waiting in the queue | Jobs a minute | Failed |
| --- | --- | --- | --- | --- | --- |
| 1 | 292 | 415 | 8 | 189 | 0 |
| 3 | 359 | 421 | 12 | 457 | 0 |
| 5 | 520 | 629 | 19 | 521 | 0 |
| 10 | 911 | 1,731 | 171 | 520 | 0 |

More than 5 at once wait their turn. Nothing failed.

No benchmark of the VPS version on a real server exists, so nothing here says which version is faster for visitors.
