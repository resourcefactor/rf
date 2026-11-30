import frappe

from rf.environment import get_environment


def boot_session(bootinfo):
	"""Attach RF Settings to bootinfo so the desk JS can read branding config without an extra API call."""
	if frappe.session["user"] != "Guest":
		settings = frappe.get_doc("RF Settings", "RF Settings").as_dict()
		# don't ship the allowed-users list to every browser session
		settings.pop("transaction_deletion_users", None)
		# nor the Files Backup settings (bucket, key id, status)
		from rf.files_backup.settings import strip_from_boot

		strip_from_boot(settings)
		bootinfo.rf_settings = settings
		bootinfo.rf_can_delete_company_transactions = can_delete_company_transactions()


def extend_bootinfo(bootinfo):
	"""Runs after full bootinfo is assembled.

	Help rows are not filtered here: v16 sessions.py re-reads `navbar_settings` after this hook,
	so they are hidden on the Navbar Settings rows themselves (see rf.whitelabel).
	"""
	if frappe.session["user"] == "Guest":
		return

	# Here rather than in boot_session: that hook's output is cached in Redis per user, this one
	# runs on every desk load, so a changed environment can't get stuck in a cached boot.
	bootinfo.rf_environment = get_environment()
	_filter_notes_by_company(bootinfo)


def _filter_notes_by_company(bootinfo):
	if not bootinfo.get("notes"):
		return
	# The doctype is not part of this app on v16 (rfdemo has an orphan table, no DocType). Without
	# it the get_all below raises DoesNotExistError and breaks the desk boot for every user.
	if not frappe.db.exists("DocType", "Note Restrict Company"):
		return

	user = frappe.session.user
	user_companies = frappe.db.get_all(
		"User Permission",
		filters={"user": user, "allow": "Company"},
		pluck="for_value",
	)

	filtered = []
	for note in bootinfo.notes:
		companies = frappe.db.get_all(
			"Note Restrict Company",
			filters={"parent": note.name},
			pluck="company",
		)
		if not companies:
			filtered.append(note)
		elif any(c in user_companies for c in companies):
			filtered.append(note)

	bootinfo.notes = filtered


def get_website_context(context):
	"""Override the login page logo for guest users if login_page_logo is configured."""
	if frappe.session.user != "Guest":
		return context
	login_logo_url = frappe.conf.get("login_logo_url")
	if login_logo_url:
		context["app_logo_url"] = login_logo_url
	return context


@frappe.whitelist(allow_guest=True)
def get_login_logo_url():
	"""Return login logo URL from site config (used by whitelabel_web.js on the login page)."""
	login_logo_url = frappe.conf.get("login_logo_url")
	return {"login_logo_url": login_logo_url if login_logo_url else None}


@frappe.whitelist()
def getdoctype(doctype: str, with_parent: int | bool = False):
	"""Override of frappe.desk.form.load.getdoctype that drops vendor documentation links.

	Clearing DocType `documentation` and DocField `documentation_url` removes the "Documentation"
	items from form, list and kanban menus and the field-level "View Documentation" links, for
	every doctype including ones added later. The dicts come from `as_dict()`, so cached meta is
	untouched.
	"""
	from frappe.desk.form.load import getdoctype as frappe_getdoctype

	frappe_getdoctype(doctype, with_parent=with_parent)

	if not frappe.db.get_single_value("RF Settings", "hide_help_menu"):
		return

	for doc in frappe.response.get("docs") or []:
		if not isinstance(doc, dict) or doc.get("doctype") != "DocType":
			continue
		doc.pop("documentation", None)
		for field in doc.get("fields") or []:
			if isinstance(field, dict):
				field.pop("documentation_url", None)


@frappe.whitelist()
def ignore_update_popup():
	if not frappe.db.get_single_value("RF Settings", "disable_new_update_popup"):
		from frappe.utils.change_log import show_update_popup

		show_update_popup()


def can_delete_company_transactions(user=None):
	"""Administrator, plus any user listed in RF Settings > Users Allowed to Delete Transactions."""
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	return bool(
		frappe.db.exists(
			"RF Transaction Deletion User", {"parent": "RF Settings", "parenttype": "RF Settings", "user": user}
		)
	)


def validate_transaction_deletion_permission(doc, method=None):
	"""before_insert on Transaction Deletion Record; covers the Company button and direct creation."""
	if not can_delete_company_transactions():
		frappe.throw(
			frappe._("Only Administrator or users allowed in RF Settings can delete company transactions."),
			frappe.PermissionError,
		)
