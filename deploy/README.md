# Running ToolNest with Docker

**Status on 2027-01-01:** not deployed. All container tests passed in [GitHub Actions](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/53028504188) at `6d58a43`, and all four
images were scanned for vulnerabilities. Both run again after every push (`docker-tests.yml`); check the latest run. The worker size, the storage limits, the rebuilt Caddy and the encrypted backups are newer than that run
and were tested on a laptop. For a new server, follow [STAGING_SETUP.md](STAGING_SETUP.md).

## What runs

| Service | Task | Networks | Memory |
| --- | --- | --- | --- |
| `caddy` | HTTPS, the website's files, passing requests to the API | `public`, `proxy` | 256 MB |
| `api` | Uploads, jobs, downloads. One process | `proxy`, `data` | 512 MB |
| `worker` | PDF jobs, three at once | `data` | 3584 MB, 1.5 processors |
| `cleanup` | Deletes expired files, recovers jobs | `data` | 256 MB |
| `migrate` | Updates the database tables, then ends | `data` | 256 MB |
| `postgres`, `redis` | Database and queue | `data` | 1 GB, 256 MB |

- **Website:** plain files on the server that Caddy reads. It needs no Node.js, no container of its own and no paid host.
- **Networks:** only Caddy publishes ports (80 and 443). `proxy` and `data` have no way to the internet. `compose.r2.yml` adds `egress`, which
  lets the API, worker and cleanup call out to R2 and publishes nothing.
- **Files:** `compose.yml` is the setup, `compose.r2.yml` adds R2, and `compose.ci.yml` is for automated tests only.

## Worker size

`WORKER_THREADS` is the number of PDF jobs at once. It is set in `compose.yml`, next to the memory limit it belongs to:
**memory limit = threads x 1024 MB (`JOB_MEMORY_LIMIT_MB`) + 512 MB**. `smoke_test.py containers` fails if they do not match.

Measured on 2027-01-01 on a laptop with 4 processors, real R2 and the worker limited to 1.5 processors as here:

| Threads | Worker limit | 60 small jobs, 10 visitors | Median wait | The largest photos (48 megapixels), all threads at once | All services |
| --- | --- | --- | --- | --- | --- |
| 2 | 2560 MB | 2.27 jobs a second | 3.5 s | 2.5 s, 1256 MB | 4.75 GB |
| **3** | **3584 MB** | **2.97 jobs a second** | **2.3 s** | **5.1 s, 1792 MB** | **5.75 GB** |
| 4 | 4608 MB | 3.41 jobs a second | 1.7 s | 6.1 s, 2278 MB | 6.75 GB |

- **Why 3:** jobs mostly wait for R2, so a third thread gives 30% more. It leaves about 2 GB of an 8 GB server for the system and Docker. The fourth adds 15% and leaves only about 1 GB.
- **Worst case:** three processes that each filled 1000 MB, next to the running worker, used 3106 MB, and none was stopped.
- **Large photos** are limited by the processor, not by threads: more at once only makes each one slower.
- **4 GB server:** `WORKER_THREADS: "1"` with 1536 MB.
- **Not measured:** a real server with 2 processors. Repeat the comparison there before changing the value.

## Security

There are two separate layers, tested separately:

| Layer | What it does | Test |
| --- | --- | --- |
| The application, around each PDF job | Landlock, seccomp, limits on memory, time and output ([details](../backend/README.md#worker-isolation)) | `test_isolation.py`, `test_limits.py` |
| Docker, around each service | Read-only system, no capabilities, no new privileges, Docker's default seccomp and AppArmor profiles, limits, separate networks | `smoke_test.py containers network` |

- **Never** use `privileged: true`, `seccomp=unconfined`, extra capabilities or the Docker socket, not even to make a test pass.
- The 24 escape attempts run inside the container with the application's isolation, and every one must be blocked.
- The same attempts **without** that isolation are expected to succeed only outside Docker (`backend-tests.yml`). In the container Docker may stop
  some by itself. `smoke_test.py escapes` reports which; for those, the container run says nothing about the application's own isolation.
  At `1574db5` Docker stopped none of them, so all 24 results count.
- Caddy runs as root inside its container, because its certificate volume belongs to root, but with a single capability: opening ports 80
  and 443. All other services run as ordinary users.

## Secrets

Secrets are files on the server, mounted read-only into the services that need them. The application reads its file as `backend/.env`, which it
always could, so no code was changed.

| File | Used by | Owner |
| --- | --- | --- |
| `app.env` | API, worker, cleanup | 10001 |
| `app-r2.env` | the same, instead of `app.env`, with R2 | 10001 |
| `migrate.env` | `migrate` only | 10001 |
| `postgres_admin_password`, `postgres_owner_password`, `postgres_app_password` | `postgres` | 70 |
| `redis.conf` | `redis` | 999 |

`docker inspect`, `docker compose config` and the environment of the processes show no secret, only the files' locations.

**What this does not prevent:**

- **Docker administrators can read every secret.** Whoever may use Docker, including every member of the `docker` group, can open the files inside a
  container or become root on the server. Give that access only to people who may know the secrets.
- The files are not encrypted on the server's disk, and are part of any copy of the whole server. File secrets in Compose are ordinary read-only mounts,
  not the encrypted store of Docker Swarm.
- An attacker who takes over the API, worker or cleanup itself can read `app.env`, because that service needs it. A PDF job cannot: its isolation
  refuses the file.
- The three services share one file, so each knows the same database, Redis, health and R2 values.
- Values in `deploy/.env` and under `environment:` **are** visible in `docker inspect`. Never put a secret there.

## First setup on a server

Needs x86-64, Linux 6.2 or newer with Landlock (Ubuntu 24.04 fits), 8 GB of memory, and Docker Engine with the Compose plugin. All of it is free
software. Run the commands as root, from `deploy/` in a copy of this repository.

1. **Settings:** `cp .env.example .env` and edit it. No secrets in there.
2. **Secrets:** save this as a script outside the repository, run it with `bash`, and delete it. It creates random values, prints none of them, and refuses to
   replace existing ones.

```bash
# create-secrets
set -eu
umask 077
dir=${SECRETS_DIR:-/etc/toolnest/secrets}
if [ -e "$dir/app.env" ]; then echo "$dir already has secrets"; exit 1; fi
# Others may look up a file they know, which Compose needs, but not list or read any.
(umask 022 && mkdir -p "$dir")
chmod 0711 "$dir"
cd "$dir"
new() { openssl rand -hex 32; }
admin=$(new); owner=$(new); app=$(new); redis=$(new); health=$(new)
printf '%s\n' "$admin" > postgres_admin_password
printf '%s\n' "$owner" > postgres_owner_password
printf '%s\n' "$app" > postgres_app_password
printf 'requirepass %s\n' "$redis" > redis.conf
printf 'DATABASE_URL=postgresql+psycopg://toolnest_owner:%s@postgres:5432/toolnest\n' "$owner" > migrate.env
{
  printf 'DATABASE_URL=postgresql+psycopg://toolnest_app:%s@postgres:5432/toolnest\n' "$app"
  printf 'REDIS_URL=redis://:%s@redis:6379/0\n' "$redis"
  printf 'HEALTH_TOKEN=%s\n' "$health"
} > app.env
chown 10001:10001 app.env migrate.env
chown 70:70 postgres_admin_password postgres_owner_password postgres_app_password
chown 999:1000 redis.conf
chmod 0400 app.env migrate.env postgres_*_password redis.conf
```

3. **Website:** see below. Caddy does not start before `SITE_DIR` exists.
4. **Start:**

   ```bash
   docker compose build
   docker compose up -d
   python3 smoke_test.py --site-domain staging.example.com --api-domain staging-api.example.com ready site pipeline containers network database
   ```

   The address the test comes from must be in `ALLOWED_ADDRESSES`. On the server itself that is the address Docker gives it; from another computer, only
   `site` works, with `--address` set to the server.

**Firewall:** Docker's published ports bypass `ufw`. Allow only 22, 80 and 443 in the hosting company's firewall as well. Containers on `egress` can also try to
reach the server itself, so nothing else there should listen on all addresses.

## Website

Build it on your computer. The domain becomes part of the pages, so set it first:

```bash
NEXT_PUBLIC_SITE_URL=https://staging.example.com npm run build
NEXT_PUBLIC_SITE_URL=https://staging.example.com npm run verify:seo
```

Copy `out/` to the server as `/srv/toolnest/site/releases/<commit>/`, then switch to it. The link must be relative, because Caddy sees the folder under
another path:

```bash
cd /srv/toolnest/site
chmod -R a+rX releases
ln -sfn releases/<commit> current
```

To go back, point `current` to the earlier release. Caddy needs no restart.

## Cloudflare R2

1. Set up the bucket as [PDF_PLATFORM.md](../backend/PDF_PLATFORM.md#setting-it-up) describes.
2. Copy `app.env` to `app-r2.env` in the secrets folder and add the four `R2_` values. Owner 10001, mode 0400. Leave `app.env` without them: the application refuses to
   start with R2 values while it stores files locally.
3. Set `COMPOSE_FILE=compose.yml:compose.r2.yml` in `deploy/.env` and run `docker compose up -d`.
4. Check it from all three services: `docker compose exec api python -m app.storage`, then the same with `worker` and `cleanup`.

Tested on 2027-01-01 with a real private bucket and all services in containers: `smoke_test.py`, 414 jobs under load, and a 32-second loss of the connection to R2, after which every job finished.

Wait until all local files have expired before switching: cleanup cannot delete files in storage that is no longer configured. Docker cannot limit `egress` to
Cloudflare's addresses.

## Updates

- **Our code:** set `IMAGE_TAG` in `.env` to the new commit, then `docker compose build` and `docker compose up -d`. Migrations run first; if they fail,
  the new version does not start.
- **Going back:** set `IMAGE_TAG` to the earlier commit and run `docker compose up -d`. If the newer version changed the tables, undo that first, while
  `IMAGE_TAG` still names the newer version. Nothing may use the tables meanwhile, because the newer code does not work with the older ones:

  ```bash
  docker compose stop api worker cleanup          # the worker finishes its current jobs first
  bash backup.sh create /var/backups/toolnest
  docker compose run --rm migrate python -m alembic downgrade -1
  # now set IMAGE_TAG to the earlier commit
  docker compose up -d
  ```

  `downgrade -1` undoes one migration. If the newer version brought several, repeat it for each.
- **Base images** are pinned by version and digest in `backend/Dockerfile` and the Compose files, so they change only by an edit. Check monthly.
- **Changing a password:** PostgreSQL reads its password files only when it is first set up. Change the account with `ALTER ROLE`, then the files, then restart the services.

## Monitoring

`monitor.py` checks once that all containers run, that 15% of the disk is free, that recent backups exist here and, with `--off-site`, elsewhere, and that the seven diagnostics are fine:

| Diagnostic | Problem when |
| --- | --- |
| `database`, `redis`, `storage` | It cannot be reached |
| `cleanup` | No run succeeded for 10 minutes |
| `queue` | A job has waited 3 minutes for a worker |
| `usage` | Stored files take 70% of the limit |
| `failures` | 10 jobs failed within an hour because of the service, not their files |

 It prints each problem and then exits with 1. It opens no port, and the health token stays in the API's container.

```ini
# /etc/systemd/system/toolnest-monitor.service
[Service]
Type=oneshot
WorkingDirectory=/srv/toolnest/app/deploy
ExecStart=/usr/bin/python3 monitor.py --backups /var/backups/toolnest --off-site --signal-file /etc/toolnest/monitor-url

# /etc/systemd/system/toolnest-monitor.timer
[Timer]
OnBootSec=5min
OnUnitActiveSec=5min
[Install]
WantedBy=timers.target
```

Change the path to where the repository is, then run `systemctl enable --now toolnest-monitor.timer`. Results: `journalctl -u toolnest-monitor`.

**Nobody is told of a problem without an outside service.** Choose one that sends an email when an expected signal stops, and put its https address into
`/etc/toolnest/monitor-url`, mode 0400. The address is opened only if everything is fine, so a server that is down is noticed too. Without such a service, leave out
`--signal-file`.

## Backups

```bash
bash backup.sh create /var/backups/toolnest        # every night, by a timer like the one above
bash backup.sh send /var/backups/toolnest backup:toolnest-backups   # right after it: encrypts the newest and sends it away
bash backup.sh check /var/backups/toolnest/<file>  # restores it into a throwaway database, about 5 seconds
```

- **Contents:** the database only. User files are deliberately left out. Copies are readable by root only and deleted after 7 days (`KEEP_DAYS`).
- **Personal data:** a copy contains the names of files that were stored at that moment, and keeps them until it is deleted.
- **On the server they are not encrypted,** and they do not help if the server is lost. That is what `send` is for.
- The secrets in `SECRETS_DIR` are not part of a copy either.

### A copy in another place

`send` encrypts the newest copy with [age](https://github.com/FiloSottile/age) for a **public** key, uploads it with [rclone](https://rclone.org), reads it back and compares it. Only then does the monitor
count it as sent. The private key is never on the server, so whoever takes over the server cannot read the copies already sent.

1. **On your own computer:** `age-keygen -o toolnest-backup-key`. Keep that file in a password manager and in one more place. **Without it no copy can ever be opened.**
2. **On the server:** `apt install age rclone`, and put only the line starting with `age1` into `/etc/toolnest/backup-public-key`.
3. **In Cloudflare:** a private bucket used for nothing else, with a key of its own limited to it (Object Read & Write; R2 has no write-only keys). Add a **bucket lock** of 7 days, so that a stolen key cannot delete or replace
   copies, and a lifecycle rule that deletes them after 8 days.
4. **On the server,** as root, in `/root/.config/rclone/rclone.conf` with mode 0600:

   ```ini
   [backup]
   type = s3
   provider = Cloudflare
   access_key_id = ...
   secret_access_key = ...
   endpoint = https://ACCOUNT_ID.r2.cloudflarestorage.com
   no_check_bucket = true
   ```

To open one, download it to a computer that has the private key and Docker, and run there in `deploy/`:

```bash
bash backup.sh open toolnest-<time>.dump.age toolnest-backup-key restored
bash backup.sh check restored/toolnest-<time>.dump
```

Do this once before the start and then every month.

**Restoring** replaces the whole database. Try the copy with `check` first. The old database stays in its volume under the old project name until you remove it:

1. `docker compose down`. **Never add `-v`**, which would delete the data.
2. Set `COMPOSE_PROJECT_NAME=toolnest-restored` in `deploy/.env`, so that all volumes are new and empty, then:

   ```bash
   docker compose up -d --wait postgres
   docker compose exec -T postgres pg_restore -U postgres -d toolnest --exit-on-error --single-transaction < /var/backups/toolnest/<file>
   docker compose up -d
   python3 monitor.py
   ```

Files uploaded after the copy was made are unknown to the restored database. With local storage they stay in the old volume; in R2 the lifecycle rule deletes them after a day.
Files that the copy still lists have expired by then, and cleanup finishes with them by itself. Caddy fetches new certificates, because its volume is new too.

## Python packages

`backend/requirements.txt` and `requirements-dev.txt` are edited by hand. The lock files are generated from them: every package, exact versions, hashes. The image
installs only what they list, and then removes pip, which nothing needs at run time. After changing a requirements file, run in `backend/` with `uv` 0.14.0 (`pip install uv==0.14.0`):

```bash
uv pip compile requirements.txt --python-version 3.12 --python-platform x86_64-manylinux_2_28 --generate-hashes --only-binary :all: -q -o requirements.lock
uv pip compile requirements-dev.txt -c requirements.lock --python-version 3.12 --python-platform x86_64-manylinux_2_28 --generate-hashes --only-binary :all: -q -o requirements-dev.lock
```

- Versions already locked stay. To update an indirect package, add `--upgrade-package <name>` to both commands, then run them once more without it.
- Update one package at a time, read the difference, and run all tests. Review monthly and after security notices.
- `docker-tests.yml` generates the files again and fails if they differ.
- Hashes show that a package has not changed since it was locked, not that it is safe.

## Vulnerability scans

`docker-tests.yml` scans all four images with Grype 0.124.0 on every push to `backend-phase-2` and on pull requests: our own image as just
built, Caddy too, and PostgreSQL and Redis by the digests in `compose.yml`.

- **Report:** the summary of the run has the number of findings per severity, the new ones, and the full report of each image.
- **New findings** are those not in `known-vulnerabilities.txt`. They cause a warning at every run, not a failure, until someone reviews them and
  adds the line that the report shows. A line in that file hides nothing and does not mean that an issue is fixed or harmless.
- **Failures:** the workflow fails if a report is missing, incomplete, about another image or made with an invalid database, or if an image with known
  findings suddenly has none. `scan_report.py` checks this.
- **Time:** the step took 97 seconds at `1574db5`, against 59 seconds for our own image alone at `02d5de4`. One run each, so expect variation.
- **Not covered:** nothing scans between pushes. A weekly scan would need the workflow on `main`. The scanner also does not see libraries inside
  Python packages, such as OpenSSL 3.5.10 in `psycopg-binary` and libjpeg-turbo 1.5.3 in `pikepdf`.

### Known vulnerabilities

Entries in the [scan of `6d58a43`](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/53028504188). One issue can have several entries. 18 were [new](#review-of-2027-01-01).

| Image | Critical | High | Medium | Low | Negligible | Unknown | Total | Different issues |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Our own | 2 | 68 | 116 | 13 | 55 | 2 | 256 | 148 |
| `caddy:2.11.9-alpine`, before our own build | 1 | 61 | 47 | 1 | 0 | 1 | 111 | 61 |
| `postgres:17.12-alpine` | 1 | 14 | 6 | 0 | 0 | 0 | 21 | 8 |
| `redis:7.4.12-alpine` | 1 | 38 | 16 | 2 | 0 | 0 | 57 | 26 |

A review on 2026-12-30 found none that a visitor can exploit in this setup. It was based on our configuration, source code, advisories and one local
test, not on attack attempts.

**Our own image**

- **Critical:** `CVE-2026-151128` and `CVE-2026-151129` in Debian's `perl-base`. The affected Perl module is not in the image.
- **High:** 22 different issues, all in Debian's packages, without a fix in Debian 13. Two need watching most:
  - `CVE-2026-95619` in `libstdc++6`. `pikepdf` uses the affected function. No way for a PDF to trigger it was found, but it is **not ruled out**. It
    would run only in the isolated PDF process.
  - `CVE-2026-120664` in OpenSSL. It needs an application that accepts certificate errors, which ours does not.
- **Python 3.12.16:** 15 issues, 11 of them medium, without a fix for 3.12.
- **Pillow 13.0.0:** `GHSA-rr9w-vmjp-9cg9`, medium. The fix is planned for 13.1.0. It concerns `ImageMath`, which the application does not use.
- **Not public then:** `CVE-2026-147836` and `CVE-2026-147837` in Perl. See [below](#two-perl-entries-that-were-not-public).

**Caddy, PostgreSQL and Redis**

- **Critical:** `CVE-2026-4738` in `zlib` (Caddy and Redis) names a copy inside another program. `CVE-2026-155441` in `krb5-libs` (PostgreSQL) concerns a
  Kerberos server that we do not run.
- **Caddy** faces the internet. The official image was built with Go 1.27.3, which has 7 known issues, so [we build it with Go 1.27.5](#caddy-with-the-fixed-go).
- **PostgreSQL and Redis** are reachable only from the internal network. Newer packages fix some findings, but no rebuilt image exists yet.
- **Redis 8** got security fixes on 2026-12-08 without a matching 7.4 release. Whether 7.4 is affected is not stated.

### Review of 2027-01-01

18 new entries, which are 10 issues in 2 of Debian's packages in our own image. **Debian has no fix for any of them**, so there was nothing to update.

| Package | Issue | Severity | Needs | Used by ToolNest? |
| --- | --- | --- | --- | --- |
| OpenSSL 3.5.10 (3 entries each) | `CVE-2026-72896` | High | A program that uses CCM encryption itself and sets its values in an unusual order | No path found |
| | `CVE-2026-107495` | Medium | A program that passes extra CCM data in several parts | No path found |
| | `CVE-2026-133887` | Medium | Checking RSA signatures in the old X9.31 format | No path found |
| | `CVE-2026-136763` | Medium | A TLS **server** with GOST encryption that asks for client certificates | No: we are only a client; Caddy is the server and does not use OpenSSL for it |
| SQLite 3.46.1 (1 entry each) | `CVE-2026-162305`, `-162306`, `-162307`, `-162312`, `-162442`, `-162672` | Medium | Running an attacker's SQL or opening a prepared database file | No: production uses PostgreSQL, and nothing opens SQLite files |

- **Basis:** advisories, our source code and configuration. The API, worker and cleanup use this OpenSSL only for the connection to R2, through Python's `ssl`, with certificates checked.
  No attack was attempted, so this means "no path found", not "harmless".
- **Exposure:** none of these packages faces the internet directly. PDF jobs run isolated, without network access.
- **Public launch:** none of the 10 blocks it by this evidence. The Go issues in Caddy did and are fixed by our own build. `CVE-2026-95619` still has to be looked at in the security review.

### Perl entries of 2027-01-01

The [scan of `55f3efa`](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/53111865602) marked 14 more entries as new, all with severity "unknown". They are 14 issues in Debian's `perl-base` 5.40.1-6+deb13u1, published on
2026-12-31. **Status: not applicable**, because the affected Perl modules are not in the image.

| Perl module | Issues | Concerns | Fixed in the module's version |
| --- | --- | --- | --- |
| JSON::PP | `CVE-2026-118860`, `-118861`, `-118862`, `-118863`, `-118864`, `-160812`, `-160813` | Reading and writing JSON | 4.19 |
| libnet (`Net::*`) | `CVE-2026-93469` | Replies of mail, FTP and news servers | 3.16 |
| | `CVE-2026-140091` | FTP in active mode | 3.18 |
| | `CVE-2026-160808`, `-160809`, `-160810`, `-161207` | FTP, news and mail connections, and a user's settings file | 3.19 |
| Time::Local | `CVE-2026-162488` | Converting dates | 1.37 |

- **Why they are reported:** Debian tracks Perl as one source package, so the scanner reports every Perl issue for `perl-base`, also for modules that `perl-base` leaves out. It comes with the Python image; Debian's own tools need it.
- **Evidence:** the file list of the pinned Python image (5,574 files) and that of `perl-base` contain none of these modules. Our `Dockerfile` adds only Python packages and our own code. The application never starts Perl.
- **Limits:** the base image was examined, not the finished one. The 14 were found by repeating the scan with the same scanner and pinned images; their number and severity match the warning of the run.
- **No update:** Debian has no fixed `perl-base`, not even in unstable. Adding the modules would only add unused code, and removing `perl-base` could break Debian's tools. Update the Python image when one with the fixes exists.
- **Still reported:** the 14 remain in every full report. Only the mark "new" goes. Review them again if an image ever contains one of these modules.
- **Still unresolved:** `CVE-2026-95619` needs the security review. `CVE-2026-147836` and `CVE-2026-147837`, also in Perl, are not part of this assessment: see the next section.

### Two Perl entries that were not public

Debian has since published what [`CVE-2026-147836`](https://security-tracker.debian.org/tracker/CVE-2026-147836) and [`CVE-2026-147837`](https://security-tracker.debian.org/tracker/CVE-2026-147837) are: a crafted YAML text keeps Perl's module YAML::Tiny,
or its copy CPAN::Meta::YAML, busy for a very long time. **Evidence says not applicable; they stay listed as open until the owner has confirmed that.**

- **Evidence:** in our finished image, `perl` cannot load CPAN::Meta::YAML, YAML::Tiny or CPAN::Meta, and no Perl file with YAML in its name was found. The application never starts Perl.
- **Fix:** YAML::Tiny 1.78, and Perl 5.44.0-4 in Debian unstable. Debian calls it a minor issue and plans no separate update for Debian 13.

### Caddy with the fixed Go

No official image has it yet, but the official **builder** image has Go 1.27.5. `caddy/Dockerfile` uses it to build the same version again, without added modules, onto the official image. `docker compose build` makes it, so the
server needs internet access and a minute for that.

Result: all 7 Go issues are gone (111 entries became 104) and nothing new came. `docker-tests.yml` checks the Go version and scans this very image. If one of the 7 came back, it would be reported as new.

**What to do**

1. Change back to the official Caddy image once one has Go 1.27.5 or newer. Until then, every Caddy or Go update needs an edit in `caddy/Dockerfile`.
2. Update Pillow to 13.1.0 when it is released, and the images when fixed ones appear: one at a time, with all tests.
3. Before public use, check libjpeg-turbo in `pikepdf` and repeat the review.

## Not covered yet

The bucket for the encrypted backups, someone to receive the monitoring's alarms, automatic updates of the server, and load tests on a real server. See [DEPLOYMENT_READINESS.md](../backend/DEPLOYMENT_READINESS.md).
