"""What the Patient Encounter needs for the queue: the link to its Queue entry, and permission to
finish a visit after the consultation has been submitted."""
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

# "Complete visit" changes these fields on an encounter that is already submitted. Frappe only allows
# that for fields flagged "Allow on Submit", and otherwise stops with "Not allowed to change ...
# after submission".
FIELDS_CHANGED_AFTER_SUBMIT = (
	"consultation_status",
	"rw_opd_visit_status",
	"rw_visit_completed_at",
)


def ensure_queue_encounter_field():
	"""Set up the queue link and the after-submit rules. Safe to run on every migrate."""
	create_custom_fields(
		{
			"Patient Encounter": [
				{
					"fieldname": "rw_queue",
					"fieldtype": "Link",
					"label": "Queue entry",
					"options": "Queue",
					"read_only": 1,
					"no_copy": 1,
					"hidden": 1,
					"insert_after": "rw_queue_number",
				}
			]
		},
		update=True,
	)
	allow_visit_completion_after_submit()
	from healthcare.healthcare.rwanda_lab import install_rwanda_lab

	install_rwanda_lab()

	from healthcare.healthcare.rwanda_pharmacy import install_rwanda_pharmacy

	install_rwanda_pharmacy()

	from healthcare.healthcare.rwanda_cds import install_rwanda_cds

	install_rwanda_cds()

	from healthcare.healthcare.rwanda_receiving import install_rwanda_receiving

	install_rwanda_receiving()

	from healthcare.healthcare.rwanda_distribution import install_rwanda_distribution

	install_rwanda_distribution()

	from healthcare.healthcare.rwanda_dispensing_stock import install_rwanda_dispensing_stock

	install_rwanda_dispensing_stock()

	from healthcare.healthcare.rwanda_billing import install_rwanda_billing

	install_rwanda_billing()

	from healthcare.healthcare.rwanda_vitals_prefill import install_rwanda_vitals_prefill

	install_rwanda_vitals_prefill()

	from healthcare.healthcare.rwanda_triage.triage_live import install_rwanda_triage_rules

	install_rwanda_triage_rules()


def allow_visit_completion_after_submit():
	from healthcare.healthcare.rwanda_opd import set_encounter_field_property

	for fieldname in FIELDS_CHANGED_AFTER_SUBMIT:
		set_encounter_field_property(fieldname, "allow_on_submit", "1", property_type="Check")
