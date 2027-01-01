# Release checklist

Production opens only when **every** line is done. A green CI run alone is not an approval.

## Before every release

- [ ] The change is committed on its branch, and both GitHub workflows are green.
- [ ] New entries in the vulnerability reports were read.
- [ ] `bash deploy.sh release`, then `bash deploy.sh verify` without a "WRONG".
- [ ] All four tools were used once in a browser, and one file was cancelled.
- [ ] The release before this one is known to work, so that `bash deploy.sh rollback` has a target.

## Once, before the first public use

| # | Condition | Who |
| --- | --- | --- |
| 1 | Staging's website is behind Cloudflare Access and was used there, also on a real phone and in Firefox and Safari | Owner, then tester |
| 2 | The private backup key is in two more places offline | Owner |
| 3 | `ALERT_EMAIL` is set and a test warning arrived | Owner |
| 4 | A domain is chosen for website and API | Owner |
| 5 | Neon: paid plan, or the risk accepted that the free plan stops in a busy month | Owner |
| 6 | Budget and spend cap suit the expected use | Owner |
| 7 | Independent security review, including `CVE-2026-95619` | Owner |
| 8 | The sandbox's preview status is accepted, or the worker stays on a VPS | Owner |
| 9 | The privacy policy was checked by somebody who knows the law | Owner |
| 10 | Production has its own settings file, buckets, database and accounts; nothing is shared with staging | Developer |
| 11 | Merge into `main` approved | Owner |

## Opening to the public

1. `SETTINGS=settings.production bash deploy.sh setup`, the secrets, `release`, `schedule`, `alerts`, `verify`.
2. Publish the site with Rotate PDF only. Use it, watch the log for a day, then add the other tools one at a time.
3. Change the domain's DNS last. The site on Vercel stays as it is until the new one has run for two weeks: going back is then one DNS change.
