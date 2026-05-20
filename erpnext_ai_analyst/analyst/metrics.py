# Copyright (c) 2026, Spiral Code and contributors
# For license information, please see license.txt
"""Pure-SQL business metric collectors.

These functions compute the numbers Claude later narrates. The AI never
touches the database directly - everything here returns plain Python dicts.
Each collector is defensive: if the relevant ERPNext doctype is missing
or the table is empty, it returns an empty result rather than raising.
"""

import frappe
from frappe.utils import add_days, flt, today


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _has(doctype):
	return frappe.db.table_exists(doctype)


def _scalar(sql, values=None, default=0):
	row = frappe.db.sql(sql, values or {}, as_dict=False)
	if not row or row[0][0] is None:
		return default
	return row[0][0]


# ---------------------------------------------------------------------------
# Sales
# ---------------------------------------------------------------------------
def sales_metrics():
	if not _has("Sales Invoice"):
		return {"available": False}

	today_str = today()
	week_ago = add_days(today_str, -7)
	month_ago = add_days(today_str, -30)

	sales_today = _scalar(
		"""SELECT COALESCE(SUM(grand_total), 0)
		   FROM `tabSales Invoice`
		   WHERE docstatus = 1 AND posting_date = %(d)s""",
		{"d": today_str},
	)
	sales_7d = _scalar(
		"""SELECT COALESCE(SUM(grand_total), 0)
		   FROM `tabSales Invoice`
		   WHERE docstatus = 1 AND posting_date BETWEEN %(a)s AND %(b)s""",
		{"a": week_ago, "b": today_str},
	)
	sales_30d = _scalar(
		"""SELECT COALESCE(SUM(grand_total), 0)
		   FROM `tabSales Invoice`
		   WHERE docstatus = 1 AND posting_date BETWEEN %(a)s AND %(b)s""",
		{"a": month_ago, "b": today_str},
	)

	so_today = so_7d = 0
	if _has("Sales Order"):
		so_today = _scalar(
			"""SELECT COUNT(*) FROM `tabSales Order`
			   WHERE docstatus = 1 AND transaction_date = %(d)s""",
			{"d": today_str},
		)
		so_7d = _scalar(
			"""SELECT COUNT(*) FROM `tabSales Order`
			   WHERE docstatus = 1 AND transaction_date BETWEEN %(a)s AND %(b)s""",
			{"a": week_ago, "b": today_str},
		)

	# Top 3 fast-moving items in the last 30 days by quantity sold.
	top_items = []
	if _has("Sales Invoice Item"):
		top_items = frappe.db.sql(
			"""SELECT sii.item_code, sii.item_name,
			          SUM(sii.qty)         AS qty_sold,
			          SUM(sii.amount)      AS revenue
			   FROM `tabSales Invoice Item` sii
			   JOIN `tabSales Invoice` si ON si.name = sii.parent
			   WHERE si.docstatus = 1 AND si.posting_date BETWEEN %(a)s AND %(b)s
			   GROUP BY sii.item_code, sii.item_name
			   ORDER BY qty_sold DESC
			   LIMIT 3""",
			{"a": month_ago, "b": today_str},
			as_dict=True,
		)

	avg_daily_7d = flt(sales_7d) / 7
	delta_vs_avg = flt(sales_today) - avg_daily_7d

	return {
		"available": True,
		"sales_today": flt(sales_today),
		"sales_last_7d": flt(sales_7d),
		"sales_last_30d": flt(sales_30d),
		"avg_daily_sales_7d": flt(avg_daily_7d),
		"delta_today_vs_7d_avg": flt(delta_vs_avg),
		"sales_orders_today": int(so_today),
		"sales_orders_last_7d": int(so_7d),
		"top_3_fast_movers_30d": top_items,
	}


# ---------------------------------------------------------------------------
# Inventory
# ---------------------------------------------------------------------------
def inventory_metrics():
	if not _has("Bin") or not _has("Item"):
		return {"available": False}

	# Dead stock: items with positive on-hand and no Sales Invoice line in 60 days.
	dead_stock = []
	if _has("Sales Invoice Item"):
		dead_stock = frappe.db.sql(
			"""SELECT i.item_code, i.item_name,
			          SUM(b.actual_qty)   AS on_hand,
			          AVG(b.valuation_rate) AS rate
			   FROM `tabBin` b
			   JOIN `tabItem` i ON i.name = b.item_code
			   WHERE b.actual_qty > 0 AND IFNULL(i.disabled, 0) = 0
			     AND i.item_code NOT IN (
			         SELECT DISTINCT sii.item_code
			         FROM `tabSales Invoice Item` sii
			         JOIN `tabSales Invoice` si ON si.name = sii.parent
			         WHERE si.docstatus = 1
			           AND si.posting_date >= %(cutoff)s
			     )
			   GROUP BY i.item_code, i.item_name
			   ORDER BY (SUM(b.actual_qty) * AVG(b.valuation_rate)) DESC
			   LIMIT 5""",
			{"cutoff": add_days(today(), -60)},
			as_dict=True,
		)

	# Low stock: on-hand at or below reorder level.
	low_stock = frappe.db.sql(
		"""SELECT b.item_code, i.item_name, b.warehouse,
		          b.actual_qty, IFNULL(ir.warehouse_reorder_level, 0) AS reorder_level
		   FROM `tabBin` b
		   JOIN `tabItem` i ON i.name = b.item_code
		   LEFT JOIN `tabItem Reorder` ir
		          ON ir.parent = i.name AND ir.warehouse = b.warehouse
		   WHERE IFNULL(i.disabled, 0) = 0
		     AND IFNULL(ir.warehouse_reorder_level, 0) > 0
		     AND b.actual_qty <= ir.warehouse_reorder_level
		   ORDER BY (ir.warehouse_reorder_level - b.actual_qty) DESC
		   LIMIT 10""",
		as_dict=True,
	)

	totals = frappe.db.sql(
		"""SELECT COUNT(DISTINCT item_code) AS skus_with_stock,
		          COALESCE(SUM(actual_qty * valuation_rate), 0) AS stock_value
		   FROM `tabBin`
		   WHERE actual_qty > 0""",
		as_dict=True,
	)[0]

	return {
		"available": True,
		"skus_with_stock": int(totals["skus_with_stock"] or 0),
		"total_stock_value": flt(totals["stock_value"] or 0),
		"dead_stock_top_5_by_value": dead_stock,
		"low_stock_items": low_stock,
	}


# ---------------------------------------------------------------------------
# Receivables
# ---------------------------------------------------------------------------
def receivables_metrics():
	if not _has("Sales Invoice"):
		return {"available": False}

	today_str = today()
	overdue = frappe.db.sql(
		"""SELECT customer,
		          SUM(outstanding_amount)          AS outstanding,
		          DATEDIFF(%(d)s, MIN(due_date))   AS oldest_days
		   FROM `tabSales Invoice`
		   WHERE docstatus = 1
		     AND outstanding_amount > 0
		     AND due_date < %(d)s
		   GROUP BY customer
		   ORDER BY outstanding DESC
		   LIMIT 5""",
		{"d": today_str},
		as_dict=True,
	)

	total_outstanding = _scalar(
		"""SELECT COALESCE(SUM(outstanding_amount), 0)
		   FROM `tabSales Invoice`
		   WHERE docstatus = 1 AND outstanding_amount > 0"""
	)
	total_overdue = _scalar(
		"""SELECT COALESCE(SUM(outstanding_amount), 0)
		   FROM `tabSales Invoice`
		   WHERE docstatus = 1 AND outstanding_amount > 0 AND due_date < %(d)s""",
		{"d": today_str},
	)

	return {
		"available": True,
		"total_outstanding": flt(total_outstanding),
		"total_overdue": flt(total_overdue),
		"top_5_overdue_customers": overdue,
	}


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------
def customer_metrics():
	if not _has("Customer"):
		return {"available": False}

	week_ago = add_days(today(), -7)
	month_ago = add_days(today(), -30)

	new_customers_7d = _scalar(
		"""SELECT COUNT(*) FROM `tabCustomer`
		   WHERE creation >= %(a)s""",
		{"a": week_ago},
	)

	# Top customers by revenue in the last 30 days.
	top_customers = []
	if _has("Sales Invoice"):
		top_customers = frappe.db.sql(
			"""SELECT customer,
			          SUM(grand_total) AS revenue,
			          COUNT(*)         AS invoices
			   FROM `tabSales Invoice`
			   WHERE docstatus = 1 AND posting_date BETWEEN %(a)s AND %(b)s
			   GROUP BY customer
			   ORDER BY revenue DESC
			   LIMIT 5""",
			{"a": month_ago, "b": today()},
			as_dict=True,
		)

	# Lapsed customers: ordered at least once historically but nothing in 45+ days.
	lapsed = []
	if _has("Sales Invoice"):
		lapsed = frappe.db.sql(
			"""SELECT customer, MAX(posting_date) AS last_order
			   FROM `tabSales Invoice`
			   WHERE docstatus = 1
			   GROUP BY customer
			   HAVING last_order < %(cutoff)s
			   ORDER BY last_order ASC
			   LIMIT 5""",
			{"cutoff": add_days(today(), -45)},
			as_dict=True,
		)

	return {
		"available": True,
		"new_customers_last_7d": int(new_customers_7d),
		"top_5_customers_30d": top_customers,
		"lapsed_customers_45d": lapsed,
	}


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------
def collect(settings):
	"""Run every enabled collector and return a single metrics dict.

	`settings` is the AI Analyst Settings doc - we only run modules the user
	has switched on.
	"""
	out = {
		"as_of": frappe.utils.now(),
		"site": frappe.local.site,
	}
	if settings.enable_sales:
		out["sales"] = sales_metrics()
	if settings.enable_inventory:
		out["inventory"] = inventory_metrics()
	if settings.enable_finance:
		out["receivables"] = receivables_metrics()
	if settings.enable_customers:
		out["customers"] = customer_metrics()
	return out
