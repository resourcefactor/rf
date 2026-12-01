# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

`rf` is a Frappe v16 custom app by Resource Factors DMCC. Its main job is white-labelling the desk
(ERPNext → ERP, Frappe HR → HR, Frappe CRM → CRM; no Frappe support/help/docs links). It also holds
a few business customisations: currency-validation bypass monkey-patches (`rf/overrides/`, applied
from `rf/__init__.py`), restricting
Company "Delete Transactions", and company-scoped login Notes.

It is installed on several bench16 sites (rfdemo, asmademo, lpdemo, msjaguardemo), so every change
must be safe for all of them.

## Bench & App Commands

All `bench` commands must be run from `/home/erp/frappe-bench16/`.

```bash
bench build --app rf                       # after JS/CSS changes
bench --site <site> migrate                # after doctype JSON or translation changes
bench --site <site> execute rf.whitelabel.apply_whitelabel   # re-apply DB white-label by hand
bench --site <site> run-tests --module rf.rf.doctype.rf_settings.test_rf_settings
```

## Linting & Formatting

```bash
cd apps/rf
pre-commit install   # run once
pre-commit run --all-files
```

Tools: **ruff** (Python, line length 110, tabs), **eslint** + **prettier** (JS).

## White-label architecture (must survive every `bench migrate` / `bench update`)

The v16.55 desk has no top navbar. Branding lives on the `/desk` apps screen, the dock and the
sidebar header menu, whose "Help" submenu merges Navbar Settings `help_dropdown` with per-route
`frappe.help.help_links`. The work is split into three layers:

1. **Renames: `rf/translations/en.csv`.** App titles, workspace/sidebar labels and strings are
   rendered through `__()`/`_()`. rf is installed after erpnext/hrms/crm, so its rows win, and
   `en-US` inherits `en`. Add new vendor strings here (exact source text). Do **not** rename
   Workspace/Desktop Icon/Sidebar records: sync overwrites them.
2. **Client patches: `rf/public/js/rf.bundle.js`** (hashed bundle via `app_include_js`, loads after
   `desk.bundle.js`). Runs once and synchronously, gated on `frappe.boot.rf_settings.hide_help_menu`:
   - empties `SidebarHeader.prototype.get_custom_help_links`;
   - replaces `frappe.ui.misc.about` with a neutral dialog;
   - on the `desktop_screen` event, filters "About" and "Frappe Support" out of the `/desk` avatar
     menu by intercepting the Dropdown that `setup_avatar` builds.
3. **DB settings: `rf/whitelabel.py` `apply_whitelabel()`**, which is idempotent (a second run
   makes no writes). It runs on `after_migrate` (after frappe re-syncs help rows, fixtures and
   onboarding), `after_install` and `RF Settings.on_update`. It covers:
   - standard help rows: hidden, or System-Manager-only via `condition`. Rows are never deleted,
     because migrate re-adds them;
   - System Settings: `disable_product_suggestion` and `disable_standard_email_footer`;
   - Website Settings app name, footer and logos: fills empty or vendor-default values only;
   - the CRM dropdown "Login to Frappe Cloud" and "About" rows;
   - onboarding text and intro videos, via `db.set_value` so developer mode doesn't export
     vendor JSON.

`rf.api.getdoctype` overrides `frappe.desk.form.load.getdoctype` to strip DocType `documentation`
and DocField `documentation_url`, which removes the form/list "Documentation" links.

**Gotcha:** don't filter `navbar_settings` or `apps_data` in `extend_bootinfo` or `boot_session`.
`frappe/sessions.py` assigns both *after* those hooks run.

### RF Settings (`rf/rf/doctype/rf_settings/`)

Single DocType, System Manager only.

| Field | What it does |
|---|---|
| `hide_help_menu` | Gates layers 2–3 and the `getdoctype` override. |
| `whitelabel_app_name` | Explicit app name. When empty, the site's own name is kept, and Frappe/ERPNext become "ERP". |
| `disable_new_update_popup` | Update and change-log popups. |
| Logo fields | Pushed to Website/Navbar Settings only when set. Empty fields never wipe those settings. |
| `bypass_currency_validation` | Currency-validation bypass used by `rf/overrides/`. |
| `transaction_deletion_users` | Users allowed to delete Company transactions, in addition to Administrator. |
| `environment`, `environment_label`, `environment_color` | Environment bar (below). Stored in site_config, not the DB. |

### Environment bar (Staging / UAT / Development)

RF Settings > General Settings > Environment draws a full-width coloured strip (30px,
`--rf-env-bar-height`) across the top of the desk for every logged-in user. Code:
`rf/environment.py`, `rf/public/js/environment_bar.js`, `rf/public/css/environment_bar.bundle.css`.

- **Empty means production, and production has no bar.** There is no "Production" option.
  `read_config` treats an explicit `rf_environment: "Production"` (for example from `set-config`) as
  unset, so it draws nothing and doesn't fail the Select's options check when the form is saved.

- **The values live in `site_config.json`** (`rf_environment`, `rf_environment_label`,
  `rf_environment_color`), not in `tabSingles`. A staging site restored from a production backup
  would otherwise say PRODUCTION. `RFSettings.load_from_db` overlays the three fields from
  site_config, and `push_environment` (on_update) writes them back. The DB copy is never read, so
  don't use `frappe.db.get_single_value("RF Settings", "environment")`: use
  `rf.environment.get_environment()`. They can also be set from the shell with
  `bench --site <site> set-config rf_environment Staging`.
- **They are read from disk (`rf.environment.read_config`), not `frappe.conf`.** `frappe.conf` is
  cached per worker for 60s with no cross-worker invalidation, so after a save the reload could hit
  a worker that still has the old value.
- **Shipped in `extend_bootinfo`, not `boot_session`.** `boot_session`'s output is cached in Redis
  per user, while `extend_bootinfo` runs on every desk load.
- **Layout:** the v16 body is a flex row `[dock | sidebar | .main-section]`, each column `100dvh`. The
  bar is `position: fixed`, `body` gets `padding-top` (`!important`, because the desk sets
  `body { padding: 0 !important }`), and those columns shrink by the bar height. The sidebar and its
  mobile scrim need `!important` too, because frappe's `Sidebar.set_height()` writes an inline
  `height: innerHeight` when the mobile toggle is tapped. If a frappe update adds another
  viewport-height shell column, add it to that CSS list.
- Clearing Environment also clears Bar Text and Bar Color (`validate`), so hidden values don't come
  back later.

## Files Backup and the S3 database-only override

- `rf/files_backup/` backs up each site's public and private files to its own bucket with rclone
  (incremental, optional encryption, old versions kept N days). Settings are a "Files Backup" tab in
  `Whitelabel Setting` on version-15 and in `RF Settings` on version-16; shared code picks the doctype
  with `rf.files_backup.settings_doctype()`. Setup, restore and operations: `rf/files_backup/README.md`.
- `rf/overrides/s3_backup.py` makes Frappe's S3 backup build no file archives when "Backup Files" is
  unticked (files go through Files Backup instead). Wired in `hooks.py` with `before_job` (scheduled and
  queued S3 jobs) and `override_whitelisted_methods` (the "Take Backup Now" button).
- `rf/files_backup/` and `rf/overrides/s3_backup.py` are identical on version-15 and version-16. Change
  them on both branches together.

## Rules for every change

### Commits, PRs and comments
- No AI co-author trailer (`Co-Authored-By:` naming an AI tool), no "Generated with ..." footer, and no
  mention of the AI tool or its vendor in commit messages, PR descriptions or code comments.
- A change that applies to both Frappe versions is committed to `version-15` and `version-16`, with the
  same message.

### rf code is bench-wide, the schema is per site
- After a pull, every site on the bench runs the new rf code, but only migrated sites have the new
  fields and doctypes. Guard code that uses new fields: server side `doc.meta.has_field("<field>")`
  (see `validate()` in `rf/files_backup/settings.py`), form JS `if (!frm.fields_dict.<field>) return;`.
- Hooks are cached per site in Redis. After deploying a `hooks.py` change, run
  `bench --site <site> clear-cache` on each site and reload the web and background workers, or the old
  hooks keep running.
- Keep settings and secrets out of the browser: anything added to the settings doctype that is sent in
  `boot_session` must be stripped (see `strip_from_boot()`).

### Override Frappe/ERPNext from rf, don't edit core
- Core edits are lost on every `bench update`. Put the fix in `rf/overrides/` and wire it with a hook
  (`override_whitelisted_methods`, `override_doctype_class`, `doc_events`, `before_job`, ...).
- Cover every way the code runs. A form button calls its method with `frappe.call` inside the web
  request, not as a background job, so `before_job` never sees it: route it with
  `override_whitelisted_methods`. Scheduled jobs reach `before_job` as
  `run_scheduled_job(job_type="<module>.<function>")`, so check `kwargs["job_type"]` as well as `method`.
- An overriding whitelisted method keeps the original's permission check or a stricter one
  (`frappe.only_for(...)`).
- Monkey-patches: patch only for the duration of the call and restore afterwards, make the patch
  idempotent (a marker attribute), patch the name the caller looks up at call time (a function imported
  inside the caller is looked up on its source module), and do nothing if the target has gone, so a
  Frappe update falls back to Frappe's own behaviour.
- Module paths differ between versions (S3 Backup Settings: v15
  `frappe.integrations.doctype.s3_backup_settings...`, v16
  `offsite_backups.offsite_backups.doctype.s3_backup_settings...`). Shared code handles both.

### Testing
- Test on a local bench15/bench16 site before production.
- Measure the effect, not the call (for example, count the tar files written, not the uploads), and run
  a control with the fix turned off that shows the bug.

### Deploying to production
- Reload without downtime: TERM the gunicorn workers in small batches (not the master; it is started
  with `--preload`, does not import rf, and HUPing it has crashed it before), then TERM the rq workers
  (supervisor restarts them). Check that every site returns 200 afterwards.
- Sites that need new fields: `bench --site <site> migrate`, one site at a time. Never assume a default
  site.
