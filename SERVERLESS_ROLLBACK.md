# Rolling back

From the fastest to the most complete. None deletes data.

| Problem | Do this | Effect |
| --- | --- | --- |
| A cloud tool misbehaves | Build the site without that tool's `..._BACKEND_PILOT=true` and deploy it | The tool works in the browser again, as on today's site |
| Everything in the cloud misbehaves | Build without `BACKEND_IN_PRODUCTION`, or choose the earlier deployment in Cloudflare Pages | No page contacts the API |
| A bad release of the API or worker | `bash deploy.sh rollback` | The release before it gets all traffic |
| Costs or abuse | `gcloud tasks queues pause NAME-jobs`, then set `--max-instances` lower | Jobs wait in the database |
| The database is damaged | Neon's restore (6 hours on the free plan), or the encrypted backup | See below |
| The whole approach fails | Deploy tag `vps-backend-baseline-2027-01-01` as in `deploy/README.md` | The VPS version as it was |

The browser version of every tool stays in the site, so the first two always work.

- **The present website** on Vercel is built from `main`, which this work does not touch. Keep it until the new one has proven
  itself; going back is then only a DNS change.
- **Migration 0003 only adds** two columns and two tables. The VPS version works with it, and it need not be undone.
- **After a rollback** new releases get no traffic until `gcloud run services update-traffic NAME --to-latest`.

## Restoring a backup

Copy it from the backup bucket to a computer with the private key:

```bash
age --decrypt --identity toolnest-backup.key --output copy.dump toolnest-DATE.dump.age
pg_restore --no-owner --no-privileges --exit-on-error --single-transaction -d "$NEW_DATABASE_URL" copy.dump
```

Restore into a **new** database as `toolnest_owner`, after `neon-roles.sql`, then store its address with `deploy.sh secret` and release.
Files are not in a backup: they live for two hours at most.
