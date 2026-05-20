# Copyright (c) 2026, Spiral Code and contributors
# For license information, please see license.txt
"""Daily brief orchestrator.

Called from the Frappe scheduler (`scheduler_events.daily` in hooks.py)
or manually from the AI Analyst Settings form via the "Run Now" button.
"""

import json
import traceback

import frappe
from frappe.utils import now, today

from erpnext_ai_analyst.analyst import llm_client, metrics


def run_daily_brief(manual: bool = False) -> dict:
	"""Compute metrics, ask the model, store a report, optionally email."""
	settings = frappe.get_single("AI Analyst Settings")

	if not manual and not settings.enabled:
		return {"skipped": "AI Analyst Settings is disabled."}

	api_key = settings.get_password("api_key", raise_exception=False)
	if not api_key:
		frappe.throw("Set the Google Gemini API key in AI Analyst Settings before running.")

	report = frappe.new_doc("AI Analyst Report")
	report.report_date = today()
	report.period = "Manual" if manual else "Daily"
	report.status = "Pending"
	report.model_used = settings.model
	report.insert(ignore_permissions=True)
	frappe.db.commit()  # so the partial row is visible if the API call hangs

	try:
		data = metrics.collect(settings)
		report.metrics_json = json.dumps(data, default=str, indent=2)
		report.save(ignore_permissions=True)

		result = llm_client.generate_brief(api_key, settings.model, data)

		report.narrative = result["narrative"]
		report.input_tokens = result["input_tokens"]
		report.output_tokens = result["output_tokens"]
		report.cache_read_tokens = result["cache_read_input_tokens"]
		report.cache_creation_tokens = result["cache_creation_input_tokens"]
		report.status = "Completed"
		report.save(ignore_permissions=True)

		_update_settings_pointer(settings, report.name, "Completed")
		_email_report(settings, report)

		return {"report": report.name, "status": "Completed"}

	except Exception as exc:
		report.error_log = traceback.format_exc()
		report.status = "Failed"
		report.save(ignore_permissions=True)
		_update_settings_pointer(settings, report.name, f"Failed: {exc}")
		frappe.db.commit()
		# Re-raise so the scheduler logs it, but the row is saved.
		raise


def _update_settings_pointer(settings, report_name, status):
	frappe.db.set_value(
		"AI Analyst Settings",
		settings.name,
		{
			"last_run_at": now(),
			"last_run_status": status[:140],
			"last_report": report_name,
		},
	)


def _email_report(settings, report):
	emails = (settings.recipient_emails or "").strip()
	if not emails or not report.narrative:
		return
	recipients = [e.strip() for e in emails.replace("\n", ",").split(",") if e.strip()]
	if not recipients:
		return

	body = (
		f"<p>{frappe.utils.escape_html(report.narrative).replace(chr(10), '<br>')}</p>"
		f'<p><a href="{frappe.utils.get_url()}/app/ai-analyst-report/{report.name}">'
		f"View full report ({report.name})</a></p>"
	)
	frappe.sendmail(
		recipients=recipients,
		subject=f"AI Business Brief - {report.report_date}",
		message=body,
		reference_doctype="AI Analyst Report",
		reference_name=report.name,
		now=False,
	)
