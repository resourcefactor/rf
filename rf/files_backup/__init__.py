"""Incremental offsite copy of a site's public and private files with rclone.

Each run mirrors sites/<site>/public/files and sites/<site>/private/files to
<bucket>/<prefix>/public and <bucket>/<prefix>/private ("rclone sync"). Only new or changed
files are uploaded. Files deleted on the site are deleted in the bucket too, but the bucket is
versioned (see bucket.py), so those copies stay restorable for "Keep Deleted / Old Versions" days.

rclone gets its configuration through RCLONE_CONFIG_* environment variables, so the S3 secret
and the encryption keys are never written to disk.
"""

import fcntl
import json
import os
import shutil
import subprocess
from contextlib import contextmanager

import frappe
from frappe.utils import cint, flt, get_bench_path, get_datetime, now_datetime

S3_REMOTE = "RFBACKUPS3"
CRYPT_REMOTE = "RFBACKUPCRYPT"
KINDS = ("public", "private")
JOB_ID = "rf_files_backup"

# rclone exit codes (https://rclone.org/docs/#exit-code)
RC_OK = 0
RC_DURATION_EXCEEDED = 10


def settings_doctype() -> str:
	"""The settings live in a tab of the app's settings DocType: RF Settings on v16, Whitelabel Setting on v15."""
	return "RF Settings" if frappe.db.exists("DocType", "RF Settings") else "Whitelabel Setting"


def get_settings():
	return frappe.get_single(settings_doctype())


class Busy(Exception):
	"""Another run holds the lock."""


def log_dir() -> str:
	path = os.path.expanduser("~/logs/rf-files-backup")
	os.makedirs(path, exist_ok=True)
	return path


# ---------------------------------------------------------------- scheduler entry points


def run_if_due():
	"""hourly_long: queue today's run once the configured hour has passed."""
	s = frappe.db.get_singles_dict(settings_doctype())
	if not cint(s.get("fb_enabled")) or not cint(s.get("fb_bucket_ready")):
		return
	now = now_datetime()
	if now.hour < cint(s.get("fb_run_hour")):
		return
	last = s.get("fb_last_start")
	if last and get_datetime(last).date() == now.date():
		return
	max_hours = flt(s.get("fb_max_hours")) or 5
	frappe.enqueue(
		"rf.files_backup.run_backup",
		queue="long",
		timeout=int(max_hours * 3600) + 1800,
		job_id=JOB_ID,
		deduplicate=True,
		trigger="scheduler",
	)


# ---------------------------------------------------------------- the run


def run_backup(
	trigger: str = "scheduler",
	ignore_bench_lock: bool = False,
	max_hours: float | None = None,
	dry_run: bool = False,
	echo=None,
) -> dict:
	"""Run one backup of this site's files. Returns a result dict.

	trigger: "scheduler", "button" or "cli". max_hours None = use the setting, 0 = no limit.
	echo: optional callable(str) for progress lines (CLI).
	"""
	doc = get_settings()
	if trigger == "scheduler" and not doc.fb_enabled:
		return {"status": "Skipped", "reason": "disabled"}
	if not doc.fb_bucket_ready:
		frappe.throw("Files Backup: click Create / Check Bucket before the first run.")

	site = frappe.local.site
	try:
		with _lock(
			frappe.get_site_path("locks", "rf_files_backup.lock"),
			"this site's files backup is already running",
		):
			if ignore_bench_lock:
				return _run(doc, site, trigger, max_hours, dry_run, echo)
			bench_lock = os.path.join(get_bench_path(), "config", "rf_files_backup.lock")
			with _lock(bench_lock, "another site's files backup is running on this bench"):
				return _run(doc, site, trigger, max_hours, dry_run, echo)
	except Busy as e:
		# Not recorded as an attempt, so the hourly check queues it again next hour.
		_say(echo, f"skipped: {e}")
		return {"status": "Skipped", "reason": str(e)}


def _run(doc, site, trigger, max_hours, dry_run, echo) -> dict:
	rclone = find_rclone(doc)
	env = rclone_env(doc, rclone)
	hours = flt(doc.fb_max_hours) if max_hours is None else flt(max_hours)
	logfile = os.path.join(log_dir(), f"{site}.log")

	start = now_datetime()
	if not dry_run:
		_set_status(fb_last_status="Running", fb_last_start=start, fb_last_end=None, fb_last_error=None)
	_log(logfile, f"start trigger={trigger} dry_run={int(dry_run)} max_hours={hours}")

	totals = {"uploaded": 0, "deleted": 0, "bytes": 0, "errors": 0}
	problems, partial = [], False
	location_problem = _check_marker(doc, site)
	if location_problem:
		problems.append(location_problem)
	for kind in KINDS if not location_problem else ():
		if not cint(doc.get(f"fb_{kind}") if doc.get(f"fb_{kind}") is not None else 1):
			continue
		src = os.path.abspath(frappe.get_site_path(kind, "files"))
		if not os.path.isdir(src):
			problems.append(f"{kind}: folder missing ({src})")
			continue
		dest = destination(doc, kind)
		_say(echo, f"{kind}: syncing {src} -> {dest.split(':', 1)[0]}:...")
		res = _sync(rclone, env, src, dest, doc, hours, dry_run, logfile)
		for k in totals:
			totals[k] += res[k]
		if res["rc"] == RC_DURATION_EXCEEDED:
			partial = True
			problems.append(f"{kind}: stopped at the {round(hours * 60)} min limit, continues next run")
		elif res["rc"] != RC_OK:
			msg = f"{kind}: rclone exit {res['rc']}: {res['error']}"
			limit = cint(doc.fb_max_delete)
			if "failed to delete" in res["error"] and res["deleted"] >= limit:
				msg = (
					f"{kind}: more files would be deleted from the bucket than Max Deletions per Run "
					f"({limit}); stopped after {res['deleted']}. Check the site's files folder, then raise "
					f"the limit if the deletions are expected. ({msg})"
				)
			problems.append(msg)
		_say(
			echo,
			f"{kind}: rc={res['rc']} uploaded={res['uploaded']} deleted={res['deleted']} bytes={res['bytes']}",
		)

	hard_fail = [p for p in problems if "continues next run" not in p]
	status = "Failed" if hard_fail else ("Partial" if partial else "Success")
	if dry_run:
		status = f"Dry run: {status}"
	end = now_datetime()
	result = {"status": status, **totals, "problems": problems, "start": str(start), "end": str(end)}
	_log(logfile, f"finished status={status} {json.dumps(totals)} problems={problems}")

	if not dry_run:
		values = {
			"fb_last_status": status,
			"fb_last_end": end,
			"fb_last_uploaded": totals["uploaded"],
			"fb_last_deleted": totals["deleted"],
			"fb_last_bytes": _human(totals["bytes"]),
			"fb_last_error": "\n".join(problems)[:2000] or None,
		}
		if status == "Success":
			values["fb_last_success"] = end
		_set_status(**values)
		_write_status_file(site, result)
		if status == "Failed":
			_report_failure(doc, site, result)
	return result


def _sync(rclone, env, src, dest, doc, hours, dry_run, logfile) -> dict:
	cmd = [
		rclone,
		"sync",
		src,
		dest,
		"--fast-list",
		"--update",
		"--use-server-modtime",
		"--transfers",
		str(cint(doc.fb_transfers) or 16),
		"--checkers",
		"16",
		"--max-delete",
		str(cint(doc.fb_max_delete)),
		"--use-json-log",
		"--log-level",
		"NOTICE",
		"--stats",
		"10m",
		"--stats-log-level",
		"NOTICE",
		"--log-file",
		logfile,
	]
	if hours:
		cmd += ["--max-duration", f"{int(hours * 3600)}s", "--cutoff-mode", "soft"]
	if doc.fb_bandwidth_limit:
		cmd += ["--bwlimit", doc.fb_bandwidth_limit]
	if dry_run:
		cmd.append("--dry-run")
	prefix = []
	if shutil.which("nice"):
		prefix += ["nice", "-n", "10"]
	if shutil.which("ionice"):
		prefix += ["ionice", "-c3"]

	offset = os.path.getsize(logfile) if os.path.exists(logfile) else 0
	timeout = int(hours * 3600) + 1200 if hours else None
	try:
		proc = subprocess.run(prefix + cmd, env=env, capture_output=True, text=True, timeout=timeout)
		rc, stderr = proc.returncode, (proc.stderr or "").strip()
	except subprocess.TimeoutExpired:
		rc, stderr = -1, f"killed after {timeout} s"
	stats, last_error = _read_log(logfile, offset)
	return {
		"rc": rc,
		"uploaded": cint(stats.get("transfers")),
		"deleted": cint(stats.get("deletes")),
		"bytes": cint(stats.get("bytes")),
		"errors": cint(stats.get("errors")),
		"error": (stats.get("lastError") or last_error or stderr or "")[-500:],
	}


def _read_log(logfile, offset):
	"""Return (last stats object, last error message) written to the log after offset."""
	stats, last_error = {}, ""
	try:
		with open(logfile, encoding="utf-8", errors="replace") as f:
			f.seek(offset)
			for line in f:
				line = line.strip()
				if not line.startswith("{"):
					continue
				try:
					entry = json.loads(line)
				except ValueError:
					continue
				if isinstance(entry.get("stats"), dict):
					stats = entry["stats"]
				if entry.get("level") in ("error", "critical"):
					last_error = entry.get("msg", "")
	except OSError:
		pass
	return stats, last_error


# ---------------------------------------------------------------- rclone configuration


def find_rclone(doc) -> str:
	candidates = [
		doc.fb_rclone_path,
		shutil.which("rclone"),
		os.path.expanduser("~/bin/rclone"),
		"/usr/local/bin/rclone",
		"/usr/bin/rclone",
	]
	for path in candidates:
		if path and os.path.isfile(path) and os.access(path, os.X_OK):
			return path
	frappe.throw(
		"rclone not found. Install it (single binary, e.g. ~/bin/rclone) or set rclone Path in the Files Backup tab."
	)


def _obscure(rclone: str, value: str) -> str:
	proc = subprocess.run(
		[rclone, "obscure", "-"], input=value, capture_output=True, text=True, timeout=30, check=True
	)
	return proc.stdout.strip()


def bucket_path(doc) -> str:
	prefix = (doc.fb_folder_prefix or "").strip("/")
	return f"{doc.fb_bucket}/{prefix}" if prefix else doc.fb_bucket


def destination(doc, kind: str) -> str:
	if doc.fb_encrypt:
		return f"{CRYPT_REMOTE}:{kind}"
	return f"{S3_REMOTE}:{bucket_path(doc)}/{kind}"


def endpoint_host(doc) -> str:
	return (doc.fb_endpoint_url or "").strip().removeprefix("https://").removeprefix("http://").rstrip("/")


def rclone_env(doc, rclone: str) -> dict:
	env = {k: v for k, v in os.environ.items() if not k.startswith("RCLONE_")}
	s3 = f"RCLONE_CONFIG_{S3_REMOTE}_"
	env.update(
		{
			s3 + "TYPE": "s3",
			s3 + "PROVIDER": doc.fb_provider or "IDrive",
			s3 + "ACCESS_KEY_ID": doc.fb_access_key_id,
			s3 + "SECRET_ACCESS_KEY": doc.get_password("fb_secret_access_key"),
			s3 + "ENDPOINT": endpoint_host(doc),
			s3 + "NO_CHECK_BUCKET": "true",
		}
	)
	if doc.fb_encrypt:
		crypt = f"RCLONE_CONFIG_{CRYPT_REMOTE}_"
		password = doc.get_password("fb_crypt_password", raise_exception=False)
		if not password:
			frappe.throw("Encrypt Files is on but there is no Encryption Password.")
		env.update(
			{
				crypt + "TYPE": "crypt",
				crypt + "REMOTE": f"{S3_REMOTE}:{bucket_path(doc)}",
				crypt + "FILENAME_ENCRYPTION": "standard",
				crypt + "DIRECTORY_NAME_ENCRYPTION": "true",
				crypt + "PASSWORD": _obscure(rclone, password),
			}
		)
		salt = doc.get_password("fb_crypt_salt", raise_exception=False)
		if salt:
			env[crypt + "PASSWORD2"] = _obscure(rclone, salt)
	return env


# ---------------------------------------------------------------- restore


def restore(target: str, kind: str = "both", include: str | None = None, at: str | None = None, echo=None):
	"""Download files from the bucket into target (a new or empty folder, never the live site folder).

	at: restore the files as they were at that moment (rclone --s3-version-at, e.g. "2026-11-20 10:00:00"
	in the server's local time, or "3d" for three days ago). That brings back files deleted or replaced
	since then, within "Keep Deleted / Old Versions" days.
	"""
	doc = get_settings()
	target = os.path.abspath(target)
	for k in KINDS:
		live = os.path.abspath(frappe.get_site_path(k, "files"))
		if target == live or target.startswith(live + os.sep) or live.startswith(target + os.sep):
			frappe.throw(f"Restore into a separate folder, not into the site's files ({live}).")
	if os.path.isdir(target) and os.listdir(target):
		frappe.throw(f"{target} is not empty.")
	rclone = find_rclone(doc)
	env = rclone_env(doc, rclone)
	results = {}
	for k in KINDS if kind == "both" else (kind,):
		dest = os.path.join(target, k)
		cmd = [rclone, "copy", destination(doc, k), dest, "--fast-list", "--transfers", "16"]
		if include:
			cmd += ["--include", include]
		if at:
			cmd += ["--s3-version-at", at]
		cmd += ["--stats", "1m", "--stats-one-line", "-v"] if echo else []
		_say(echo, f"{k}: restoring into {dest}")
		proc = subprocess.run(cmd, env=env, capture_output=not echo, text=True)
		results[k] = proc.returncode
	return results


# ---------------------------------------------------------------- helpers


@contextmanager
def _lock(path: str, busy_message: str):
	"""Non-blocking exclusive lock; raises Busy if another process holds it. Released if the process dies."""
	os.makedirs(os.path.dirname(path), exist_ok=True)
	with open(path, "a+") as f:
		try:
			fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
		except BlockingIOError:
			raise Busy(busy_message)
		try:
			yield
		finally:
			fcntl.flock(f, fcntl.LOCK_UN)


def _check_marker(doc, site: str) -> str | None:
	"""Before syncing: the location's marker must exist and match this site and its encryption settings."""
	from rf.files_backup.bucket import marker_problem, read_marker, s3_client

	try:
		marker = read_marker(s3_client(doc), doc)
	except Exception as e:
		code = getattr(e, "response", {}).get("Error", {}).get("Code", type(e).__name__)
		return (
			f"S3 check failed for bucket {doc.fb_bucket}: {code} (wrong key or secret, or the bucket is gone)"
		)
	if not marker:
		return f"No {bucket_path(doc)}/.rf-backup.json marker: click Create / Check Bucket."
	return marker_problem(marker, doc, site)


def verify_encrypted_keys(doc):
	"""Throw unless the encryption keys can decrypt the top-level folder names at the location."""
	rclone = find_rclone(doc)
	proc = subprocess.run(
		[rclone, "lsf", f"{CRYPT_REMOTE}:", "--max-depth", "1", "--dirs-only"],
		env=rclone_env(doc, rclone),
		capture_output=True,
		text=True,
		timeout=600,
	)
	names = {n.strip("/") for n in proc.stdout.split()}
	if proc.returncode != 0 or not names & set(KINDS):
		frappe.throw(
			"The encryption keys cannot read the existing files at this location "
			"(no public/ or private/ folder after decryption). Check both keys."
		)


def _set_status(**values):
	doctype = settings_doctype()
	for field, value in values.items():
		frappe.db.set_single_value(doctype, field, value, update_modified=False)
	frappe.db.commit()


def _write_status_file(site: str, result: dict):
	path = os.path.join(log_dir(), f"{site}.status")
	line = (
		f"{result['end'][:19]} status={result['status']} uploaded={result['uploaded']} "
		f"deleted={result['deleted']} bytes={result['bytes']}"
	)
	if result["problems"]:
		line += " problems=" + json.dumps(result["problems"])
	with open(path, "w") as f:
		f.write(line + "\n")


def _report_failure(doc, site: str, result: dict):
	message = "\n".join(result["problems"]) or "unknown error"
	frappe.log_error(title=f"RF Files Backup failed on {site}", message=message)
	if doc.fb_notify_email:
		try:
			frappe.sendmail(
				recipients=[doc.fb_notify_email],
				subject=f"[RF Backup] Files backup FAILED on {site}",
				message=f"<p>The files backup of {site} failed at {result['end'][:19]}.</p><pre>"
				+ frappe.utils.escape_html(message)
				+ "</pre><p>See the Files Backup tab of the RF settings and ~/logs/rf-files-backup/ on the server.</p>",
				now=False,
			)
		except Exception:
			frappe.log_error(title="RF Files Backup: failure email could not be queued")


def _log(logfile: str, msg: str):
	entry = {"time": now_datetime().isoformat(), "level": "notice", "source": "rf.files_backup", "msg": msg}
	with open(logfile, "a") as f:
		f.write(json.dumps(entry) + "\n")


def _say(echo, msg):
	if echo:
		echo(msg)


def _human(n: int) -> str:
	size = float(n)
	for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
		if size < 1024 or unit == "TiB":
			return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
		size /= 1024
