# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this app is

`rf` is a Frappe framework app ("RF Whitelabel App") that whitelabels ERPNext/Frappe Desk and the public
website for Resource Factors' branding (logos, favicon, navbar colors/title, login page branding, splash
image, update-popup suppression), plus a couple of small admin utilities layered on top of core Frappe
doctypes (User Permission, Note). It is not a standalone app — it runs inside a Frappe bench alongside
other apps (ERPNext, etc.) and depends on the bench's Python/Node environment.

Bench: `~/frappe-bench15` (production-grade, v15). This app has no `package.json`/test suite of its own;
JS tooling and linting run from the bench root via `pre-commit`.

## Common commands

Run from the bench root (`~/frappe-bench15`), not from `apps/rf`, unless noted.

```bash
# Apply DocType/schema changes after editing any doctype .json
bench --site <site> migrate

# Run an arbitrary Python function in the app (e.g. one-off patches/utilities)
bench execute rf.api.<method_name>
bench execute rf.patches.patch_datatable_index_width.execute

# Restart to pick up hooks.py / server-side changes
bench restart

# Rebuild JS bundles (whitelabel.bundle.js etc.) after editing rf/public/js
bench build --app rf

# Watch mode during frontend development
bench watch

# Console for ad-hoc debugging
bench --site <site> console
```

Linting/formatting (from `apps/rf`, via pre-commit — there is no separate lint/test npm script):

```bash
pre-commit install       # one-time
pre-commit run --all-files
```

Pre-commit chain: `ruff` (import sort + lint + format, tab-indent/double-quote style per
`pyproject.toml`), `prettier` (js/vue/scss), `eslint` (js, `--quiet`). Excludes `rf/public/dist/**`,
`rf/templates/includes/**`, and `rf/public/js/lib/**` from prettier/eslint.

There is no automated test suite in this app currently (no `test_*.py` files beyond the Frappe
boilerplate `test_whitelabel_setting.py` stub). If you add tests, run them with:

```bash
bench --site <site> run-tests --app rf
```

## Architecture

### Whitelabeling flow (`rf/api.py`, `rf/hooks.py`)

This is the core of the app. Key hook wiring in `hooks.py`:

- `after_migrate = [whitelabel_patch, setup_note_company_field]` — re-applies branding and ensures the
  Note company-restriction custom field exists every time doctypes are migrated. `whitelabel_patch()`
  deletes the stock ERPNext welcome page, blanks the welcome blog post, and rewrites onboarding
  module/step titles and descriptions (replacing "ERPNext" with the configured `brand_name`), then
  updates Website Settings / System Settings (OTP issuer) app name.
- `boot_session` → `boot_session()` attaches the singleton `Whitelabel Setting` doc to `bootinfo` for
  logged-in users, which the client-side bundle (`whitelabel.bundle.js`) reads to apply navbar logo,
  colors, title, and to suppress the update popup.
- `extend_bootinfo` → `extend_bootinfo()` runs **after** `bootinfo.notes` is populated and filters login
  popup Notes by company: a Note's `restrict_to_companies` (child table `Note Restrict Company`, see
  `rf/custom/note.json` for the custom field fixture) is checked against the user's `User Permission`
  rows for `allow="Company"`; unrestricted notes still show to everyone. This must stay in
  `extend_bootinfo`, not `boot_session`, because notes aren't set yet at `boot_session` time.
- `update_website_context` → `get_website_context()` swaps in a custom login-page logo
  (`login_logo_url` from site config) but only for Guest sessions, so authenticated Desk sessions keep
  the navbar branding from `Whitelabel Setting`.
- `override_whitelisted_methods` replaces core `frappe.utils.change_log.show_update_popup` with
  `rf.api.ignore_update_popup`, which checks the `disable_new_update_popup` flag on `Whitelabel Setting`
  before showing the update popup.
- Branding/theming constants live in two places: `hooks.py` (`brand_html`, `brand_name`,
  `website_context` favicon/splash) for static/build-time values, and the singleton **Whitelabel
  Setting** doctype (`rf/rf/doctype/whitelabel_setting/`) for admin-editable values (logos, navbar
  colors/title, help menu visibility, update popup toggle).

### User Permission Manager (`rf/rf/page/user_permission_manager/`, `rf/api.py`)

A custom desk Page (not a DocType) that provides a bulk checkbox-grid UI for adding/removing
`User Permission` rows for a given user + `allow` doctype, instead of adding them one at a time via the
standard list. Access control is intentionally **not** hardcoded to System Manager — it mirrors
`Page.is_permitted()` via `check_user_permission_manager_access()` in `api.py`, so restricting/opening
access is done by editing the page's `roles` in `user_permission_manager.json`, not by changing Python.

- `get_user_permission_manager_data` — reads existing `for_value`s for a user/allow/scope tuple so the
  UI can pre-check the grid to match what's already saved. The filter tuple (`user`, `allow`,
  `applicable_for`, `apply_to_all_doctypes`) mirrors `User Permission`'s own duplicate-detection logic
  exactly, so the UI never disagrees with what the server considers a duplicate.
- `save_user_permission_manager_selection` — bulk create/delete. Each addition uses
  `frappe.db.savepoint()` per row and calls core `insert_user_perm()`; a row that fails validation
  (e.g. a duplicate "is default") is rolled back to its savepoint and skipped rather than aborting the
  whole batch — check the `skipped` list in the response rather than assuming success.

### Note company restriction (`rf/rf/doctype/note_restrict_company/`, `rf/custom/note.json`)

`Note Restrict Company` is a child table doctype attached to core `Note` via the `restrict_to_companies`
custom field (defined both as a fixture in `hooks.py` and defensively re-created by
`setup_note_company_field()` on every migrate, in case the fixture is missing on a given site). See the
whitelabeling flow section above for how this gates which login popups a user sees.

### Directory map

- `rf/api.py` — nearly all server-side whitelisted logic and hook targets for this app; start here.
- `rf/hooks.py` — all Frappe hook wiring; the source of truth for what runs when.
- `rf/rf/doctype/` — app-specific DocTypes (`Whitelabel Setting` singleton, which also holds the
  Files Backup tab, and the `Note Restrict Company` child table).
- `rf/rf/page/` — custom Desk pages (`User Permission Manager`).
- `rf/custom/` — Frappe "customize form" fixtures applied to core doctypes (e.g. `note.json` adds the
  `restrict_to_companies` field to `Note`).
- `rf/patches/` — one-off data migration scripts invoked via `bench execute rf.patches.<module>.execute`
  (not wired into `patches.txt` — run manually per the README/hooks comments).
- `rf/public/js/whitelabel.bundle.js` — desk-side branding application (`app_include_js`).
- `rf/public/js/whitelabel_web.js` — public website branding application (`web_include_js`).
- `rf/templates/` — Jinja page templates for the public site.
- `rf/config/desktop.py`, `rf/config/docs.py` — standard Frappe app config stubs.
- `rf/files_backup/` — per-site incremental files backup (see below).
- `rf/overrides/` — fixes to core behaviour wired from `hooks.py` (`data_import.py`, `s3_backup.py`).

## Working conventions specific to this repo

- Formatting is tab-indented, double-quoted Python per `pyproject.toml`'s ruff config — let
  `ruff format` handle it rather than hand-matching style.
- Prefer `frappe.db.get_value/set_value`, `frappe.get_doc`, `frappe.qb` over raw SQL (one existing
  exception: `update_field_label()` in `api.py` uses raw SQL against `tabDocField` — don't treat that as
  a pattern to copy).
- New server-side entry points called from the client must be `@frappe.whitelist()`; guest-accessible
  endpoints (e.g. `get_login_logo_url`) additionally need `allow_guest=True`.
- When adding admin-editable branding options, add fields to the `Whitelabel Setting` singleton rather
  than introducing a new settings doctype.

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
