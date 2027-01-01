# Copies the database to another place, encrypted. Runs as a Cloud Run job. See SERVERLESS_DEPLOYMENT.md.
# The same PostgreSQL version as the server's: pg_dump refuses a newer one.
FROM postgres:17.12-alpine@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325
RUN apk add --no-cache age rclone
COPY backup.sh /backup.sh
USER postgres
ENTRYPOINT ["bash", "/backup.sh"]
