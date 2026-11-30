import frappe

from rf.files_backup import settings_doctype
from rf.files_backup.settings import DEFAULTS


def execute():
	"""Fill the defaults of the new Files Backup tab on sites whose settings record already exists."""
	doctype = settings_doctype()
	frappe.reload_doc("rf", "doctype", frappe.scrub(doctype))
	current = frappe.db.get_singles_dict(doctype)
	for field, value in DEFAULTS.items():
		if current.get(field) in (None, ""):
			frappe.db.set_single_value(doctype, field, value, update_modified=False)
