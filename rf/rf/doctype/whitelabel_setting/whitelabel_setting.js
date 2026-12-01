// Copyright (c) 2021, Bhavesh Maheshwari and contributors
// For license information, please see license.txt

frappe.ui.form.on('Whitelabel Setting', {
	refresh: function(frm) {
		rf_files_backup_buttons(frm);
	},
	after_save: function(frm) {
		frappe.ui.toolbar.clear_cache();
	}
});

// Files Backup tab: the same buttons exist in RF Settings on version-16.
function rf_files_backup_buttons(frm) {
	// site not migrated since the Files Backup tab was added
	if (!frm.fields_dict.fb_enabled) return;
	const group = __("Files Backup");
	const call = (method, after) =>
		frm
			.save()
			.then(() => frappe.call({ method: `rf.files_backup.api.${method}`, freeze: true }))
			.then((r) => {
				after(r.message);
				frm.reload_doc();
			});

	frm.add_custom_button(
		__("Copy from S3 Backup Settings"),
		() => call("copy_s3_credentials", (msg) => frappe.show_alert({ message: msg, indicator: "green" })),
		group
	);

	frm.add_custom_button(
		__("Create / Check Bucket"),
		() =>
			call("check_bucket", (notes) =>
				frappe.msgprint({
					title: __("Files Backup Bucket"),
					indicator: "green",
					message: (notes || []).map((n) => frappe.utils.escape_html(n)).join("<br>"),
				})
			),
		group
	);

	if (!frm.doc.fb_encrypt) {
		frm.add_custom_button(
			__("Generate Encryption Keys"),
			() =>
				frappe.confirm(__("Turn on encryption with new random keys? You must save both values in Vault."), () =>
					call("generate_encryption_keys", (keys) =>
						frappe.msgprint({
							title: __("Save these in Vault now"),
							indicator: "orange",
							message:
								__("They are shown once. Without them the files cannot be restored.") +
								"<br><br><b>password</b>: <code>" +
								frappe.utils.escape_html(keys.password) +
								"</code><br><b>password2 (salt)</b>: <code>" +
								frappe.utils.escape_html(keys.salt) +
								"</code><br><br>" +
								__("rclone crypt, filename_encryption = standard, directory_name_encryption = true"),
						})
					)
				),
			group
		);
	}

	if (frm.doc.fb_bucket_ready) {
		frm.add_custom_button(
			__("Run Now"),
			() => call("run_now", (msg) => frappe.show_alert({ message: msg, indicator: "blue" })),
			group
		);
	}
}
