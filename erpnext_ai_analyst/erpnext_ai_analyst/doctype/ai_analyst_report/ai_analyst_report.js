// Copyright (c) 2026, Spiral Code and contributors
// For license information, please see license.txt

frappe.ui.form.on("AI Analyst Report", {
	refresh(frm) {
		if (frm.doc.narrative) {
			const safe = frappe.utils.escape_html(frm.doc.narrative).replace(/\n/g, "<br>");
			frm.dashboard.add_section(`<div class="aia-brief">${safe}</div>`, __("Brief"));
		}
	},
});
