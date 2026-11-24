"""Rwanda pharmacy foundation: the dispensing record is created when the consultation is submitted.

One Medication Dispensing per encounter, with one line per prescribed drug, priced from the Standard
Selling price list and checked against the Pharmacy warehouse. The patient's insurance share comes from the
percentage in the patient's insurance type ("RSSB (RAMA) 85%" means the insurer pays 85%).
"""
import re

import frappe
from frappe.utils import flt

# Dispensing Line fields that cannot be required: they are filled later by billing, or are optional.
OPTIONAL_LINE_FIELDS = ("medication", "dosage", "period", "invoiced", "sales_invoice")

# Column widths of the encounter drug table (the grid allows 10 in total).
DRUG_TABLE_COLUMNS = {
	"drug_presentation": 3,
	"per_dose_amount": 1,
	"unit": 1,
	"frequency": 2,
	"duration": 1,
	"quantity_prescribed": 2,
}

# Placeholder drugs so the flow can be tried: (name, price in RWF, opening stock).
STARTER_DRUGS = [
	("Paracetamol 500 mg tablet", 20, 5000),
	("Amoxicillin 500 mg capsule", 50, 3000),
	("ORS sachet", 100, 1000),
	("Cotrimoxazole 480 mg tablet", 20, 3000),
	("Artemether/Lumefantrine 20/120 mg tablet", 300, 1200),
	("Metformin 500 mg tablet", 30, 5000),
	("Amlodipine 5 mg tablet", 40, 3000),
	("Enalapril 5 mg tablet", 40, 3000),
	("Hydrochlorothiazide 25 mg tablet", 30, 3000),
	("Albendazole 400 mg tablet", 150, 500),
]


def install_rwanda_pharmacy():
	"""Safe to run on every migrate."""
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	for fieldname in OPTIONAL_LINE_FIELDS:
		make_property_setter("Dispensing Line", fieldname, "reqd", 0, "Check")

	# the quantity is what gets billed, so the doctor must see it without opening the row
	make_property_setter("Encounter Drug Prescription", "quantity_prescribed", "in_list_view", 1, "Check")
	for fieldname, width in DRUG_TABLE_COLUMNS.items():
		make_property_setter("Encounter Drug Prescription", fieldname, "columns", width, "Int")
	make_property_setter("Encounter Drug Prescription", "quantity_prescribed", "reqd", 1, "Check")


def get_insurance_coverage(patient):
	"""(label, insurer percentage) from the patient's insurance type. No insurance, or a type with no
	percentage in its label, means the patient pays everything."""
	if (patient.get("rw_patient_insured") or "") != "Yes":
		return "", 0
	label = patient.get("rw_insurance_type") or ""
	match = re.search(r"(\d+(?:\.\d+)?)\s*%", label)
	if match:
		return label, flt(match.group(1))
	provider = patient.get("custom_insurance_provider")
	if provider:
		percent = frappe.db.get_value("Insurance Provider", provider, "coverage_percentage")
		return provider, flt(percent)
	return label, 0


def create_medication_dispensing(encounter, method=None):
	"""Encounter on_submit. A problem here must never stop the doctor from submitting the consultation."""
	try:
		_create_medication_dispensing(encounter)
	except Exception:
		frappe.log_error(title="Medication Dispensing could not be created")
		frappe.msgprint(
			frappe._("The consultation was submitted, but the dispensing record could not be created. Tell an administrator."),
			indicator="orange",
			alert=True,
		)


def _create_medication_dispensing(encounter):
	from healthcare.healthcare.doctype.medication_dispensing.medication_dispensing import (
		check_stock_availability,
	)

	rows = [row for row in (encounter.get("drug_prescription") or []) if row.get("drug_presentation")]
	if not rows:
		return
	if frappe.db.exists("Medication Dispensing", {"patient_encounter": encounter.name, "docstatus": ["<", 2]}):
		return

	patient = frappe.get_doc("Patient", encounter.patient)
	label, coverage = get_insurance_coverage(patient)

	lines, unpriced = [], []
	for row in rows:
		item = row.drug_presentation
		quantity = flt(row.get("quantity_prescribed")) or 1
		name = frappe.db.get_value("Item", item, "item_name") or item
		dose = " ".join(
			part for part in (str(row.get("per_dose_amount") or ""), row.get("unit") or "", row.get("frequency") or "") if part
		)
		if not frappe.db.get_value("Item Price", {"item_code": item, "price_list": "Standard Selling"}, "name"):
			unpriced.append(name)
		lines.append(
			{
				"medicine_name": name,
				"drug_code": item,
				"dosage": dose,
				"period": row.get("duration") or "",
				"quantity": quantity,
				"availability": check_stock_availability(item, quantity),
				"invoiced": 0,
				"paid_status": "Not Paid",
			}
		)

	dispensing = frappe.new_doc("Medication Dispensing")
	dispensing.patient = encounter.patient
	dispensing.patient_name = encounter.patient_name
	dispensing.patient_encounter = encounter.name
	dispensing.visit_date = encounter.encounter_date
	dispensing.insurance_provider = label
	dispensing.insurance_coverage = coverage
	dispensing.overall_status = "Ready for Billing"
	dispensing.pharmacy_queue_status = "Not in Queue"
	dispensing.collected_status = "Not Collected"
	if unpriced:
		dispensing.notes = "No price set for: " + ", ".join(unpriced)
	for line in lines:
		dispensing.append("dispensing_lines", line)
	dispensing.insert(ignore_permissions=True)  # its validate() works out the totals and the co-pay

	frappe.msgprint(
		frappe._("Dispensing record {0} created for the Billing Desk.").format(dispensing.name),
		alert=True,
		indicator="green",
	)


def _ensure_unit(company, unit_name, unit_type, report):
	if frappe.db.exists(
		"Healthcare Service Unit", {"company": company, "service_unit_type": unit_type, "is_group": 0}
	):
		report.append("unit: {0} already has a {1} unit".format(company, unit_type))
		return
	root_filters = {"is_group": 1, "parent_healthcare_service_unit": ["is", "not set"]}
	root = frappe.db.get_value(
		"Healthcare Service Unit", {**root_filters, "company": company}, "name"
	) or frappe.db.get_value("Healthcare Service Unit", root_filters, "name")
	if not root:
		report.append("unit: no root service unit for {0} - create the {1} unit by hand".format(company, unit_name))
		return
	unit = frappe.get_doc(
		{
			"doctype": "Healthcare Service Unit",
			"healthcare_service_unit_name": unit_name,
			"parent_healthcare_service_unit": root,
			"is_group": 0,
			"service_unit_type": unit_type,
			"company": company,
		}
	).insert(ignore_permissions=True)
	report.append("unit: created {0}".format(unit.name))


def seed_pharmacy_starter_data():
	"""One-off: Pharmacy unit and warehouse, placeholder drugs with prices, and opening stock.

	Run with: bench --site <site> execute healthcare.healthcare.rwanda_pharmacy.seed_pharmacy_starter_data
	Every step reports on its own line and a failure does not stop the others.
	"""
	report = []

	for company in frappe.get_all("Company", pluck="name"):
		abbr = frappe.db.get_value("Company", company, "abbr")
		try:
			_ensure_unit(company, "Pharmacy", "Pharmacy", report)
		except Exception as exc:
			report.append("unit: FAILED - {0}".format(exc))

		warehouse = "Pharmacy - {0}".format(abbr)
		try:
			if frappe.db.exists("Warehouse", warehouse):
				report.append("warehouse: {0} already exists".format(warehouse))
			else:
				values = {"doctype": "Warehouse", "warehouse_name": "Pharmacy", "company": company}
				parent = "All Warehouses - {0}".format(abbr)
				if frappe.db.exists("Warehouse", parent):
					values["parent_warehouse"] = parent
				frappe.get_doc(values).insert(ignore_permissions=True)
				report.append("warehouse: created {0}".format(warehouse))
		except Exception as exc:
			report.append("warehouse: FAILED - {0}".format(exc))

	for name, price, _stock in STARTER_DRUGS:
		try:
			if not frappe.db.exists("Item", name):
				frappe.get_doc(
					{
						"doctype": "Item",
						"item_code": name,
						"item_name": name,
						"item_group": "Drug",
						"stock_uom": "Nos",
						"is_stock_item": 1,
					}
				).insert(ignore_permissions=True)
				report.append("drug: created {0}".format(name))
			else:
				report.append("drug: {0} already exists".format(name))
			if not frappe.db.exists("Item Price", {"item_code": name, "price_list": "Standard Selling"}):
				frappe.get_doc(
					{
						"doctype": "Item Price",
						"item_code": name,
						"price_list": "Standard Selling",
						"price_list_rate": price,
					}
				).insert(ignore_permissions=True)
				report.append("price: {0} = {1}".format(name, price))
		except Exception as exc:
			report.append("drug: {0} FAILED - {1}".format(name, exc))

	for company in frappe.get_all("Company", pluck="name"):
		abbr = frappe.db.get_value("Company", company, "abbr")
		warehouse = "Pharmacy - {0}".format(abbr)
		try:
			if not frappe.db.exists("Warehouse", warehouse):
				continue
			if frappe.db.exists("Bin", {"warehouse": warehouse, "actual_qty": [">", 0]}):
				report.append("stock: {0} already has stock".format(warehouse))
				continue
			entry = frappe.get_doc(
				{
					"doctype": "Stock Entry",
					"stock_entry_type": "Material Receipt",
					"company": company,
					"to_warehouse": warehouse,
					"items": [
						{"item_code": name, "qty": stock, "t_warehouse": warehouse, "basic_rate": max(price * 0.6, 1)}
						for name, price, stock in STARTER_DRUGS
						if frappe.db.exists("Item", name)
					],
				}
			)
			entry.insert(ignore_permissions=True)
			entry.submit()
			report.append("stock: opening stock received into {0}".format(warehouse))
		except Exception as exc:
			report.append("stock: FAILED for {0} - {1}".format(warehouse, exc))

	frappe.db.commit()
	for line in report:
		print(line)
	return report
