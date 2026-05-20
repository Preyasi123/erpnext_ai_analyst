// Copyright (c) 2026, Spiral Code and contributors
// For license information, please see license.txt

frappe.ui.form.on("AI Analyst Settings", {
	refresh(frm) {
		frm.add_custom_button(__("Run Now"), () => {
			frappe.confirm(
				__("Generate a brief right now using the current settings?"),
				() => {
					frappe.dom.freeze(__("Generating brief..."));
					frappe
						.call({
							method: "erpnext_ai_analyst.erpnext_ai_analyst.doctype.ai_analyst_settings.ai_analyst_settings.run_now",
						})
						.then((r) => {
							frappe.dom.unfreeze();
							const name = r && r.message && r.message.report;
							if (name) {
								frappe.show_alert(
									{
										message: __("Report {0} created", [name]),
										indicator: "green",
									},
									7
								);
								frappe.set_route("Form", "AI Analyst Report", name);
							} else {
								frm.reload_doc();
							}
						})
						.catch(() => frappe.dom.unfreeze());
				}
			);
		}).addClass("btn-primary");
	},
});
