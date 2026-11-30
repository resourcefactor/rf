"""Create or check the files bucket: versioning on, and lifecycle rules that

- never expire current files,
- expire old versions (files deleted or replaced on the site) after N days,
- remove delete markers that have no versions left,
- abort unfinished multipart uploads after 7 days (iDrive e2 accepts the request but drops this part;
  the check below reports that).

A bucket that has a rule expiring *current* files (like the 3-7 day database backup buckets)
is refused, because it would silently delete the files backup.
"""

import hashlib
import json
import re

import boto3
import frappe
from botocore.exceptions import ClientError

from rf.files_backup import bucket_path, endpoint_host

RULE_PREFIX = "rf-backup-"
BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
MARKER = ".rf-backup.json"


def s3_client(doc):
	return boto3.client(
		"s3",
		aws_access_key_id=doc.fb_access_key_id,
		aws_secret_access_key=doc.get_password("fb_secret_access_key"),
		endpoint_url="https://" + endpoint_host(doc),
	)


def our_rules(days: int) -> list[dict]:
	return [
		{
			"ID": RULE_PREFIX + "old-versions",
			"Status": "Enabled",
			"Filter": {"Prefix": ""},
			"NoncurrentVersionExpiration": {"NoncurrentDays": days},
			"AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 7},
		},
		{
			"ID": RULE_PREFIX + "delete-markers",
			"Status": "Enabled",
			"Filter": {"Prefix": ""},
			"Expiration": {"ExpiredObjectDeleteMarker": True},
		},
	]


def describe(rule: dict) -> str:
	parts = [rule.get("ID") or "(no id)", rule.get("Status", "")]
	exp = rule.get("Expiration") or {}
	if exp.get("Days") or exp.get("Date"):
		parts.append(f"current files expire after {exp.get('Days') or exp.get('Date')}")
	if exp.get("ExpiredObjectDeleteMarker"):
		parts.append("clean delete markers")
	ncv = (rule.get("NoncurrentVersionExpiration") or {}).get("NoncurrentDays")
	if ncv:
		parts.append(f"old versions expire after {ncv} d")
	return ", ".join(str(p) for p in parts if p)


def ensure_bucket(doc) -> list[str]:
	"""Create/check doc.fb_bucket. Returns human-readable lines describing what was done."""
	bucket = (doc.fb_bucket or "").strip()
	if not BUCKET_RE.match(bucket):
		frappe.throw("Bucket names are 3-63 characters: lower-case letters, digits, dots and hyphens.")
	days = int(doc.fb_keep_deleted_days or 0)
	if days < 1:
		frappe.throw("Keep Deleted / Old Versions must be at least 1 day.")

	s3 = s3_client(doc)
	notes = []
	try:
		names = {b["Name"] for b in s3.list_buckets().get("Buckets", [])}
	except ClientError as e:
		frappe.throw(f"Could not connect with these credentials: {e}")

	if bucket not in names:
		s3.create_bucket(Bucket=bucket)
		notes.append(f"Created bucket {bucket}.")
	else:
		notes.append(f"Bucket {bucket} exists.")

	try:
		current = s3.get_bucket_lifecycle_configuration(Bucket=bucket).get("Rules", [])
	except ClientError as e:
		if e.response.get("Error", {}).get("Code") != "NoSuchLifecycleConfiguration":
			raise
		current = []
	foreign = [r for r in current if not (r.get("ID") or "").startswith(RULE_PREFIX)]
	dangerous = [
		r
		for r in foreign
		if r.get("Status") == "Enabled"
		and ((r.get("Expiration") or {}).get("Days") or (r.get("Expiration") or {}).get("Date"))
	]
	if dangerous:
		frappe.throw(
			f"Bucket {bucket} has a rule that deletes current files ({describe(dangerous[0])}). "
			"Use a dedicated bucket for files, not the database backup bucket."
		)

	if s3.get_bucket_versioning(Bucket=bucket).get("Status") != "Enabled":
		s3.put_bucket_versioning(Bucket=bucket, VersioningConfiguration={"Status": "Enabled"})
		notes.append("Turned on versioning.")
	else:
		notes.append("Versioning is on.")

	for r in foreign:
		notes.append(f"Replaced older lifecycle rule: {describe(r)}.")
	s3.put_bucket_lifecycle_configuration(Bucket=bucket, LifecycleConfiguration={"Rules": our_rules(days)})
	check = s3.get_bucket_lifecycle_configuration(Bucket=bucket).get("Rules", [])
	notes.append("Lifecycle now: " + "; ".join(describe(r) for r in check) + ".")
	kept = {r.get("ID"): r for r in check}
	old = kept.get(RULE_PREFIX + "old-versions") or {}
	if (old.get("NoncurrentVersionExpiration") or {}).get("NoncurrentDays") != days:
		frappe.throw("The storage did not keep the rule that expires old versions. Not usable.")
	if not old.get("AbortIncompleteMultipartUpload"):
		notes.append(
			"This storage ignores the rule for unfinished uploads; those are not cleaned up automatically."
		)
	if s3.get_bucket_versioning(Bucket=bucket).get("Status") != "Enabled":
		frappe.throw("The storage did not accept versioning, so deleted files could not be kept. Not usable.")
	return notes


# ---------------------------------------------------------------- location marker
#
# <bucket>/<prefix>/.rf-backup.json records which site owns the location and whether (and with which
# keys) it is encrypted. It is written by the first bucket check and read by every run, so a location
# can't be shared by two sites (each sync would delete the other's files) or mixed plain/encrypted.


def marker_key(doc) -> str:
	prefix = (doc.fb_folder_prefix or "").strip("/")
	return f"{prefix}/{MARKER}" if prefix else MARKER


def key_check(doc) -> str | None:
	"""Short fingerprint of the encryption keys (cannot be turned back into the keys)."""
	if not doc.fb_encrypt:
		return None
	password = doc.get_password("fb_crypt_password", raise_exception=False) or ""
	salt = doc.get_password("fb_crypt_salt", raise_exception=False) or ""
	return hashlib.sha256(f"rf-backup\0{password}\0{salt}".encode()).hexdigest()[:16]


def read_marker(s3, doc) -> dict | None:
	try:
		body = s3.get_object(Bucket=doc.fb_bucket, Key=marker_key(doc))["Body"].read()
	except ClientError as e:
		if e.response.get("Error", {}).get("Code") in ("NoSuchKey", "404", "NotFound"):
			return None
		raise
	return json.loads(body)


def marker_problem(marker: dict, doc, site: str) -> str | None:
	where = bucket_path(doc)
	if marker.get("site") != site:
		return (
			f"{where} belongs to site {marker.get('site')}. Two sites must not share a location "
			"(each would delete the other's files): use another bucket or folder prefix."
		)
	if bool(marker.get("encrypted")) != bool(doc.fb_encrypt):
		state = "encrypted" if marker.get("encrypted") else "not encrypted"
		return f"{where} holds files that are {state}; Encrypt Files must match, or use a new location."
	if doc.fb_encrypt and marker.get("key_check") != key_check(doc):
		return f"The encryption keys are not the ones {where} was created with."
	return None


def location_has_files(s3, doc) -> bool:
	prefix = (doc.fb_folder_prefix or "").strip("/")
	listing = s3.list_objects_v2(Bucket=doc.fb_bucket, Prefix=f"{prefix}/" if prefix else "", MaxKeys=5)
	return any(o["Key"] != marker_key(doc) for o in listing.get("Contents", []))


def claim_location(doc, site: str) -> list[str]:
	"""Check (or write) the marker for this site's location. Returns notes; throws on a mismatch."""
	s3 = s3_client(doc)
	marker = read_marker(s3, doc)
	if marker:
		problem = marker_problem(marker, doc, site)
		if problem:
			frappe.throw(problem)
		return [
			f"Location already set up for this site ({'encrypted' if doc.fb_encrypt else 'not encrypted'})."
		]

	notes = []
	if location_has_files(s3, doc):
		if doc.fb_encrypt:
			from rf.files_backup import verify_encrypted_keys

			verify_encrypted_keys(doc)
			notes.append("Existing encrypted files found and the keys can read them.")
		notes.append("Existing files at this location are kept; only changes will be uploaded.")
	marker = {
		"app": "rf",
		"version": 1,
		"site": site,
		"encrypted": bool(doc.fb_encrypt),
		"key_check": key_check(doc),
		"layout": "<location>/public, <location>/private (rclone crypt root = <location> when encrypted)",
		"created": frappe.utils.now_datetime().isoformat(),
	}
	s3.put_object(
		Bucket=doc.fb_bucket,
		Key=marker_key(doc),
		Body=json.dumps(marker, indent=1).encode(),
		ContentType="application/json",
	)
	notes.append(f"Location marked for {site}.")
	return notes
