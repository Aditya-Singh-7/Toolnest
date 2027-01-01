# Backup and restore

| | |
| --- | --- |
| What | The whole database, with `pg_dump` 18. Not the PDF files: they live for two hours at most |
| When | Every night at 02:15 UTC (job `NAME-backup-create`). At 02:45 `NAME-backup-check` fails if the newest is older than 26 hours |
| Where | The backup bucket, with a key that opens no other bucket |
| Name | `toolnest-DATE.dump.age`, one file for each backup |
| Kept | 30 days (`BACKUP_KEEP_DAYS`). Older ones go only after a new one has arrived |
| Encryption | [age](https://age-encryption.org). The cloud has only the public half of the key |

Before it is encrypted, each copy is restored into a throwaway database. After it is sent, it is read back and compared.
`deploy/serverless/backup/test.sh` tests all of this and the restore below, and runs in CI.

## The private key

`toolnest-backup.key` is on the owner's computer, outside the project. **Without it no backup can be read, by anybody.** It needs two
more places that are offline, such as USB sticks. Never put it in Git, in the cloud or in a chat.

## Make a backup now

```bash
gcloud run jobs execute toolnest-staging-backup-create --region asia-southeast1 --wait
```

## Restore

On a computer with the private key, `age`, and PostgreSQL 18's programs. Always into a **new** database:

1. Create the database, then its accounts: `psql "$NEW_DATABASE" -v prefix=NEW_NAME -v owner_password=... -v app_password=... -f deploy/serverless/neon-roles.sql`
2. Download the copy from the backup bucket, then:

   ```bash
   age --decrypt --identity toolnest-backup.key --output copy.dump toolnest-DATE.dump.age
   # A new database has the schema "public" already, so the list leaves it out.
   pg_restore --list copy.dump | grep -v "SCHEMA.* public" > list
   pg_restore --use-list list --no-owner --no-privileges --exit-on-error --single-transaction -d "$NEW_OWNER_URL" copy.dump
   ```

3. Store the two new addresses with `deploy.sh secret database-url` and `database-owner-url`, then `deploy.sh release`.
4. Delete `copy.dump`. It is not encrypted.

Neon can also go back by itself, on the free plan up to 6 hours. That is faster, but lost together with the Neon account.
