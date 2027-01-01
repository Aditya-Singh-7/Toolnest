# Continuing ToolNest development on another computer

As of 2027-01-01. All work is on the branch `backend-phase-2`; `main` holds only the public website.

## Where things stand

- **Done:** Phase 1, Phase 2, the private Rotate PDF pilot, and the security and production readiness work.
  All GitHub Actions checks passed at `974bed6`. See [PHASE2_COMPLETION_REPORT.md](PHASE2_COMPLETION_REPORT.md).
- **Done:** a shared PDF engine, Compress PDF with its own private pilot, and the completed R2 adapter. All GitHub Actions
  checks passed at `0ecdc89`. See [PHASE3_COMPLETION_REPORT.md](PHASE3_COMPLETION_REPORT.md) and [PDF_PLATFORM.md](PDF_PLATFORM.md).
- **Done:** Extract PDF Pages and Delete PDF Pages with private pilots, tests with large photos, and the audit of file cleanup.
  All GitHub Actions checks passed at `7c69009`.
- **Done, on Windows with SQLite and a Redis imitation:** the whole workflow and cleanup with a real Cloudflare R2 bucket.
- **Done:** the Docker setup in [../deploy/](../deploy/README.md), with lock files and the workflow `docker-tests.yml`. All GitHub Actions
  checks passed at `1574db5`, including the escape attempts inside the container.
- **Done:** Vulnerability scans of all four images on every push to `backend-phase-2` and on pull requests. Weekly scheduled scans are not yet configured.
  A first review of the [known vulnerabilities](../deploy/README.md#known-vulnerabilities) is also done.
- **Done, on a laptop:** real R2 together with PostgreSQL, Redis and Linux workers in containers, load and failure tests, and website texts that say
  where each tool processes files.
- **Done, on a laptop:** protection against [abuse of storage](DEPLOYMENT_READINESS.md#abuse-of-storage), Caddy with a fixed Go, encrypted copies of the
  backups, more monitoring, and a [step-by-step guide for staging](../deploy/STAGING_SETUP.md).
- **Next:** answer the three decisions at the end of [STAGING_PLAN.md](STAGING_PLAN.md).
  [DEPLOYMENT_READINESS.md](DEPLOYMENT_READINESS.md) lists everything that is missing.

## Setting up

You need Git, Python 3.12 or newer and Node.js 24 (the pilot tests do not run on Node.js 20). PostgreSQL and
Redis are needed only to run the whole backend; the unit tests need neither. Commands are for PowerShell.

```powershell
git clone --branch backend-phase-2 https://github.com/Aditya-Singh-7/Toolnest.git
cd Toolnest
npm ci
npm run test:pilot
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest tests/unit
```

Expected on Windows: 19 pilot tests pass, and 797 unit tests pass with 2 skipped.

Git ignores local settings, so create them again where needed:

- `backend/.env`, to run the backend: copy `backend/.env.example` and follow [README.md](README.md#environment-setup).
- `.env.development.local`, to turn the pilot on locally: see [FRONTEND_INTEGRATION.md](FRONTEND_INTEGRATION.md).
- The Git name and email for this repository: `git config user.name` and `git config user.email`. Use the
  GitHub noreply address, because the repository is public.

## Working rules

- Work only on `backend-phase-2`. Do not change, merge into or deploy to `main`.
- Commit, push, deploy or buy something only after explicit approval.
- Keep the pilot off by default and out of published builds. Do not break the browser-based tools.
- Never put real credentials in the repository, the workflow or a chat. Scan for secrets before every push.
- Do not add dependencies, services or architecture without need.
- Add tests for each change. Do not report a test as passed unless it ran, and do not call R2 tested until a
  real bucket was used.
- Worker isolation, PostgreSQL and Redis are tested on Linux by GitHub Actions, which runs on every push.
