import frappe
from frappe.installer import update_site_config
from frappe.model.document import Document

import rf.environment
from rf.whitelabel import apply_whitelabel, save_if_changed


class RFSettings(Document):
	def load_from_db(self):
		super().load_from_db()
		# The environment fields belong to this site, not to its database (see rf.environment):
		# always show and save what site_config holds, so a restored backup can't relabel the site.
		config = rf.environment.read_config()
		for field, key in rf.environment.SITE_CONFIG_KEYS.items():
			self.set(field, config.get(key))
		return self

	def validate(self):
		from rf.files_backup.settings import validate as validate_files_backup

		validate_files_backup(self)
		if not self.environment:
			# Bar Text and Bar Color are hidden without an environment; don't keep values the user
			# can no longer see, or they'd silently come back when an environment is picked again.
			self.environment_label = self.environment_color = None

	def on_update(self):
		self.push_logos()
		self.push_update_notifications()
		self.push_environment()
		# App name, help rows, footers, CRM rows and onboarding (also re-run after every migrate).
		apply_whitelabel(self)
		frappe.clear_cache()

	def push_logos(self):
		"""Copy logos that are set into the core settings.

		An empty field leaves Website/Navbar Settings alone, so logos configured there directly are
		never wiped. The site_config keys are owned by this app, so they follow the field exactly.
		"""
		website = frappe.get_single("Website Settings")
		navbar = frappe.get_single("Navbar Settings")
		website_values, navbar_values = {}, {}

		if self.navbar_logo:
			navbar_values["app_logo"] = self.navbar_logo
			website_values["app_logo"] = self.navbar_logo
		if self.splash_page_logo:
			website_values["splash_image"] = self.splash_page_logo
		if self.favicon:
			website_values["favicon"] = self.favicon

		save_if_changed(website, website_values)
		save_if_changed(navbar, navbar_values)

		for key, value in (
			("app_logo_url", self.navbar_logo),
			("login_logo_url", self.login_page_logo),
			("favicon", self.favicon),
		):
			if (frappe.conf.get(key) or None) != (value or None):
				# the string "None" removes the key from site_config
				update_site_config(key, value or "None")

	def push_environment(self):
		"""Write the environment fields to site_config, the only place rf.environment reads them from."""
		config = rf.environment.read_config()
		for field, key in rf.environment.SITE_CONFIG_KEYS.items():
			value = (self.get(field) or "").strip() or None
			if (config.get(key) or None) != value:
				# the string "None" removes the key from site_config
				update_site_config(key, value or "None")

	def push_update_notifications(self):
		"""An explicit save follows the checkbox both ways; migrate only ever turns them off."""
		value = 1 if self.disable_new_update_popup else 0
		save_if_changed(
			frappe.get_single("System Settings"),
			{"disable_system_update_notification": value, "disable_change_log_notification": value},
		)
