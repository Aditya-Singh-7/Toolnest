# Setting up private staging, step by step

**Status on 2027-01-01:** prepared, not carried out. Needs your approval first: buying the server, and choosing its location, term and the domain. Costs and reasons: [STAGING_PLAN.md](../backend/STAGING_PLAN.md).

**Only you can reach it:** Caddy refuses every address except those in `ALLOWED_ADDRESSES`, and search engines are told to stay away. The public website is not touched and does not know about this server.

## 1. What you need

| Item | Value |
| --- | --- |
| Server | x86-64, 2 cores, 8 GB memory, 100 GB NVMe, **Ubuntu 24.04**, shortest term |
| Two DNS records | `staging.<domain>` and `staging-api.<domain>`: type A, pointing to the server's IPv4 address. No AAAA record. In Cloudflare switch the proxy **off** (grey cloud), or every visitor would have Cloudflare's address |
| Your own address | IPv4, for `ALLOWED_ADDRESSES`, such as `203.0.113.7/32` |
| SSH key | Made on your computer: `ssh-keygen -t ed25519` |
| Later: two R2 buckets | One for files, one for backups, each with its own key |

## 2. Firewall

In the **hosting company's** firewall, because Docker's published ports go around `ufw`:

| Port | From | Why |
| --- | --- | --- |
| 22 TCP | Your address | SSH |
| 80 TCP | Everyone | Certificates, and the redirect to HTTPS |
| 443 TCP | Everyone | Certificates. Caddy itself refuses all other addresses |
| Everything else | Nobody | The API, PostgreSQL and Redis publish no ports. Visitors reach the API only through Caddy. Never open port 8000 |

Switch off the company's automatic server backups: they could keep users' files longer than the website promises.

## 3. The server

As root, through SSH:

```bash
apt update && apt -y full-upgrade
apt -y install unattended-upgrades git python3 age rclone openssl
dpkg-reconfigure -f noninteractive unattended-upgrades
# Docker from its own repository: https://docs.docker.com/engine/install/ubuntu/
docker compose version
uname -r                                  # 6.2 or newer
grep -o landlock /sys/kernel/security/lsm # must print landlock
```

Only after a second SSH session with the key works: set `PasswordAuthentication no` in `/etc/ssh/sshd_config.d/10-toolnest.conf` and run `systemctl restart ssh`. Reboot once.

## 4. The code and its settings

```bash
git clone --branch backend-phase-2 https://github.com/Aditya-Singh-7/Toolnest.git /srv/toolnest/app
cd /srv/toolnest/app/deploy
git log -1 --format=%h     # both workflows must have passed for this commit
cp .env.example .env && nano .env
```

| In `deploy/.env` | Value for staging |
| --- | --- |
| `SITE_DOMAIN`, `API_DOMAIN` | The two names from step 1 |
| `ALLOWED_ADDRESSES` | Your address. While testing on the server itself also `172.16.0.0/12`, Docker's own addresses; remove that afterwards and run `docker compose up -d caddy` |
| `ROBOTS_TAG` | `noindex` |
| `SITE_DIR`, `SECRETS_DIR` | As in the example |
| `IMAGE_TAG` | The commit printed above |
| `COMPOSE_FILE` | Leave out until step 7 |

**Secrets:** run the script in [README.md](README.md#first-setup-on-a-server), step 2. It makes `app.env` (`DATABASE_URL`, `REDIS_URL`, `HEALTH_TOKEN`), `migrate.env`, three PostgreSQL passwords and `redis.conf`, and prints none of them. Everything else has
safe defaults: see [.env.example](../backend/.env.example).

**Database:** nothing to do. The first start creates it with separate accounts for the application and for migrations, and `migrate` creates the tables.

## 5. The website

On your computer, in Git Bash, Linux or macOS, with Node.js and a copy of the repository. Then copy `out/` to the server as [README.md](README.md#website) describes, before step 6: Caddy does not start without that folder.

```bash
npm ci
NEXT_PUBLIC_SITE_URL=https://staging.<domain> npm run build
```

## 6. Start and test, with local storage

Use only sample files until step 7 is done.

```bash
docker compose build
docker compose up -d
python3 smoke_test.py --site-domain staging.<domain> --api-domain staging-api.<domain> ready site pipeline network database recovery
python3 smoke_test.py containers --secrets /etc/toolnest/secrets
```

- **HTTPS:** Caddy gets the certificates by itself within a minute. If not: `docker compose logs caddy`, and check DNS and port 80. Never test with certificate checks switched off.
- **From another connection,** such as a phone without Wi-Fi: both addresses must answer 403.
- **Do not run the groups `limits`, `refused` and `escapes` here.** They need test containers or settings that only GitHub Actions has.
- **Limits per visitor,** instead: run this on your computer, in Git Bash, Linux or macOS. It asks 300 times for a job that does not exist.

  ```bash
  curl -s -o /dev/null -w '%{http_code}\n' "https://staging-api.<domain>/api/v1/jobs/00000000-0000-4000-8000-000000000[001-300]" | sort | uniq -c
  ```

  It must print about 240 times `401` and then `429`; if a new minute began in between, run it again. Right after it, run the `pipeline` group on the server: it must still pass, because the server is another visitor.

## 7. Cloudflare R2

1. A new private bucket with a key limited to it (Object Read & Write), no public address, and a lifecycle rule that deletes objects after 1 day.
2. Follow [README.md](README.md#cloudflare-r2): `app-r2.env`, `COMPOSE_FILE=compose.yml:compose.r2.yml`, `docker compose up -d`, then `python -m app.storage` in all three services.
3. Repeat the tests of step 6 with `--storage r2`.

## 8. Backups

Set up the key, the bucket and rclone as in [README.md](README.md#a-copy-in-another-place), then:

```ini
# /etc/systemd/system/toolnest-backup.service
[Unit]
Wants=network-online.target
After=network-online.target docker.service
[Service]
Type=oneshot
# systemd does not set HOME here. rclone looks for /root/.config/rclone/rclone.conf in it.
Environment=HOME=/root
WorkingDirectory=/srv/toolnest/app/deploy
ExecStart=/usr/bin/bash backup.sh create /var/backups/toolnest
ExecStart=/usr/bin/bash backup.sh send /var/backups/toolnest backup:toolnest-backups

# /etc/systemd/system/toolnest-backup.timer
[Timer]
OnCalendar=*-*-* 03:15:00
Persistent=true
[Install]
WantedBy=timers.target
```

```bash
systemd-analyze verify /etc/systemd/system/toolnest-backup.service /etc/systemd/system/toolnest-backup.timer  # must print nothing about them
systemctl daemon-reload
systemctl enable --now toolnest-backup.timer
systemctl start toolnest-backup       # once by hand; an error is shown here
journalctl -u toolnest-backup -n 20   # must end with "Saved ..." and "Sent ..."
```

**Restore that copy on your computer** with `open` and `check`, as in [README.md](README.md#a-copy-in-another-place). That needs Linux or WSL, `age`, Docker, and in `deploy/` a settings file: `cp .env.example .env`, without changes.

## 9. Monitoring

1. Choose a service that sends an email when an expected signal stops: period 5 minutes, grace 10 minutes. Healthchecks.io has a free plan; compare at sign-up. **Your decision.**
2. Its address into `/etc/toolnest/monitor-url`, mode 0400, and the two units from [README.md](README.md#monitoring).
3. **Test it:** `docker compose stop worker`. An email must arrive within about 15 minutes. Then `docker compose start worker`.

## 10. The PDF tools

The website connects to a backend only in local development, and only to a local address. So a small relay on **your computer** passes the requests on to staging, through its Caddy and HTTPS like any visitor's. Nothing changes on the server: no open port, no other settings.

1. On your computer, get [Caddy](https://caddyserver.com/download) (one file, no installation) and save this as `relay.Caddyfile`, outside the repository:

   ```text
   {
       admin off
   }
   http://localhost:8000 {
       # Only this computer can use it.
       bind 127.0.0.1
       reverse_proxy https://staging-api.<domain> {
           header_up Host staging-api.<domain>
           # Staging accepts only its own website. This answers for the local one instead.
           header_up Origin https://staging.<domain>
           header_down Access-Control-Allow-Origin http://localhost:3000
       }
   }
   ```

2. Start it with `caddy run --config relay.Caddyfile`. No other program may use port 8000, such as a local backend.
3. In the repository, create `.env.development.local` with the five lines in [FRONTEND_INTEGRATION.md](../backend/FRONTEND_INTEGRATION.md#running-it-locally), step 3. Then run `npm ci` once and `npm run dev`.
4. Open `http://localhost:3000/rotate-pdf/`, with `localhost` and not `127.0.0.1`. After you choose a PDF, the page must show "Private pilot". Test all four tools with normal, large, damaged and password-protected files.
5. Afterwards stop both programs and delete `.env.development.local`.

## 11. Load and long operation

1. Compare 2, 3 and 4 worker threads as in [Worker size](README.md#worker-size), with `docker stats` open. Memory in use must stay below 7 GB.
2. Run for 7 days. Staging has passed if there is no unexplained alarm and one restore from the other bucket worked.

## Going back

| What | How |
| --- | --- |
| The website | Point `current` to the earlier release |
| The backend | Set `IMAGE_TAG` to the earlier commit, `docker compose up -d`. This version changes no tables, so nothing has to be undone |
| A version that changed tables | [Updates](README.md#updates) |
| The database | [Backups](README.md#backups) |
| Everything | `docker compose down`, **never with `-v`**, which deletes the data |

Coming from a version before 2027-01-01, `docker compose build` is needed once before `up`, because Caddy is now built here too.
