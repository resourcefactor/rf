# Files Backup

Incremental offsite backup of a site's attachments (`public/files` and `private/files`) to
S3-compatible storage (iDrive e2), one bucket per client, using [rclone](https://rclone.org).
Code: `rf/files_backup/` (engine `__init__.py`, bucket rules and location marker `bucket.py`,
form buttons `api.py`, tab validation `settings.py`), bench commands in `rf/commands.py`.

Use it together with Frappe's own **S3 Backup Settings** set to database only. Frappe's S3 job packs
all files into tar archives on every run, which times out on sites with large file sets; this
uploads only new or changed files.

Needs the `rclone` binary on the server (PATH, `~/bin`, `/usr/local/bin` or `/usr/bin`, or set
**rclone Path**). boto3 comes with Frappe.

## What it keeps

| On the site | In the bucket |
|---|---|
| File exists | Current copy, kept forever |
| File replaced | New copy current; old copy kept for **Keep Deleted / Old Versions** days |
| File deleted | Copy kept for **Keep Deleted / Old Versions** days, then removed |

This relies on bucket versioning plus lifecycle rules, which **Files Backup > Create / Check Bucket** sets up. That
button refuses any bucket with a rule that expires current files (such as the 3-7 day database
backup buckets).

A run that would delete more than **Max Deletions per Run** files stops deleting and is marked
Failed, so an emptied folder on the server can't wipe the backup.

## Setup per site

The settings are the **Files Backup** tab of **Whitelabel Setting** (version-15) or **RF Settings**
(version-16). The buttons are in the **Files Backup** menu at the top of that form.

1. **Copy from S3 Backup Settings** takes over the endpoint and key (bucket suggestion:
   `<db-bucket>-files`), or fill them in.
2. Optional: **Generate Encryption Keys** (or tick **Encrypt Files** and paste existing rclone crypt
   keys), and save both values in Vault straight away.
3. **Create / Check Bucket**.
4. First large upload from the shell, outside the background workers:
   `bench --site <site> rf-files-backup` (add `--dry-run` to preview).
5. Tick **Enable Files Backup** and set **Run at Hour**. After that the scheduler runs it daily.
6. In S3 Backup Settings, untick **Backup Files**. Frappe on its own still builds the file archives
   in that case; rf's `before_job` hook (`rf/overrides/s3_backup.py`) makes the S3 job build the
   database and config backup only. It works on sites that have rf installed (after a clear-cache or
   migrate, so the hook is loaded), with no change to Frappe itself.

## Running and monitoring

- The `hourly_long` scheduler event queues a run once a day after **Run at Hour**, on the long queue.
  Only one site per bench runs at a time; a site that finds the bench busy tries again the next hour.
- A scheduled run stops starting new uploads after **Max Hours per Run** (status Partial) and
  continues the next day.
- Results: the **Last Run** section, Error Log ("RF Files Backup failed on ..."), an email to
  **Notify Email** (if the site can send mail), and on the server
  `~/logs/rf-files-backup/<site>.status` (one line) plus `<site>.log` (rclone JSON log).

Status file example:

```
2026-11-30 02:03:12 status=Success uploaded=12 deleted=0 bytes=48211
```

## Restore

With the app (any site that has the same settings):

```bash
bench --site <site> rf-files-restore /tmp/restore-<site>                      # everything
bench --site <site> rf-files-restore /tmp/r --kind private --include "*INV-0042*"
bench --site <site> rf-files-restore /tmp/r --at "2026-11-20 10:00:00"        # as it was then
```

The target must be a new or empty folder, never the site's files folder. Copy what you need back
into `sites/<site>/public/files` or `private/files` afterwards.

### Without Frappe (server lost)

You need the bucket name, the S3 key and secret, and, for encrypted sites, the two keys from Vault.
On any machine with rclone, create `rclone.conf`:

```ini
[s3]
type = s3
provider = IDrive
access_key_id = <key>
secret_access_key = <secret>
endpoint = <endpoint host>

# only for encrypted sites
[files]
type = crypt
remote = s3:<bucket>
filename_encryption = standard
directory_name_encryption = true
password = <output of: rclone obscure '<password from Vault>'>
password2 = <output of: rclone obscure '<salt from Vault>'>
```

Then:

```bash
rclone --config rclone.conf copy s3:<bucket>/private ./private      # plain
rclone --config rclone.conf copy files:private ./private            # encrypted
```

Add the folder prefix after the bucket name if one is set (`s3:<bucket>/<prefix>/private`, or
`remote = s3:<bucket>/<prefix>` for the crypt remote). Add `--s3-version-at "<time>"` to restore an
earlier state.
