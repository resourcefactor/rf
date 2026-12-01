app_name = "rf"
app_title = "Rf"
app_publisher = "Resource Factors"
app_description = "RF"
app_email = "it@resourcefactors.com"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "rf",
# 		"logo": "/assets/rf/logo.png",
# 		"title": "Rf",
# 		"route": "/rf",
# 		"has_permission": "rf.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# Bundles get a content-hashed URL on every build, so browsers never keep a stale copy.
app_include_css = ["whitelabel_app.bundle.css", "environment_bar.bundle.css"]
app_include_js = "rf.bundle.js"

# include js, css files in header of web template
web_include_css = "/assets/rf/css/whitelabel_web.css"
web_include_js = ["/assets/rf/js/whitelabel_web.js"]

# Fallback RF branding for login/splash pages (overridden per-site via Whitelabel Setting)
website_context = {
	"favicon": "/assets/rf/images/rf_ico.ico",
	"splash_image": "/assets/rf/images/rf_svg.svg",
}

update_website_context = "rf.api.get_website_context"
boot_session = "rf.api.boot_session"
extend_bootinfo = ["rf.api.extend_bootinfo"]

override_whitelisted_methods = {
	"frappe.utils.change_log.show_update_popup": "rf.api.ignore_update_popup",
	# strips vendor "Documentation" links from doctype meta
	"frappe.desk.form.load.getdoctype": "rf.api.getdoctype",
	# "Take Backup Now" in S3 Backup Settings: database only when "Backup Files" is unticked
	"frappe.integrations.doctype.s3_backup_settings.s3_backup_settings.take_backups_s3": "rf.overrides.s3_backup.take_backups_s3",
	"offsite_backups.offsite_backups.doctype.s3_backup_settings.s3_backup_settings.take_backups_s3": "rf.overrides.s3_backup.take_backups_s3",
}

# White-label settings stored in the DB are re-applied after every migrate, which runs after
# frappe re-syncs help rows, fixtures and onboarding JSON. Renames live in translations/en.csv.
after_migrate = ["rf.whitelabel.apply_whitelabel"]
after_install = "rf.whitelabel.apply_whitelabel"

# include js, css files in header of web template
# web_include_css = "/assets/rf/css/rf.css"
# web_include_js = "/assets/rf/js/rf.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "rf/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {"Company": "public/js/company.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "rf/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "rf.utils.jinja_methods",
# 	"filters": "rf.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "rf.install.before_install"
# after_install = "rf.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "rf.uninstall.before_uninstall"
# after_uninstall = "rf.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "rf.utils.before_app_install"
# after_app_install = "rf.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "rf.utils.before_app_uninstall"
# after_app_uninstall = "rf.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "rf.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
# 	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"Transaction Deletion Record": {
		"before_insert": "rf.api.validate_transaction_deletion_permission",
	},
}

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"rf.tasks.all"
# 	],
# 	"daily": [
# 		"rf.tasks.daily"
# 	],
# 	"hourly": [
# 		"rf.tasks.hourly"
# 	],
# 	"weekly": [
# 		"rf.tasks.weekly"
# 	],
# 	"monthly": [
# 		"rf.tasks.monthly"
# 	],
# }

# Files Backup (RF Settings > Files Backup tab): checks every hour whether today's run is due
# and queues it as its own long job. See rf/files_backup/README.md.
scheduler_events = {
	"hourly_long": [
		"rf.files_backup.run_if_due",
	],
}

# Testing
# -------

# before_tests = "rf.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "rf.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "rf.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["rf.utils.before_request"]
# after_request = ["rf.utils.after_request"]

# Job Events
# ----------
# before_job = ["rf.utils.before_job"]
# S3 backup: with "Backup Files" unticked, build no file archives (files go to rf.files_backup)
before_job = ["rf.overrides.s3_backup.before_job"]
# after_job = ["rf.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"rf.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

