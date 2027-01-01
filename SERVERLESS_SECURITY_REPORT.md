# Security report

1 January 2027. A review by the developer's tools, **not an independent audit**. "Tested" means an automated test that runs in CI, unless
it says otherwise. "Live" means tried on staging, on the real Cloud Run, on 1 January 2027.

| Topic | How it works | State |
| --- | --- | --- |
| Worker is private | No public access; Cloud Run admits only two named accounts | Live: strangers get 403, a made-up token 401 |
| Second check in the worker | Audience, issuer, expiry and account of the token. Cloud Tasks cannot clean up, Scheduler cannot run jobs. Cloud Run checks the signature and removes it, so **this does not protect a worker that was made public** | Tested with 11 kinds of wrong token |
| `X-CloudTasks-*` headers | Never used: anybody can send them | By design |
| Upload links | One key, one size, one type, once, 5 minutes | Tested, **and by hand on the real R2**: every change was refused |
| Files that are not PDFs | Name and type before the upload, ending before the job, beginning in the worker | Tested |
| Access to jobs | A random token per upload; only its hash is stored | Tested for every endpoint. Live: another token gets 404 for reading, downloading and deleting |
| Limits per visitor | 10 uploads a minute, 60 and 300 MB an hour, 3 at once; counted in PostgreSQL | Tested with simultaneous requests at 3 instances |
| Made-up addresses | Only the last entry of `X-Forwarded-For` counts | Tested. Live: 14 uploads with 14 made-up addresses were limited as one visitor |
| PDF isolation | Sandbox without network, secrets or write access; the worker refuses to start otherwise | Live: the worker tries to break out at each start, **found no way** and works. Files of another job are out of reach too |
| CORS | The API names one website; the bucket needs the same rule | Live: both, with the website's address in Chrome |
| Secrets | In Secret Manager, each account reads only its own | In `deploy.sh`. None in Git. A build uploads only listed files, and stops if a private one is among them (tested with Google's tool) |
| Database | The application's account cannot create or change tables | Tested in a container, and used on Neon |
| Backups | Restored, then encrypted for a key that is not in the cloud, then read back | Tested. Live: a real copy was downloaded, opened with the private key and restored |
| Website switch | Without `BACKEND_IN_PRODUCTION=true` a build holds no backend code | Tested |

## Privacy

- **Google stores each visitor's address for 30 days by default**, in Cloud Run's request logs. That would break our privacy policy, so
  `setup` excludes these logs. Live: none was found.
- A deleted file can stay in storage for up to about 25 minutes, because its upload link must expire first. The privacy texts say 30.
- The policy now names Google Cloud, Neon and Cloudflare. It appears only when a cloud tool is switched on. **Have the legal side checked**,
  for example where the data is stored.

## Open risks

1. **The sandbox is a preview feature.** It works on staging, but Google gives no guarantee and may change it.
   The worker would then refuse to start, rather than work without isolation.
2. Whoever has a download link can use it for up to 5 minutes, without the token.
3. The bytes of an upload that never arrives stay counted against the visitor's hour.
4. `CVE-2026-95619` in `libstdc++6` is unresolved: see `deploy/README.md`. It needs the independent review.
5. Alerts exist, but **no e-mail address is set** (`ALERT_EMAIL`), so nobody is told.
6. **Backup image:** CI now scans it. The first scan marked 30 entries as new: 1 critical, 19 high, 8 medium, 1 low, 1 unknown.
   - It is built on the PostgreSQL image that `deploy/README.md` already covers, including its critical entry, `CVE-2026-155441`.
   - Added are `rclone` 1.76.0 and `age` 1.4.0, built with Go 1.27.4. The OSV database lists known issues for Go (fixed in 1.27.5) and for
     libraries in them. They concern web, SSH and SFTP servers, proxies, OpenPGP, telemetry, and large answers from a server.
   - The job runs no server, takes nothing from visitors, and talks only to our database and R2. **No path for a visitor was found.** This comes
     from advisories and our code; the scan's own list was not compared line by line, so its entries stay marked as new.
   - Since then it moved to PostgreSQL 18, and the scan shows the same numbers.
   - Alpine had no newer `rclone` on 1 January 2027. Rebuild the image when it does.
7. **The spend cap can be used against the service:** somebody who causes enough cost stops Cloud Run until the next month. The limits for
   each visitor and the 5 workers slow that down.
8. Staging and the VPS version share the bucket `toolnest-private` and its key. Production needs its own.
9. Both of staging's database accounts can connect to Neon's empty database `neondb`, as every account there can. They have no rights to data in it.
