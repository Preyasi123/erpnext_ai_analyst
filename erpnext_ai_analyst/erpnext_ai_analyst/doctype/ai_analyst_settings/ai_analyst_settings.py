# Copyright (c) 2026, Spiral Code and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class AIAnalystSettings(Document):
	pass


@frappe.whitelist()
def run_now():
	"""Manual trigger - generate a brief immediately from the Settings form."""
	frappe.only_for("System Manager")
	from erpnext_ai_analyst.analyst.runner import run_daily_brief

	return run_daily_brief(manual=True)
