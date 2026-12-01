"""Files Backup tab of the app settings (Whitelabel Setting on v15, RF Settings on v16).

All fields of the tab start with "fb_". None of them is mandatory unless Files Backup is enabled, so
the branding settings can still be saved on sites that don't use it.
"""

import frappe
from frappe.utils import cint, flt

# Values used when a field has never been saved (the tab was added to an existing settings record).
DEFAULTS = {
	"fb_provider": "IDrive",
	"fb_keep_deleted_days": 90,
	"fb_public": 1,
	"fb_private": 1,
	"fb_run_hour": 2,
	"fb_max_hours": 5,
	"fb_transfers": 16,
	"fb_max_delete": 1000,
}

# Changing any of these means the bucket must be checked again before the next run.
LOCATION_FIELDS = (
	"fb_endpoint_url",
	"fb_access_key_id",
	"fb_bucket",
	"fb_folder_prefix",
	"fb_keep_deleted_days",
	"fb_encrypt",
)
SECRET_FIELDS = ("fb_secret_access_key", "fb_crypt_password", "fb_crypt_salt")


def set_defaults(doc):
	for field, value in DEFAULTS.items():
		if doc.get(field) in (None, ""):
			doc.set(field, value)


def validate(doc):
	"""Called from the settings DocType's validate()."""
	if not doc.meta.has_field("fb_enabled"):
		# rf code is shared by the bench: a site that has not been migrated since the tab was added
		return
	set_defaults(doc)
	for field in (
		"fb_provider",
		"fb_endpoint_url",
		"fb_access_key_id",
		"fb_bucket",
		"fb_bandwidth_limit",
		"fb_rclone_path",
	):
		if doc.get(field):
			doc.set(field, doc.get(field).strip())
	doc.fb_folder_prefix = (doc.fb_folder_prefix or "").strip().strip("/")
	if not 0 <= cint(doc.fb_run_hour) <= 23:
		frappe.throw("Files Backup: Run at Hour must be between 0 and 23.")
	if cint(doc.fb_keep_deleted_days) < 1:
		frappe.throw("Files Backup: Keep Deleted / Old Versions must be at least 1 day.")
	if flt(doc.fb_max_hours) <= 0:
		doc.fb_max_hours = DEFAULTS["fb_max_hours"]

	before = doc.get_doc_before_save()
	if before:
		changed = any(str(doc.get(f) or "") != str(before.get(f) or "") for f in LOCATION_FIELDS)
		secrets_changed = any(doc.get(f) and not doc.is_dummy_password(doc.get(f)) for f in SECRET_FIELDS)
		if changed or secrets_changed:
			doc.fb_bucket_ready = 0
	if doc.fb_enabled and not doc.fb_bucket_ready:
		doc.fb_enabled = 0
		frappe.msgprint(
			"Files Backup stays off until you click Files Backup > Create / Check Bucket.", alert=True
		)


def is_files_backup_field(fieldname: str) -> bool:
	return fieldname.startswith("fb_") or fieldname == "files_backup_tab"


def strip_from_boot(settings):
	"""Remove the Files Backup fields from the settings sent to every browser at login.

	Works on a Document (v15 boot_session) or a dict (v16 boot_session).
	"""
	if isinstance(settings, dict):
		for key in [k for k in settings if is_files_backup_field(k)]:
			settings.pop(key, None)
		return settings
	for df in settings.meta.fields:
		if is_files_backup_field(df.fieldname):
			settings.set(df.fieldname, None)
	return settings
