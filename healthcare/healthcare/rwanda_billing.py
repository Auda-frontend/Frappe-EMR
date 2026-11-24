"""Billing Desk: one bill per encounter, for the patient's share.

Create Bill (on the Medication Dispensing record) collects the encounter's lab tests, consumables and the available
drug lines into ONE Sales Invoice at full prices, takes the insurer's share off as a discount (so the invoice is the
patient's co-pay) and stores the insurer's share on the invoice for claims. Take Cash Payment pays the invoice; when
it is paid in full the dispensing lines become Paid, the record becomes Fully Paid and the existing rule puts the
patient in the pharmacy queue. Prices: Item Price "Standard Selling" for drugs and consumables, the template rate for lab tests.
"""
import frappe
from frappe import _
from frappe.utils import flt, today

SCRIPT_NAME = "Rwanda Medication Dispensing Billing"
LAB_PLACEHOLDER_RATES = {
	"MALARIA RDT": 1500,
	"BLOOD THIN SMEAR": 1000,
	"HEMOGLOBIN": 1000,
	"RANDOM BLOOD GLUCOSE": 1000,
	"URINALYSIS": 1000,
	"STOOL DIRECT EXAM": 1000,
	"HIV RAPID TEST": 1500,
	"PREGNANCY TEST (URINE)": 1000,
}

CLIENT_SCRIPT = r"""
frappe.ui.form.on("Medication Dispensing", {
	refresh(frm) {
		if (frm.is_new()) return;
		frappe.call({
			method: "healthcare.healthcare.rwanda_billing.get_bill_state",
			args: { dispensing: frm.doc.name },
			callback(r) {
				const s = r.message || {};
				if (!s.invoice) {
					frm.add_custom_button(__("Create Bill"), () => rw_bill_create(frm)).addClass("btn-primary");
					return;
				}
				frm.add_custom_button(__("Open Bill {0}", [s.invoice]), () => frappe.set_route("Form", "Sales Invoice", s.invoice));
				if (s.outstanding > 0) {
					frm.add_custom_button(__("Take Cash Payment ({0})", [format_currency(s.outstanding)]), () => rw_bill_pay(frm, s)).addClass("btn-primary");
				}
			},
		});
	},
});

function rw_bill_create(frm) {
	frappe.call({
		method: "healthcare.healthcare.rwanda_billing.get_bill_preview",
		args: { dispensing: frm.doc.name },
		freeze: true,
		callback(r) {
			if (!r.message) return;
			frappe.confirm(r.message.html + "<p>" + __("Create this bill?") + "</p>", () => {
				frappe.call({
					method: "healthcare.healthcare.rwanda_billing.create_bill",
					args: { dispensing: frm.doc.name },
					freeze: true,
					callback() { frm.reload_doc(); },
				});
			});
		},
	});
}

function rw_bill_pay(frm, s) {
	frappe.confirm(__("Receive {0} in cash for bill {1}?", [format_currency(s.outstanding), s.invoice]), () => {
		frappe.call({
			method: "healthcare.healthcare.rwanda_billing.take_cash_payment",
			args: { dispensing: frm.doc.name },
			freeze: true,
			callback() { frm.reload_doc(); },
		});
	});
}
"""


def install_rwanda_billing():
	"""Safe to run on every migrate."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(
		{
			"Sales Invoice": [
				{"fieldname": "rw_encounter", "label": "Consultation", "fieldtype": "Link", "options": "Patient Encounter", "insert_after": "patient_name", "read_only": 1},
				{"fieldname": "rw_dispensing", "label": "Medication Dispensing", "fieldtype": "Link", "options": "Medication Dispensing", "insert_after": "rw_encounter", "read_only": 1},
			],
			"Medication Dispensing": [
				{"fieldname": "rw_sales_invoice", "label": "Bill (Sales Invoice)", "fieldtype": "Link", "options": "Sales Invoice", "insert_after": "notes", "read_only": 1, "no_copy": 1},
			],
		},
		update=True,
	)
	if frappe.db.exists("Client Script", SCRIPT_NAME):
		doc = frappe.get_doc("Client Script", SCRIPT_NAME)
		doc.script, doc.enabled = CLIENT_SCRIPT, 1
		doc.save(ignore_permissions=True)
	else:
		doc = frappe.new_doc("Client Script")
		doc.__newname = SCRIPT_NAME
		doc.update({"dt": "Medication Dispensing", "view": "Form", "enabled": 1, "script": CLIENT_SCRIPT})
		doc.insert(ignore_permissions=True)


def seed_lab_prices():
	"""One-off: placeholder prices for the starter lab tests that still have rate 0.
	bench --site <site> execute healthcare.healthcare.rwanda_billing.seed_lab_prices"""
	for name, rate in LAB_PLACEHOLDER_RATES.items():
		if frappe.db.exists("Lab Test Template", name) and not flt(frappe.db.get_value("Lab Test Template", name, "lab_test_rate")):
			frappe.db.set_value("Lab Test Template", name, "lab_test_rate", rate)
			print("lab price: {0} = {1}".format(name, rate))
	frappe.db.commit()


def _rate(item):
	price = frappe.db.get_value("Item Price", {"item_code": item, "price_list": "Standard Selling"}, "price_list_rate")
	return flt(price) or flt(frappe.db.get_value("Item", item, "standard_rate"))


def _collect(disp):
	"""(billable lines, unpriced names). A line is {item, name, qty, rate, kind, ref}."""
	enc = frappe.get_doc("Patient Encounter", disp.patient_encounter)
	lines, unpriced = [], []

	def add(kind, item, name, qty, rate, ref=None):
		if flt(rate) <= 0:
			unpriced.append(name or item)
		else:
			lines.append({"kind": kind, "item": item, "name": name or item, "qty": flt(qty) or 1, "rate": flt(rate), "ref": ref})

	for test in frappe.get_all("Lab Test", filters={"rw_encounter": enc.name, "docstatus": ["<", 2]}, fields=["name", "template", "lab_test_name", "invoiced"]):
		if test.invoiced:
			continue
		template = frappe.db.get_value("Lab Test Template", test.template, ["item", "lab_test_rate"], as_dict=True) or {}
		add("Lab", template.get("item"), test.lab_test_name or test.template, 1, template.get("lab_test_rate"), test.name)

	if not enc.get("invoiced"):
		for row in enc.get("consumables") or []:
			add("Consumable", row.item_code, row.item_code, row.get("quantity"), _rate(row.item_code))

	for line in disp.get("dispensing_lines") or []:
		if line.availability == "Available" and not line.invoiced:
			add("Drug", line.drug_code, line.medicine_name, line.quantity, _rate(line.drug_code))
	return lines, unpriced


def _split(total, coverage):
	insurer = round(flt(total) * flt(coverage) / 100)
	return insurer, flt(total) - insurer


@frappe.whitelist()
def get_bill_state(dispensing):
	invoice = frappe.db.get_value("Medication Dispensing", dispensing, "rw_sales_invoice")
	if not invoice:
		return {}
	data = frappe.db.get_value("Sales Invoice", invoice, ["outstanding_amount", "grand_total", "docstatus"], as_dict=True) or {}
	if data.get("docstatus") == 2:
		return {}
	return {"invoice": invoice, "outstanding": flt(data.get("outstanding_amount")), "grand_total": flt(data.get("grand_total"))}


@frappe.whitelist()
def get_bill_preview(dispensing):
	disp = frappe.get_doc("Medication Dispensing", dispensing)
	lines, unpriced = _collect(disp)
	if unpriced:
		frappe.throw(_("No price set for: {0}. Set the price (Item Price or lab test rate) before billing.").format(", ".join(unpriced)))
	if not lines:
		frappe.throw(_("There is nothing to bill for this consultation."))
	total = sum(l["qty"] * l["rate"] for l in lines)
	insurer, copay = _split(total, disp.insurance_coverage)
	body = "".join(
		"<tr><td>{0}</td><td>{1}</td><td style='text-align:right'>{2:g}</td><td style='text-align:right'>{3:,.0f}</td></tr>".format(
			frappe.utils.escape_html(l["kind"]), frappe.utils.escape_html(l["name"]), l["qty"], l["qty"] * l["rate"]
		)
		for l in lines
	)
	html = (
		"<table class='table table-bordered table-sm'><thead><tr><th>{a}</th><th>{b}</th><th>{c}</th><th>{d}</th></tr></thead><tbody>{body}</tbody></table>"
		"<p><b>{t}</b>: {total:,.0f} &nbsp; <b>{i}</b> ({cov:g}%): {ins:,.0f} &nbsp; <b>{p}</b>: {copay:,.0f}</p>"
	).format(
		a=_("Type"), b=_("Item"), c=_("Qty"), d=_("Amount"), body=body, t=_("Total"), i=_("Insurer pays"),
		cov=flt(disp.insurance_coverage), ins=insurer, p=_("Patient pays"), copay=copay, total=total,
	)
	return {"html": html}


@frappe.whitelist()
def create_bill(dispensing):
	disp = frappe.get_doc("Medication Dispensing", dispensing)
	if disp.get("rw_sales_invoice") and (get_bill_state(dispensing) or {}).get("invoice"):
		frappe.throw(_("This consultation already has a bill."))
	lines, unpriced = _collect(disp)
	if unpriced:
		frappe.throw(_("No price set for: {0}. Set the price (Item Price or lab test rate) before billing.").format(", ".join(unpriced)))
	if not lines:
		frappe.throw(_("There is nothing to bill for this consultation."))

	customer = frappe.db.get_value("Patient", disp.patient, "customer")
	if not customer:
		frappe.throw(_("Patient {0} is not linked to a customer.").format(disp.patient))
	company = frappe.db.get_value("Patient Encounter", disp.patient_encounter, "company") or frappe.defaults.get_global_default("company")
	total = sum(l["qty"] * l["rate"] for l in lines)
	insurer, copay = _split(total, disp.insurance_coverage)

	invoice = frappe.new_doc("Sales Invoice")
	invoice.update(
		{
			"customer": customer,
			"company": company,
			"posting_date": today(),
			"due_date": today(),
			"patient": disp.patient,
			"patient_name": disp.patient_name,
			"rw_encounter": disp.patient_encounter,
			"rw_dispensing": disp.name,
			"update_stock": 0,
			"apply_discount_on": "Grand Total",
			"discount_amount": insurer,
			"custom_insurance_provider": disp.insurance_provider,
			"custom_insurance_coverage_": flt(disp.insurance_coverage),
			"custom_insurance_covered_amount": insurer,
			"custom_patient_copayment": copay,
		}
	)
	for l in lines:
		invoice.append("items", {"item_code": l["item"], "qty": l["qty"], "rate": l["rate"]})
	invoice.set_missing_values()
	invoice.insert(ignore_permissions=True)
	invoice.submit()

	for l in lines:
		if l["kind"] == "Lab":
			frappe.db.set_value("Lab Test", l["ref"], "invoiced", 1, update_modified=False)
	if any(l["kind"] == "Consumable" for l in lines):
		frappe.db.set_value("Patient Encounter", disp.patient_encounter, "invoiced", 1, update_modified=False)

	disp.rw_sales_invoice = invoice.name
	for line in disp.dispensing_lines:
		if line.availability == "Available" and not line.invoiced:
			line.invoiced = 1
			line.sales_invoice = invoice.name
	disp.flags.ignore_validate_update_after_submit = True
	disp.save(ignore_permissions=True)
	if flt(frappe.db.get_value("Sales Invoice", invoice.name, "outstanding_amount")) <= 0:
		sync_payment(invoice.name)  # fully covered by insurance: nothing to collect
	frappe.msgprint(_("Bill {0} created. Patient pays {1}.").format(invoice.name, "{0:,.0f}".format(copay)), alert=True, indicator="green")
	return invoice.name


@frappe.whitelist()
def take_cash_payment(dispensing):
	from erpnext.accounts.doctype.journal_entry.journal_entry import get_default_bank_cash_account
	from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

	state = get_bill_state(dispensing)
	if not state or state["outstanding"] <= 0:
		frappe.throw(_("There is nothing to pay."))
	company = frappe.db.get_value("Sales Invoice", state["invoice"], "company")
	account = get_default_bank_cash_account(company, "Cash", mode_of_payment="Cash") or {}
	entry = get_payment_entry("Sales Invoice", state["invoice"], bank_account=account.get("account"))
	entry.mode_of_payment = "Cash"
	entry.insert(ignore_permissions=True)
	entry.submit()
	sync_payment(state["invoice"])
	return entry.name


def sync_payment(invoice_name):
	"""Make the dispensing record follow the invoice's payment state. Safe to run again."""
	data = frappe.db.get_value("Sales Invoice", invoice_name, ["rw_dispensing", "outstanding_amount", "grand_total", "docstatus"], as_dict=True) or {}
	if not data.get("rw_dispensing"):
		return
	outstanding, grand_total = flt(data.outstanding_amount), flt(data.grand_total)
	if data.docstatus != 1:
		status = "Not Paid"
	elif outstanding <= 0:
		status = "Paid"
	elif outstanding < grand_total:
		status = "Pending"
	else:
		status = "Not Paid"
	disp = frappe.get_doc("Medication Dispensing", data.rw_dispensing)
	for line in disp.dispensing_lines:
		if line.invoiced and line.sales_invoice == invoice_name:
			line.paid_status = status
	disp.flags.ignore_validate_update_after_submit = True
	disp.save(ignore_permissions=True)


def on_payment_entry_change(doc, method=None):
	"""Payment Entry submit/cancel: update every Rwanda bill it pays."""
	for ref in doc.get("references") or []:
		if ref.reference_doctype == "Sales Invoice":
			sync_payment(ref.reference_name)
