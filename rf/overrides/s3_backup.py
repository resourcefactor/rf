"""Make Frappe's S3 backup really skip the file archives when "Backup Files" is unticked.

`backup_to_s3()` (frappe v15 `frappe/integrations/doctype/s3_backup_settings/s3_backup_settings.py`,
v16 `offsite_backups` app) always calls `new_backup(ignore_files=False)` when it makes a new backup, so
the public and private file tars are built on every run and only their upload is skipped. On sites with
tens of GB of attachments that takes longer than the job timeout. Files are backed up by
rf.files_backup instead.

Applied in the two ways the S3 backup runs, and only for the duration of `backup_to_s3()`:
- scheduled backups and `take_backup()` run as background jobs: the `before_job` hook;
- the "Take Backup Now" button calls `take_backups_s3` directly in the web request:
  `override_whitelisted_methods` sends that call to `take_backups_s3()` below.
If a Frappe update changes `backup_to_s3()`, nothing is patched and Frappe's own behaviour applies.
"""

import functools
import importlib

import frappe
from frappe.utils import cint

S3_MODULES = (
	"frappe.integrations.doctype.s3_backup_settings.s3_backup_settings",  # v15
	"offsite_backups.offsite_backups.doctype.s3_backup_settings.s3_backup_settings",  # v16
)


def before_job(method=None, kwargs=None, **_):
	# scheduled jobs run as run_scheduled_job(job_type="<module>.take_backups_daily")
	job = f"{method or ''} {(kwargs or {}).get('job_type') or ''}"
	if "s3_backup_settings" not in job:
		return
	for name in S3_MODULES:
		if name in job:
			apply(name)


@frappe.whitelist()
def take_backups_s3(retry_count=0):
	"""The "Take Backup Now" button of S3 Backup Settings (runs in the web request, not as a job)."""
	frappe.only_for("System Manager")
	for name in S3_MODULES:
		module = apply(name)
		if module:
			return module.take_backups_s3(retry_count=retry_count)
	frappe.throw("S3 Backup Settings is not installed.")


def apply(module_name: str):
	"""Wrap module.backup_to_s3 once. Returns the module, or None if it is not installed."""
	try:
		module = importlib.import_module(module_name)
	except ImportError:
		return None
	original = getattr(module, "backup_to_s3", None)
	if original is None or getattr(original, "_rf_db_only", False):
		return module

	@functools.wraps(original)
	def backup_to_s3(*args, **kwargs):
		if cint(frappe.db.get_single_value("S3 Backup Settings", "backup_files")):
			return original(*args, **kwargs)
		with files_left_out():
			return original(*args, **kwargs)

	backup_to_s3._rf_db_only = True
	module.backup_to_s3 = backup_to_s3
	return module


class files_left_out:
	"""Within the block, frappe.utils.backups.new_backup() always gets ignore_files=True."""

	def __enter__(self):
		from frappe.utils import backups

		self.backups = backups
		self.original = original = backups.new_backup

		@functools.wraps(original)
		def new_backup(*args, **kwargs):
			if args:
				args = (True, *args[1:])
			else:
				kwargs["ignore_files"] = True
			return original(*args, **kwargs)

		backups.new_backup = new_backup

	def __exit__(self, *exc):
		self.backups.new_backup = self.original
		return False
