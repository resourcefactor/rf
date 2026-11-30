"""Buttons of the Files Backup tab (System Manager only)."""

import secrets

import frappe
from frappe.utils import flt

from rf.files_backup import JOB_ID, get_settings


@frappe.whitelist()
def copy_s3_credentials():
	frappe.only_for("System Manager")
	if not frappe.db.exists("DocType", "S3 Backup Settings"):
		frappe.throw("S3 Backup Settings is not installed on this site.")
	s3 = frappe.get_single("S3 Backup Settings")
	secret = s3.get_password("secret_access_key", raise_exception=False)
	if not (s3.access_key_id and secret):
		frappe.throw("S3 Backup Settings has no access key / secret.")
	doc = get_settings()
	doc.fb_endpoint_url = s3.endpoint_url
	doc.fb_access_key_id = s3.access_key_id
	doc.fb_secret_access_key = secret
	if not doc.fb_bucket and s3.bucket:
		doc.fb_bucket = f"{s3.bucket}-files"
	doc.save()
	return f"Copied endpoint and key from S3 Backup Settings. Bucket: {doc.fb_bucket}"


@frappe.whitelist()
def generate_encryption_keys():
	frappe.only_for("System Manager")
	doc = get_settings()
	if doc.get_password("fb_crypt_password", raise_exception=False):
		frappe.throw(
			"Encryption keys are already set. New keys would make the existing encrypted backup "
			"unreadable. To start over, clear both key fields and use a new bucket or folder prefix."
		)
	password, salt = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
	doc.fb_encrypt = 1
	doc.fb_crypt_password = password
	doc.fb_crypt_salt = salt
	doc.save()
	return {"password": password, "salt": salt}


@frappe.whitelist()
def check_bucket():
	frappe.only_for("System Manager")
	from rf.files_backup.bucket import claim_location, ensure_bucket

	doc = get_settings()
	notes = ensure_bucket(doc)
	notes += claim_location(doc, frappe.local.site)
	frappe.db.set_single_value(doc.doctype, "fb_bucket_ready", 1, update_modified=False)
	return notes


@frappe.whitelist()
def run_now():
	frappe.only_for("System Manager")
	doc = get_settings()
	if not doc.fb_bucket_ready:
		frappe.throw("Click Files Backup > Create / Check Bucket first.")
	max_hours = flt(doc.fb_max_hours) or 5
	frappe.enqueue(
		"rf.files_backup.run_backup",
		queue="long",
		timeout=int(max_hours * 3600) + 1800,
		job_id=JOB_ID,
		deduplicate=True,
		trigger="button",
	)
	return "Queued. Reload this page later to see the result under Files Backup > Last Run."
