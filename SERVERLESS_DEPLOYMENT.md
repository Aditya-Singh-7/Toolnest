# Deploying the serverless version

Everything Google needs is in `deploy/serverless/deploy.sh`. Every step can be repeated. **It has not run against a real
account yet**: its commands were only checked with Google's own command-line tool, which reads them before it signs in.

## What only you can do

| What | Why | Cost |
| --- | --- | --- |
| Google Cloud project with **billing** on | Cloud Run, Tasks and Scheduler refuse to work without it | Within free amounts at first; charges start by themselves above them |
| `gcloud auth login` | The script uses your account | – |
| Neon project, PostgreSQL 18 | Database | Free plan for a trial; see the cost estimate |
| R2: bucket, backup bucket, two keys, CORS | The present key may not change CORS rules | Free amounts first |
| `npx wrangler login` | Cloudflare Pages | – |
| A domain | Website and API. None is set in this project | Your registrar |

Never send keys in a chat or put them in Git. `deploy.sh secret NAME` asks for each one without showing it.

## Steps

1. **Settings.** `cd deploy/serverless && cp settings.example settings`, then fill it in. Git ignores the file.
2. **Neon.** Choose a region next to `REGION`. Create a database for this environment and run `neon-roles.sql` on it once with `psql`, with a prefix of its own. Use the address **without** `-pooler`.
3. **R2.** Create both buckets, private. Give each a key limited to it ("Object Read & Write"). Copy `r2-cors.example.json`,
   enter the website's address, and apply it with a last-resort expiry of one day:

   ```bash
   npx wrangler r2 bucket cors set BUCKET --file r2-cors.json
   npx wrangler r2 bucket lifecycle add BUCKET expire --expire-days 1
   ```

4. **Backup key.** On a computer that is not a server: `age-keygen -o toolnest-backup.key`. The public half goes into `settings`.
   Keep the private half offline in two places. Without it no backup can be read.
5. **Google Cloud.**

   ```bash
   bash deploy.sh setup
   bash deploy.sh secret database-url        # postgresql+psycopg://toolnest_app:...@HOST/DB?sslmode=require
   bash deploy.sh secret database-owner-url  # the same with toolnest_owner
   # then r2-access-key-id, r2-secret-access-key, backup-access-key-id, backup-secret-access-key
   bash deploy.sh release
   bash deploy.sh schedule
   bash deploy.sh verify
   ```

   `setup` creates the health token itself. It also stops Google from storing visitors' addresses in request logs.
6. **Website.** Build with these values, then `npx wrangler pages deploy out --project-name NAME`:

   ```text
   NEXT_PUBLIC_SITE_URL=https://staging.example.com
   BACKEND_IN_PRODUCTION=true
   NEXT_PUBLIC_API_BASE_URL=https://API-ADDRESS
   NEXT_PUBLIC_API_TRANSFER=presigned
   NEXT_PUBLIC_ROTATE_PDF_BACKEND_PILOT=true
   ```

   Only Rotate PDF at first. The others have switches of their own. Protect staging with Cloudflare Access.

## Before staging counts as passed

- [ ] `deploy.sh verify` reports no problem. The worker having started at all shows that the sandbox holds.
- [ ] **Visitors' addresses:** upload from two networks, and with a made-up `X-Forwarded-For`. The limits must follow the real
      address. Each proxy in front of Cloud Run, such as a load balancer, raises `TRUSTED_PROXY_HOPS` by one.
- [ ] Rotate a PDF in Chrome, Firefox and Safari, also on a phone.
- [ ] `npm run test:pilot:browser` passes against staging, and the benchmark is repeated there.
- [ ] A backup was made, and one was opened with the private key and restored on another computer.
- [ ] `deploy.sh rollback` was tried.
- [ ] The budget alert arrived. It is an e-mail, **not a limit**: only the maximum numbers of instances hold costs down.

## API address

The `run.app` address works at once and is enough for staging. Google calls its own-domain mapping for Cloud Run a preview
with limited regions; it recommends a load balancer, which costs extra every month.
