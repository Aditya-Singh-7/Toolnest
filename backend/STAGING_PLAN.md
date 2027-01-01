# ToolNest private staging environment

**Status on 2027-01-01:** step 1 in section 7 is done: the Docker files are written, and all their tests passed in [GitHub Actions](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/53028504188) at `6d58a43`. The same setup also passed on a laptop with a real R2 bucket. The server and everything after it still wait for approval; [STAGING_SETUP.md](../deploy/STAGING_SETUP.md) has every command for them.
Nothing has been bought, set up or deployed.

**Goal:** run the backend on one private server, reachable only by you, to test it under real conditions. The public site, `main` and the pilot's default stay unchanged.

```text
Your address only -> Caddy (443) --+-> website: plain files
                                   +-> API ---> PostgreSQL, Redis   (internal network, no ports)
                                   worker, cleanup ---^
                                   API, worker, cleanup ---> Cloudflare R2 (private bucket)
```

## 1. Server and monthly cost
- **Server:** Hostinger KVM 2 with Ubuntu 24.04: 2 processor cores, 8 GB memory, 100 GB disk. Our services are capped at 5.75 GB, with [three jobs at once](../deploy/README.md#worker-size). KVM 1 (4 GB, 1 core) would allow only one.
- **Price:** about $9 a month on a 24-month term, so roughly $215 up front, then about $15 a month ([1](https://host-compass.com/en/blog/hostinger-vps-pricing), [2](https://vpsgrade.com/hostinger-kvm-vps-prices-renewal/)). These are review sites; check Hostinger's checkout for tax and the price of a shorter term.
- **R2:** expected $0. The [free allowance](https://developers.cloudflare.com/r2/pricing/) is 10 GB, 1 million writes and 10 million reads a month, and our storage cap is 5 GiB. Extra storage is $0.015 per GB.
- **Optional:** Hostinger daily backups, [about $6 a month](https://www.hostinger.com/support/1665153-how-to-activate-daily-backups/). Not needed for staging.
- **Expected total:** about $9 a month at first and $15 after renewal, before tax, plus a domain if you don't have one.

## 2. Docker
- One Compose file with six services: Caddy (HTTPS), API, worker, cleanup, PostgreSQL 17 and Redis 7. A one-off migration step runs before each update.
- The files are in [../deploy/](../deploy/README.md). Caddy also serves the website, as plain files that stay outside Docker.
- The API, worker and cleanup share one image. They run without root, with a read-only system, no extra privileges, and memory, CPU and process limits. This replaces the example systemd services.
- Docker's [default security profile](https://github.com/moby/profiles/blob/main/seccomp/default.json) lists the Linux calls our PDF isolation needs. The escape tests must still pass inside the container, or we stop.
  The profile is never loosened. If Docker itself stops an attempt, that is reported separately from the application's isolation.
- Passwords and keys are mounted files, so `docker inspect` does not show them. Whoever administers Docker can still read them.

## 3. PostgreSQL and Redis
- Both sit on an internal network with no public ports, and have long random passwords kept only on the server.
- PostgreSQL: 1 GB memory limit, and separate accounts for migrations and for the app, which can't change tables.
- Redis: 256 MB container limit, saved to disk, and set to refuse new data rather than drop queued jobs.

## 4. HTTPS and access
- Caddy gets and renews free certificates for a subdomain such as `staging-api.<your domain>`, and refuses every address except yours. Ports 80 and 443 stay open for certificate renewal.
- Only Caddy publishes ports, because [Docker's published ports bypass the server's own firewall](https://docs.docker.com/engine/network/packet-filtering-firewalls/). Hostinger's firewall is the second layer. SSH accepts keys only.
- The API will trust the visitor address only from Caddy. A test must show that two visitors get separate rate limits.
- The pilot accepts only a local API address, so we test it through an SSH tunnel, with no change to its safety locks. Production mode refuses `http://localhost` pages, so that one test briefly uses test mode.

## 5. Cloudflare R2
- Start with local storage. Once that is stable, switch to a private bucket with a key limited to it, and a rule that deletes objects after 1 day.
- Test upload, download, deletion, expiry, a wrong key and an R2 outage. All of this has passed on a laptop with the same containers, but not on a server.

## 6. Backup, monitoring and cleanup
- **Backup:** an encrypted database copy each night in a separate private bucket, kept for 8 days, with one practice restore. User PDFs are deliberately not backed up.
- **Monitoring:** every 5 minutes the server checks the containers, database, Redis, storage and its use, cleanup, queue, failed jobs, disk and backups, then signals a free outside service, which emails you if the signal stops.
- **Cleanup:** runs every minute as now. Logs are size-limited, and system security updates are automatic.

## 7. Order of work
1. Write the Docker files, scripts and guide on `backend-phase-2`, and test the whole setup in GitHub Actions. This costs nothing and needs no server.
2. **Your approval:** you buy the server and create the subdomain. I never need your payment details or passwords in chat.
3. Set up the server, deploy with local storage, and run the full workflow, crash, restore and load tests.
4. **Your approval:** create the R2 buckets, then repeat the tests with R2.
5. Report the results. Staging passes if every test succeeds, one restore works, and it runs for 7 days without an unexplained alert.

## 8. Still needed before public deployment
See the list in [DEPLOYMENT_READINESS.md](DEPLOYMENT_READINESS.md#before-public-use), plus a separate production server.

## 9. Main risks
- **Privacy:** Hostinger's weekly server backups could keep uploaded PDFs beyond our 2-hour limit. Use only sample files until R2 is on, and turn those backups off if possible.
- **Single server:** if it fails, everything stops, and up to a day of database records is lost. That's acceptable for staging.
- **Isolation:** containers share the server's Linux kernel, so late security updates weaken it.
- **Changing home address:** if your internet address changes, Caddy will refuse you until it is updated. SSH still works.

## Your decisions
- Which domain should the staging subdomain use, and is its DNS already on Cloudflare?
- Is a 24-month term acceptable? I suggest the shortest term until staging passes, even if it costs more per month.
- Which server location? I suggest the one closest to your expected users.
