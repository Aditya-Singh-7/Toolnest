# Copies the database to another place, encrypted. Runs as a Cloud Run job. See SERVERLESS_DEPLOYMENT.md.
# Neon runs PostgreSQL 18, and pg_dump refuses a server newer than itself. The VPS version stays on 17.
FROM postgres:18.7-alpine@sha256:8b91ad9fee480dd9c050dd82285299bd6922db2a7cf19afb00fdb936ec561ce5
RUN apk add --no-cache age rclone
COPY backup.sh /backup.sh
USER postgres
ENTRYPOINT ["bash", "/backup.sh"]
