# Running ToolNest with Docker

**Status on 2026-12-30:** not deployed. All container tests passed in [GitHub Actions](https://github.com/Aditya-Singh-7/Toolnest/actions/runs/52736350142) at `d4f2ae9`, before pip was removed from the image. They run again
after every push (`docker-tests.yml`); check the latest run.

## What runs

| Service | Task | Networks | Memory |
| --- | --- | --- | --- |
| `caddy` | HTTPS, the website's files, passing requests to the API | `public`, `proxy` | 256 MB |
| `api` | Uploads, jobs, downloads. Exactly one process | `proxy`, `data` | 512 MB |
| `worker` | PDF jobs | `data` | 2560 MB, 1.5 processors |
| `cleanup` | Deletes expired files, recovers jobs | `data` | 256 MB |
| `migrate` | Updates the database tables, then ends | `data` | 256 MB |
| `postgres`, `redis` | Database and queue | `data` | 1 GB, 256 MB |

- **Website:** plain files on the server that Caddy reads. It needs no Node.js, no container of its own and no paid host.
- **Networks:** only Caddy publishes ports (80 and 443). `proxy` and `data` have no way to the internet. `compose.r2.yml` adds `egress`, which
  lets the API, worker and cleanup call out to R2 and publishes nothing.
- **Files:** `compose.yml` is the setup, `compose.r2.yml` adds R2, and `compose.ci.yml` is for automated tests only.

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

Wait until all local files have expired before switching: cleanup cannot delete files in storage that is no longer configured. Docker cannot limit `egress` to
Cloudflare's addresses.

## Updates

- **Our code:** set `IMAGE_TAG` in `.env` to the new commit, then `docker compose build` and `docker compose up -d`. Migrations run first; if they fail,
  the new version does not start.
- **Going back:** set `IMAGE_TAG` to the earlier commit and run `docker compose up -d`. If the newer version changed the tables, first undo that with the
  newer image: `docker compose run --rm migrate python -m alembic downgrade -1`.
- **Base images** are pinned by version and digest in `backend/Dockerfile` and the Compose files, so they change only by an edit. Check monthly.
- **Changing a password:** PostgreSQL reads its password files only when it is first set up. Change the account with `ALTER ROLE`, then the files, then restart the services.

## Python packages

`backend/requirements.txt` and `requirements-dev.txt` are edited by hand. The lock files are generated from them: every package, exact versions, hashes. The image
installs only what they list, and then removes pip, which nothing needs at run time. After changing a requirements file, run in `backend/` with `uv` 0.14.0 (`pip install uv==0.14.0`):

```bash
uv pip compile requirements.txt --python-version 3.12 --python-platform x86_64-manylinux_2_28 --generate-hashes --only-binary :all: -q -o requirements.lock
uv pip compile requirements-dev.txt -c requirements.lock --python-version 3.12 --python-platform x86_64-manylinux_2_28 --generate-hashes --only-binary :all: -q -o requirements-dev.lock
```

- Versions already locked stay. To update an indirect package, add `--upgrade-package <name>` to both commands, then run them once more without it.
- Update one package at a time, read the difference, and run all tests. Review monthly and after security notices.
- `docker-tests.yml` generates the files again and fails if they differ. It also lists known vulnerabilities, for information.
- Hashes show that a package has not changed since it was locked, not that it is safe.

### Known vulnerabilities

The report of `d4f2ae9` had 244 entries for 144 different issues: 2 critical, 65 high, 106 medium and 71 lower or unknown. They do not fail the workflow.

- **Critical:** `CVE-2026-151128` and `CVE-2026-151129` in Debian's `perl-base`, without a fix. No service uses Perl.
- **High:** all in Debian's packages, none with a fix listed. Not assessed one by one.
- **Pillow 13.0.0, medium:** `GHSA-rr9w-vmjp-9cg9`, without a fix. It concerns `ImageMath`, which the application does not use.
- **pip 25.0.1, 5 medium and 1 low:** the reason for removing pip from the image, which was done after that report.

Review them before public use, and move to a newer base image when Debian or Python publishes fixes.

## Not covered yet

Backups and a practised restore, monitoring (a worker that hangs without crashing goes unnoticed), automatic updates of the server, load tests, and R2 with real keys
inside containers. See [DEPLOYMENT_READINESS.md](../backend/DEPLOYMENT_READINESS.md).
