# Security report

1 January 2027. A review by the developer's tools, **not an independent audit**. "Tested" means an automated test that runs in CI, unless
it says otherwise.

| Topic | How it works | State |
| --- | --- | --- |
| Worker is private | No public access; Cloud Run admits only two named accounts | Set in `deploy.sh`; **not yet seen on Google** |
| Second check in the worker | Audience, issuer, expiry and account of the token. Cloud Tasks cannot clean up, Scheduler cannot run jobs. Cloud Run checks the signature and removes it, so **this does not protect a worker that was made public** | Tested with 11 kinds of wrong token |
| `X-CloudTasks-*` headers | Never used: anybody can send them | By design |
| Upload links | One key, one size, one type, once, 5 minutes | Tested, **and by hand on the real R2**: every change was refused |
| Files that are not PDFs | Name and type before the upload, ending before the job, beginning in the worker | Tested |
| Access to jobs | A random token per upload; only its hash is stored | Tested for every endpoint |
| Limits per visitor | 10 uploads a minute, 60 and 300 MB an hour, 3 at once; counted in PostgreSQL | Tested with simultaneous requests at 3 instances |
| Made-up addresses | Only the last entry of `X-Forwarded-For` counts | Tested; **check on the real service** |
| PDF isolation | Sandbox without network, secrets or write access; the worker refuses to start otherwise | Refusal tested; **sandbox itself not yet seen** |
| CORS | The API names one website; the bucket needs the same rule | API tested. **The bucket has no rule yet** |
| Secrets | In Secret Manager, each account reads only its own | In `deploy.sh`. None in Git. A build uploads only listed files, and stops if a private one is among them (tested with Google's tool) |
| Database | The application's account cannot create or change tables | Tested in a container |
| Backups | Restored, then encrypted for a key that is not in the cloud, then read back | Tested in a container |
| Website switch | Without `BACKEND_IN_PRODUCTION=true` a build holds no backend code | Tested |

## Privacy

- **Google stores each visitor's address for 30 days by default**, in Cloud Run's request logs. That would break our privacy policy, so
  `setup` excludes these logs and `verify` looks for them.
- A deleted file can stay in storage for up to about 25 minutes, because its upload link must expire first. The privacy texts say 30.
- The policy now names Google Cloud, Neon and Cloudflare. It appears only when a cloud tool is switched on. **Have the legal side checked**,
  for example where the data is stored.

## Open risks

1. **The sandbox is a preview feature.** Google gives no guarantee, and only a real service can prove it works with this image.
2. Whoever has a download link can use it for up to 5 minutes, without the token.
3. The bytes of an upload that never arrives stay counted against the visitor's hour.
4. `CVE-2026-95619`, `CVE-2026-147836` and `CVE-2026-147837` are unresolved, as listed in `deploy/known-vulnerabilities.txt`. For the two
   `CVE-2026-1478..` entries there is now evidence that they do not apply: see `deploy/README.md`.
5. No external monitoring or alert by e-mail is set up, apart from the budget.
6. **Backup image:** CI now scans it. The first scan marked 30 entries as new: 1 critical, 19 high, 8 medium, 1 low, 1 unknown.
   - It is built on the PostgreSQL image that `deploy/README.md` already covers, including its critical entry, `CVE-2026-155441`.
   - Added are `rclone` 1.76.0 and `age` 1.4.0, built with Go 1.27.4. The OSV database lists known issues for Go (fixed in 1.27.5) and for
     libraries in them. They concern web, SSH and SFTP servers, proxies, OpenPGP, telemetry, and large answers from a server.
   - The job runs no server, takes nothing from visitors, and talks only to our database and R2. **No path for a visitor was found.** This comes
     from advisories and our code; the scan's own list was not compared line by line, so its entries stay marked as new.
   - Alpine had no newer `rclone` on 1 January 2027. Rebuild the image when it does.
