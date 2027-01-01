#!/bin/bash
# Puts the serverless version on Google Cloud. Every step can be repeated. See SERVERLESS_DEPLOYMENT.md.
#   bash deploy.sh check              what is missing; changes nothing
#   bash deploy.sh setup              accounts, queue, image store and empty secrets
#   bash deploy.sh secret NAME        stores a secret that you type or pipe in, without showing it
#   bash deploy.sh release            builds, migrates and deploys the worker, then the API
#   bash deploy.sh schedule           cleanup, backup and backup check
#   bash deploy.sh alerts             watches the API and the logs, with e-mail if ALERT_EMAIL is set
#   bash deploy.sh verify             proves from outside that it works and that the worker is private
#   bash deploy.sh rollback           the release before this one
# SETTINGS names another settings file. IMAGE deploys an image that exists, by its digest.
set -euo pipefail
cd "$(dirname "$0")"

fail() { echo "$*" >&2; exit 1; }
SETTINGS=${SETTINGS:-settings}
[ -f "$SETTINGS" ] || fail "Copy settings.example to $SETTINGS and fill it in first"
set -a; . "./${SETTINGS#./}"; set +a
for name in PROJECT REGION NAME ENVIRONMENT SITE_ORIGIN R2_ENDPOINT_URL R2_BUCKET BACKUP_BUCKET BACKUP_PUBLIC_KEY \
  BACKUP_KEEP_DAYS API_MAX_INSTANCES WORKER_MAX_INSTANCES QUEUE_MAX_CONCURRENT QUEUE_MAX_PER_SECOND; do
  [ -n "${!name:-}" ] || fail "$name is not set in $SETTINGS"
done
[ "$ENVIRONMENT" = production ] || fail "ENVIRONMENT must be production: anything else is less strict"
[ "$QUEUE_MAX_CONCURRENT" -le "$WORKER_MAX_INSTANCES" ] || fail "QUEUE_MAX_CONCURRENT is above WORKER_MAX_INSTANCES"
[[ "$SITE_ORIGIN" == https://* && "$SITE_ORIGIN" != */ && "$SITE_ORIGIN" != *\** ]] || fail "SITE_ORIGIN must be https://host"
[ "$R2_BUCKET" != "$BACKUP_BUCKET" ] || fail "Backups need a bucket of their own"

g() { gcloud --project "$PROJECT" --quiet "$@"; }
account() { echo "$NAME-$1@$PROJECT.iam.gserviceaccount.com"; }
REPO=$REGION-docker.pkg.dev/$PROJECT/$NAME
# database-url: the application's account. database-owner-url: the owner, for migrations and backups.
SECRETS="database-url database-owner-url health-token r2-access-key-id r2-secret-access-key backup-access-key-id backup-secret-access-key"

number() { g projects describe "$PROJECT" --format='value(projectNumber)'; }
# Known before the service exists, which is what its callers' tokens are made for.
worker_url() { echo "https://$NAME-worker-$(number).$REGION.run.app"; }
api_url() { echo "https://$NAME-api-$(number).$REGION.run.app"; }

check() {
  local bad=0
  command -v gcloud > /dev/null || fail "gcloud is not installed"
  [ -n "$(gcloud auth list --filter=status:ACTIVE --format='value(account)')" ] || fail "Sign in first: gcloud auth login"
  g projects describe "$PROJECT" > /dev/null || fail "No access to project $PROJECT"
  # All users of gcloud share one quota for this question, so it is sometimes refused for a moment.
  local billing=
  for _ in 1 2 3 4 5; do
    billing=$(g billing projects describe "$PROJECT" --format='value(billingEnabled)' 2> /dev/null) && break
    sleep 10
  done
  case "$billing" in
    True) ;;
    "") echo "Google did not say whether billing is on. Try again in a minute"; bad=1 ;;
    *) echo "Billing is off. Cloud Run, Cloud Tasks and Cloud Scheduler need it, even within the free tier"; bad=1 ;;
  esac
  for name in $SECRETS; do
    g secrets versions describe latest --secret "$NAME-$name" > /dev/null 2>&1 || { echo "Secret without a value: $name"; bad=1; }
  done
  [ $bad = 0 ] && echo "Ready for a release"
  return $bad
}

setup() {
  g services enable run.googleapis.com cloudtasks.googleapis.com cloudscheduler.googleapis.com \
    secretmanager.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com \
    iam.googleapis.com billingbudgets.googleapis.com monitoring.googleapis.com
  g artifacts repositories describe "$NAME" --location "$REGION" > /dev/null 2>&1 \
    || g artifacts repositories create "$NAME" --location "$REGION" --repository-format docker
  # Old images cost storage. The newest ten stay for rollbacks.
  g artifacts repositories set-cleanup-policies "$NAME" --location "$REGION" --no-dry-run --policy cleanup-policy.json
  for name in api worker tasks scheduler backup migrate; do
    g iam service-accounts describe "$(account $name)" > /dev/null 2>&1 \
      || g iam service-accounts create "$NAME-$name" --display-name "ToolNest $name ($NAME)"
  done
  for name in $SECRETS; do
    g secrets describe "$NAME-$name" > /dev/null 2>&1 || g secrets create "$NAME-$name" --replication-policy automatic
  done
  # Each account reads only what it needs.
  may_read api database-url health-token r2-access-key-id r2-secret-access-key
  may_read worker database-url health-token r2-access-key-id r2-secret-access-key
  may_read migrate database-owner-url health-token r2-access-key-id r2-secret-access-key
  may_read backup database-owner-url backup-access-key-id backup-secret-access-key
  if ! g secrets versions describe latest --secret "$NAME-health-token" > /dev/null 2>&1; then
    head -c 48 /dev/urandom | base64 | tr -d '\n' | tr '/+' '_-' | g secrets versions add "$NAME-health-token" --data-file=-
  fi

  # Google would keep the address of every visitor for 30 days. The application writes its own log
  # without addresses, and the privacy policy promises no more than that.
  local hide="logName:\"run.googleapis.com%2Frequests\" AND resource.labels.service_name:\"$NAME-\""
  if ! g logging sinks describe _Default --format='value(exclusions.name)' | grep -q "$NAME-requests"; then
    g logging sinks update _Default --add-exclusion="name=$NAME-requests,filter=$hide"
  fi

  local action=create
  g tasks queues describe "$NAME-jobs" --location "$REGION" > /dev/null 2>&1 && action=update
  # Failed jobs are counted in the database. These retries are for deliveries that did not get through,
  # and must outlast a worker that died: 20 attempts, at most a minute apart.
  g tasks queues $action "$NAME-jobs" --location "$REGION" \
    --max-concurrent-dispatches "$QUEUE_MAX_CONCURRENT" --max-dispatches-per-second "$QUEUE_MAX_PER_SECOND" \
    --max-attempts 20 --max-retry-duration 3600s --min-backoff 5s --max-backoff 60s --max-doublings 4
  for name in api worker; do
    g tasks queues add-iam-policy-binding "$NAME-jobs" --location "$REGION" \
      --member "serviceAccount:$(account $name)" --role roles/cloudtasks.enqueuer > /dev/null
    # To create tasks that are sent as this account.
    g iam service-accounts add-iam-policy-binding "$(account tasks)" \
      --member "serviceAccount:$(account $name)" --role roles/iam.serviceAccountUser > /dev/null
  done
  if [ -n "${BILLING_ACCOUNT:-}" ] \
    && [ -z "$(gcloud billing budgets list --billing-account "$BILLING_ACCOUNT" --filter "displayName=$NAME" --format 'value(name)')" ]; then
    gcloud billing budgets create --billing-account "$BILLING_ACCOUNT" --display-name "$NAME" --budget-amount "$BUDGET" \
      --filter-projects "projects/$(number)" \
      --threshold-rule percent=0.5 --threshold-rule percent=0.9 --threshold-rule percent=1.0
  fi
  echo "Done. Next: bash deploy.sh secret NAME, for each of: $SECRETS"
}

may_read() {
  local who=$1; shift
  for name in "$@"; do
    g secrets add-iam-policy-binding "$NAME-$name" --member "serviceAccount:$(account "$who")" \
      --role roles/secretmanager.secretAccessor > /dev/null
  done
}

secret() {
  [[ " $SECRETS " == *" $1 "* ]] || fail "Unknown secret. Known: $SECRETS"
  local value
  if [ -t 0 ]; then read -r -s -p "$1: " value; echo; else value=$(cat); fi
  [ -n "$value" ] || fail "Empty"
  printf %s "$value" | g secrets versions add "$NAME-$1" --data-file=-
}

release() {
  check
  local image=${IMAGE:-} backup
  if [ -z "$image" ]; then
    [ -z "$(git status --porcelain -- ../../backend .)" ] || fail "Commit your changes first, so that the release can be found again"
    # A build uploads this folder to Google. backend/.gcloudignore keeps secrets out; make sure that it does.
    local files; files=$(gcloud meta list-files-for-upload ../../backend)
    grep -q 'Dockerfile$' <<< "$files" || fail "Cannot tell what the build would upload"
    ! grep -E '(^|/)(\.env(\..*)?|\.venv|var)(/|$)' <<< "$files" | grep -v '\.env\.example$' || fail "The build would upload private files"
    image=$REPO/backend:$(git rev-parse --short=12 HEAD)
    g builds submit ../../backend --region "$REGION" --tag "$image"
  fi
  # By digest, so that all parts run exactly the same image.
  image=${image%%[:@]*}@$(g artifacts docker images describe "$image" --format='value(image_summary.digest)')
  backup=$REPO/backup:$(git rev-parse --short=12 HEAD)
  g builds submit backup --region "$REGION" --tag "$backup"

  local url; url=$(worker_url)
  # ^|^ makes | the separator, because values contain commas.
  local common="^|^ENVIRONMENT=$ENVIRONMENT|CORS_ORIGINS=$SITE_ORIGIN|QUEUE_PROVIDER=cloud_tasks|TRANSFER_MODE=presigned"
  common+="|TASKS_QUEUE=projects/$PROJECT/locations/$REGION/queues/$NAME-jobs|WORKER_URL=$url"
  common+="|TASKS_SERVICE_ACCOUNT=$(account tasks)|SCHEDULER_SERVICE_ACCOUNT=$(account scheduler)"
  common+="|STORAGE_PROVIDER=r2|R2_ENDPOINT_URL=$R2_ENDPOINT_URL|R2_BUCKET=$R2_BUCKET"
  # Cleanup runs every 15 minutes: more often would keep Neon awake, which costs. It may have to wake up first.
  common+="|CLEANUP_MAX_AGE_SECONDS=2700|DB_CONNECT_TIMEOUT_SECONDS=10|TRUSTED_PROXY_HOPS=${TRUSTED_PROXY_HOPS:-1}"
  # /tmp is memory on Cloud Run, and everything else is read-only for the service's account.
  common+="|WORK_DIR=/tmp/work|LOCAL_STORAGE_DIR=/tmp/none"
  local secrets="HEALTH_TOKEN=$NAME-health-token:latest,R2_ACCESS_KEY_ID=$NAME-r2-access-key-id:latest,R2_SECRET_ACCESS_KEY=$NAME-r2-secret-access-key:latest"

  g run jobs deploy "$NAME-migrate" --region "$REGION" --image "$image" --service-account "$(account migrate)" \
    --command python --args=-m,alembic,upgrade,head --max-retries 0 --task-timeout 300s \
    --set-env-vars "$common" --set-secrets "$secrets,DATABASE_URL=$NAME-database-owner-url:latest"
  g run jobs execute "$NAME-migrate" --region "$REGION" --wait

  # The worker first: an API that knows a new kind of job must not meet a worker that does not.
  # Private (--no-allow-unauthenticated), one job at a time, and every job in a sandbox without network.
  gcloud beta --project "$PROJECT" --quiet run deploy "$NAME-worker" --region "$REGION" --image "$image" \
    --service-account "$(account worker)" --no-allow-unauthenticated --sandbox-launcher \
    --execution-environment gen2 --cpu 1 --memory 2Gi --concurrency 1 --timeout 300s \
    --min-instances 0 --max-instances "$WORKER_MAX_INSTANCES" --cpu-boost \
    --command python --args=-m,uvicorn,app.worker.http:create_app,--factory,--no-server-header,--host,0.0.0.0,--port,8080 \
    --set-env-vars "$common|ISOLATION=cloud_run_sandbox|WORKER_THREADS=1|DB_POOL_SIZE=2|DB_MAX_OVERFLOW=0" \
    --set-secrets "$secrets,DATABASE_URL=$NAME-database-url:latest"
  for name in tasks scheduler; do
    g run services add-iam-policy-binding "$NAME-worker" --region "$REGION" \
      --member "serviceAccount:$(account $name)" --role roles/run.invoker > /dev/null
  done

  g run deploy "$NAME-api" --region "$REGION" --image "$image" \
    --service-account "$(account api)" --allow-unauthenticated \
    --execution-environment gen2 --cpu 1 --memory 512Mi --concurrency 40 --timeout 30s \
    --min-instances 0 --max-instances "$API_MAX_INSTANCES" --cpu-boost \
    --command python --args=-m,uvicorn,app.main:create_app,--factory,--no-server-header,--host,0.0.0.0,--port,8080 \
    --set-env-vars "$common|DB_POOL_SIZE=3|DB_MAX_OVERFLOW=2" \
    --set-secrets "$secrets,DATABASE_URL=$NAME-database-url:latest"

  # pg_dump, a test restore and the encryption share its memory, because /tmp is memory.
  local keys="DATABASE_OWNER_URL=$NAME-database-owner-url:latest,RCLONE_CONFIG_BACKUP_ACCESS_KEY_ID=$NAME-backup-access-key-id:latest"
  keys+=",RCLONE_CONFIG_BACKUP_SECRET_ACCESS_KEY=$NAME-backup-secret-access-key:latest"
  local place="^|^RCLONE_CONFIG_BACKUP_TYPE=s3|RCLONE_CONFIG_BACKUP_PROVIDER=Cloudflare|RCLONE_CONFIG_BACKUP_ENDPOINT=$R2_ENDPOINT_URL"
  place+="|RCLONE_S3_NO_CHECK_BUCKET=true|BACKUP_PLACE=backup:$BACKUP_BUCKET|BACKUP_PUBLIC_KEY=$BACKUP_PUBLIC_KEY|KEEP_DAYS=$BACKUP_KEEP_DAYS"
  for name in create check; do
    g run jobs deploy "$NAME-backup-$name" --region "$REGION" --image "$backup" --service-account "$(account backup)" \
      --args "$name" --max-retries 1 --task-timeout 900s --cpu 1 --memory 1Gi \
      --set-env-vars "$place" --set-secrets "$keys"
  done
  echo "API: $(api_url)"
}

schedule() {
  local action url=; url=$(worker_url)
  action=create; g scheduler jobs describe "$NAME-cleanup" --location "$REGION" > /dev/null 2>&1 && action=update
  # Also finds jobs whose worker died, jobs that were never sent, and uploads that were abandoned.
  g scheduler jobs $action http "$NAME-cleanup" --location "$REGION" --schedule "*/15 * * * *" --time-zone Etc/UTC \
    --uri "$url/internal/cleanup" --http-method POST --attempt-deadline 300s --max-retry-attempts 2 \
    --oidc-service-account-email "$(account scheduler)" --oidc-token-audience "$url"
  for entry in "create|15 2 * * *" "check|45 2 * * *"; do
    local name=$NAME-backup-${entry%%|*}
    g run jobs add-iam-policy-binding "$name" --region "$REGION" \
      --member "serviceAccount:$(account scheduler)" --role roles/run.invoker > /dev/null
    action=create; g scheduler jobs describe "$name" --location "$REGION" > /dev/null 2>&1 && action=update
    g scheduler jobs $action http "$name" --location "$REGION" --schedule "${entry#*|}" --time-zone Etc/UTC \
      --uri "https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/$name:run" --http-method POST \
      --oauth-service-account-email "$(account scheduler)"
  done
}

# Without ALERT_EMAIL, problems appear only under Monitoring > Alerting in Google's console.
alerts() {
  local channels= check host; host=$(api_url); host=${host#https://}
  if [ -n "${ALERT_EMAIL:-}" ]; then
    channels=$(g beta monitoring channels list --filter "displayName=\"$NAME\"" --format 'value(name)' | tr -d '\r' | head -n 1)
    [ -n "$channels" ] || channels=$(g beta monitoring channels create --display-name "$NAME" --type email \
      --channel-labels "email_address=$ALERT_EMAIL" --format 'value(name)' | tr -d '\r')
  fi
  # Asks only whether the API runs, so the database can still go to sleep.
  find_check() { g monitoring uptime list-configs --filter "displayName=\"$NAME-api\"" --format 'value(name)' | tr -d '\r' | head -n 1; }
  check=$(find_check)
  if [ -z "$check" ]; then
    g monitoring uptime create "$NAME-api" --resource-type uptime-url --resource-labels "host=$host,project_id=$PROJECT" \
      --protocol https --path /api/v1/health --period 5 --timeout 30 --regions asia-pacific,europe,usa-iowa
    check=$(find_check)
  fi
  policy "$NAME: the API does not answer" "$channels" '"conditionThreshold": {
    "filter": "resource.type = \"uptime_url\" AND metric.type = \"monitoring.googleapis.com/uptime_check/check_passed\" AND metric.labels.check_id = \"'"${check##*/}"'\"",
    "aggregations": [{"alignmentPeriod": "600s", "perSeriesAligner": "ALIGN_NEXT_OLDER", "crossSeriesReducer": "REDUCE_COUNT_FALSE", "groupByFields": ["resource.label.*"]}],
    "comparison": "COMPARISON_GT", "thresholdValue": 1, "duration": "300s", "trigger": {"count": 1}}' ''
  # Failed backups, backup checks and schedules, workers that do not start, and what the application calls an error.
  local own="resource.labels.service_name:\\\"$NAME-\\\" OR resource.labels.job_name:\\\"$NAME-\\\" OR resource.labels.job_id:\\\"$NAME-\\\""
  policy "$NAME: errors in the log" "$channels" '"conditionMatchedLog": {
    "filter": "('"$own"') AND (severity>=ERROR OR jsonPayload.level=\"ERROR\") AND NOT logName:\"cloudaudit\""}' \
    ', "alertStrategy": {"notificationRateLimit": {"period": "3600s"}, "autoClose": "86400s"}'
  echo "Watching $host${channels:+, with e-mail}"
}

# policy NAME CHANNEL CONDITION STRATEGY: replaces the one of the same name.
policy() {
  local old file; file=$(mktemp)
  printf '{"displayName": "%s", "combiner": "OR", "conditions": [{"displayName": "%s", %s}]%s%s}' "$1" "$1" "$3" "$4" \
    "${2:+, \"notificationChannels\": [\"$2\"]}" > "$file"
  old=$(g monitoring policies list --filter "displayName=\"$1\"" --format 'value(name)' | tr -d '\r')
  g monitoring policies create --policy-from-file "$file" > /dev/null
  rm -f "$file"
  for name in $old; do g monitoring policies delete "$name"; done
}

verify() {
  local api worker code bad=0; api=$(api_url); worker=$(worker_url)
  expect() {
    if [ "$2" = "$3" ]; then echo "ok    $1"; else echo "WRONG $1: $2 instead of $3"; bad=1; fi
  }
  status() { curl -s -o /dev/null -m 60 -w '%{http_code}' "$@"; }
  expect "API answers" "$(status "$api/api/v1/health")" 200
  expect "the worker refuses strangers" "$(status "$worker/health")" 403
  expect "the worker refuses a made-up token" "$(status -X POST -d '' -H 'Authorization: Bearer a.b.c' "$worker/internal/cleanup")" 401
  expect "no documentation in production" "$(status "$api/openapi.json")" 404
  expect "diagnostics need their token" "$(status "$api/api/v1/health/database")" 401
  # From a file, so that no process list shows the token.
  local header; header=$(mktemp); trap 'rm -f "$header"' RETURN
  printf 'X-Health-Token: %s' "$(g secrets versions access latest --secret "$NAME-health-token")" > "$header"
  for name in database storage cleanup queue usage failures; do
    expect "$name" "$(status -H @"$header" "$api/api/v1/health/$name")" 200
  done
  code=$(curl -s -m 30 -o /dev/null -D - -X OPTIONS -H "Origin: $SITE_ORIGIN" -H "Access-Control-Request-Method: POST" \
    -H "Access-Control-Request-Headers: x-access-token" "$api/api/v1/jobs" | tr -d '\r' | grep -i '^access-control-allow-origin:' | cut -d' ' -f2)
  expect "CORS lets the website in" "$code" "$SITE_ORIGIN"
  code=$(curl -s -m 30 -o /dev/null -D - -X OPTIONS -H "Origin: https://other.example" -H "Access-Control-Request-Method: POST" \
    "$api/api/v1/jobs" | grep -ci '^access-control-allow-origin:' || true)
  expect "CORS keeps others out" "$code" 0
  code=$(g run services get-iam-policy "$NAME-worker" --region "$REGION" --format json | grep -cE 'allUsers|allAuthenticatedUsers' || true)
  expect "nobody but named accounts may call the worker" "$code" 0
  code=$(g logging read "logName:\"run.googleapis.com%2Frequests\" AND resource.labels.service_name:\"$NAME-\"" \
    --freshness 1h --limit 1 --format 'value(insertId)' | wc -l)
  expect "no log with visitors' addresses" "$code" 0
  return $bad
}

rollback() {
  for name in worker api; do
    local current previous
    current=$(g run services describe "$NAME-$name" --region "$REGION" --format 'value(status.traffic[0].revisionName)')
    # The newest one that is older than the one in use and has worked: a release that never started is kept too.
    previous=$(g run revisions list --service "$NAME-$name" --region "$REGION" --sort-by '~metadata.creationTimestamp' \
      --format 'csv[no-heading](metadata.name,status.conditions.filter("type=Ready").extract("status").flatten())' | tr -d '\r' \
      | awk -F, -v now="$current" 'seen && $2 == "True" && !n++ { print $1 } $1 == now { seen = 1 }')
    [ -n "$previous" ] || fail "$NAME-$name has no earlier release that worked"
    g run services update-traffic "$NAME-$name" --region "$REGION" --to-revisions "$previous=100"
  done
  echo "Migrations stay: they only add. 'release' sends new releases no traffic until: gcloud run services update-traffic NAME --to-latest"
}

case "${1:-} $#" in
  "check 1" | "setup 1" | "release 1" | "schedule 1" | "alerts 1" | "verify 1" | "rollback 1" | "secret 2") "$@" ;;
  *) sed -n '2,10p' "$0" >&2; exit 2 ;;
esac
