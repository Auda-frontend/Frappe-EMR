"""Clinical decision support from the NCD-CDS service (EMR-agnostic REST API).

The AI service knows nothing about Frappe: it takes a plain patient JSON (POST /api/v1/cds/evaluate-direct) and returns
decisions. This file is the Frappe adapter: it turns a Patient Encounter into that JSON, calls the service and returns
the answer. Another EMR would need only its own adapter. If the service is down the encounter is not affected.

Site config (bench --site <site> set-config ...):  rw_cds_url (default http://127.0.0.1:8000), rw_cds_api_key (optional).
"""
import re

import frappe
import requests
from frappe import _
from frappe.utils import flt, getdate, today

from healthcare.healthcare import rwanda_facility

ENDPOINT = "/api/v1/cds/evaluate-direct"
SCRIPT_NAME = "Rwanda Patient Encounter AI Decision Support"

CLIENT_SCRIPT = r"""
frappe.ui.form.on("Patient Encounter", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("AI Decision Support"), () => rw_cds_open(frm)).addClass("btn-primary");
	},
});

function rw_cds_open(frm) {
	// The service reads the saved consultation, so unsaved changes are saved first.
	if (frm.doc.docstatus === 0 && frm.is_dirty()) {
		frm.save().then(() => rw_cds_open_saved(frm));
		return;
	}
	rw_cds_open_saved(frm);
}

function rw_cds_open_saved(frm) {
	frappe.call({
		method: "healthcare.healthcare.rwanda_cds.get_defaults",
		args: { encounter: frm.doc.name },
		freeze: true,
		callback(r) {
			const info = r.message || {};
			const dialog = new frappe.ui.Dialog({
				title: __("AI Decision Support"),
				size: "extra-large",
				fields: [
					{ fieldtype: "HTML", fieldname: "sent", options: info.summary_html || "" },
					{ fieldtype: "Check", fieldname: "hypertension", label: __("Known hypertension"), default: info.hypertension ? 1 : 0 },
					{ fieldtype: "Check", fieldname: "diabetes", label: __("Known diabetes"), default: info.diabetes ? 1 : 0 },
					{ fieldtype: "Check", fieldname: "dm_symptoms", label: __("Diabetes symptoms: frequent urination, thirst, weight loss, blurred vision"), default: info.diabetes_symptoms ? 1 : 0, depends_on: "eval:doc.diabetes" },
					{ fieldtype: "Check", fieldname: "dm_family", label: __("Family history of diabetes"), depends_on: "eval:doc.diabetes" },
					{ fieldtype: "Check", fieldname: "dm_acute", label: __("Type 1 sign: sudden onset over weeks"), depends_on: "eval:doc.diabetes" },
					{ fieldtype: "Check", fieldname: "dm_dka", label: __("Type 1 sign: previous ketoacidosis"), depends_on: "eval:doc.diabetes" },
					{ fieldtype: "Check", fieldname: "dm_autoimmune", label: __("Type 1 sign: autoimmune disease"), depends_on: "eval:doc.diabetes" },
					{ fieldtype: "Check", fieldname: "dm_danger", label: __("Danger signs: vomiting, abdominal pain, dehydration, fast breathing, confusion"), depends_on: "eval:doc.diabetes" },
					{ fieldtype: "HTML", fieldname: "result" },
				],
				primary_action_label: __("Get recommendations"),
				primary_action(values) {
					const $w = dialog.get_field("result").$wrapper;
					$w.html("<p class='text-muted'>" + __("Asking the AI service...") + "</p>");
					frappe.call({
						method: "healthcare.healthcare.rwanda_cds.evaluate",
						args: {
							encounter: frm.doc.name, hypertension: values.hypertension ? 1 : 0, diabetes: values.diabetes ? 1 : 0,
							diabetes_info: JSON.stringify({
								symptoms: values.dm_symptoms ? 1 : 0, family: values.dm_family ? 1 : 0, acute: values.dm_acute ? 1 : 0,
								dka: values.dm_dka ? 1 : 0, autoimmune: values.dm_autoimmune ? 1 : 0, danger: values.dm_danger ? 1 : 0,
							}),
						},
						callback(res) {
							const data = res.message || {};
							$w.html(rw_cds_render(data, frm.doc.docstatus === 0));
							$w.find(".rw-add").on("click", () => rw_cds_add(frm, dialog, data));
						},
						error() { $w.html("<p class='text-danger'>" + __("The request failed.") + "</p>"); },
					});
				},
			});
			dialog.show();
		},
	});
}

function rw_cds_render(res, can_add) {
	const e = frappe.utils.escape_html;
	const warn = (res.warnings || []).map((w) => "<div class='alert alert-warning'>" + e(w) + "</div>").join("");
	return warn + rw_cds_render_core(res, can_add);
}

function rw_cds_render_core(res, can_add) {
	const e = frappe.utils.escape_html;
	if (!res.ok) return "<div class='alert alert-warning'>" + e(res.message || __("No answer.")) + "</div>";
	if (!res.decisions || !res.decisions.length) return "<div class='alert alert-info'>" + e(res.message || __("No recommendation for this patient.")) + "</div>";
	const list = (items) => (items && items.length ? "<ul>" + items.map((i) => "<li>" + e(i) + "</li>").join("") + "</ul>" : "<span class='text-muted'>-</span>");
	const html = res.decisions.map((d, i) => {
		const ex = (res.explanations || [])[i];
		const o = (res.options || [])[i] || { regimens: [], notes: [], tests: [] };
		let body = "<h5>" + e(d.diagnosis || "") + (d.stage ? " - " + e(d.stage) : "") + (d.sub_classification ? " (" + e(d.sub_classification) + ")" : "") + "</h5>";
		if (d.needs_referral) body += "<div class='alert alert-danger'>" + __("Refer") + ": " + e(d.referral_reason || "") + "</div>";
		const facility_note = (res.notes || [])[i];
		if (facility_note) body += "<div class='alert alert-info'>" + e(facility_note) + "</div>";
		if (o.regimens.length) {
			body += "<b>" + __("Recommended treatment. Tick the regimen to use and choose the drugs:") + "</b>";
			body += o.regimens.map((g, j) => {
				const groups = g.groups.map((grp, k) => {
					if (!grp.items.length) {
						return "<div class='text-muted small' style='margin-left:24px'>" + e(grp.label) + ": " + __("not in the pharmacy list") + "</div>";
					}
					const opts = grp.items.map((it) => "<option value='" + e(it) + "'>" + e(it)
						+ (grp.previous && grp.previous[it] ? " (" + __("ordered before, {0}", [e(grp.previous[it])]) + ")" : "") + "</option>").join("");
					const miss = grp.missing.length ? " <span class='text-muted small'>(" + __("not in the pharmacy list") + ": " + e(grp.missing.join(", ")) + ")</span>" : "";
					return "<div style='margin-left:24px;margin-bottom:4px'><select class='form-control input-sm rw-grp' style='display:inline-block;width:70%' data-d='" + i + "' data-r='" + j + "'>"
						+ "<option value=''>" + e(grp.label) + " - " + __("choose") + "</option>" + opts + "</select>" + miss + "</div>";
				}).join("");
				return "<div style='margin:8px 0'><label><input type='checkbox' class='rw-reg' data-d='" + i + "' data-r='" + j + "'> <b>" + e(g.label) + "</b></label>" + groups + "</div>";
			}).join("");
		}
		if (o.notes.length) body += "<div class='text-muted small'>" + o.notes.map(e).join("<br>") + "</div>";
		body += "<b>" + __("Tests") + "</b>";
		if (o.tests.length) {
			body += "<div>" + o.tests.map((t) => t.template
				? "<div><label><input type='checkbox' class='rw-test' data-d='" + i + "' value='" + e(t.template) + "' data-label='" + e(t.label) + "'> " + e(t.label) + "</label>"
					+ (t.previous ? " <span class='text-muted small'>(" + __("already ordered on {0}", [e(t.previous)]) + ")</span>" : "") + "</div>"
				: "<div class='text-muted'>" + e(t.label) + " <span class='small'>(" + __("not in the lab list") + ")</span></div>").join("") + "</div>";
		} else { body += list(d.tests); }
		body += "<b>" + __("Advice for the patient") + "</b><p>" + e(d.patient_advice || "") + "</p>";
		if (d.confidence_level) body += "<span class='text-muted'>" + __("Confidence") + ": " + e(d.confidence_level) + "</span>";
		if (ex && ex.clinician_summary) body += "<hr><b>" + __("Why") + "</b><p>" + e(ex.clinician_summary) + "</p>";
		return "<div class='card' style='padding:12px;margin-bottom:10px'>" + body + "</div>";
	}).join("");
	const button = can_add
		? "<button class='btn btn-success rw-add'>" + __("Add selected to the encounter") + "</button> "
		: "<span class='text-muted'>" + __("This encounter is already submitted.") + "</span> ";
	return (res.facility_level ? "<p class='text-muted'>" + __("Facility level") + ": " + e(res.facility_level) + "</p>" : "") + html + button + "<p class='text-muted small' style='margin-top:8px'>" + __("Decision support only. The clinician decides. Dose, frequency, duration and quantity are filled in by the clinician.") + "</p>";
}

function rw_cds_add(frm, dialog, data) {
	const $w = dialog.get_field("result").$wrapper;
	const have_drug = new Set((frm.doc.drug_prescription || []).map((r) => r.drug_presentation));
	const have_test = new Set((frm.doc.lab_test_prescription || []).map((r) => r.lab_test_code));
	const test_comment = frappe.meta.get_docfield("Lab Prescription", "lab_test_comment");
	let drugs = 0, tests = 0, unchosen = 0;
	$w.find(".rw-reg:checked").each(function () {
		const d = $(this).data("d"), r = $(this).data("r");
		const label = (((data.options || [])[d] || {}).regimens || [])[r].label;
		$w.find("select.rw-grp[data-d='" + d + "'][data-r='" + r + "']").each(function () {
			const item = $(this).val();
			if (!item) { unchosen += 1; return; }
			if (have_drug.has(item)) return;
			frm.add_child("drug_prescription", { drug_presentation: item, comment: "AI suggested: " + label });
			have_drug.add(item);
			drugs += 1;
		});
	});
	$w.find(".rw-test:checked").each(function () {
		const tpl = $(this).val();
		if (have_test.has(tpl)) return;
		const row = { lab_test_code: tpl };
		if (test_comment) row.lab_test_comment = "AI suggested";
		frm.add_child("lab_test_prescription", row);
		have_test.add(tpl);
		tests += 1;
	});
	if (!drugs && !tests) {
		frappe.show_alert({ message: __("Nothing was added. Tick a regimen and choose its drugs, or tick tests."), indicator: "orange" });
		return;
	}
	frm.refresh_field("drug_prescription");
	frm.refresh_field("lab_test_prescription");
	frm.dirty();
	frappe.show_alert({
		message: __("Added {0} drug(s) and {1} test(s). Fill in dose, frequency, duration and quantity, then save.", [drugs, tests])
			+ (unchosen ? " " + __("{0} drug choice(s) were left empty.", [unchosen]) : ""),
		indicator: "green",
	}, 10);
	dialog.hide();
}
"""


def install_rwanda_cds():
	"""Safe to run on every migrate: keeps the encounter button's client script and the facility level set up."""
	_install_cds_script()
	rwanda_facility.install_rwanda_facility_level()
	install_glucose_fields()


def _install_cds_script():
	existing = frappe.db.exists("Client Script", SCRIPT_NAME)
	if existing:
		doc = frappe.get_doc("Client Script", SCRIPT_NAME)
		doc.script, doc.enabled = CLIENT_SCRIPT, 1
		doc.save(ignore_permissions=True)
		return
	doc = frappe.new_doc("Client Script")
	doc.__newname = SCRIPT_NAME
	doc.update({"dt": "Patient Encounter", "view": "Form", "enabled": 1, "script": CLIENT_SCRIPT})
	doc.insert(ignore_permissions=True)


def _num(value):
	value = flt(value)
	return value if value > 0 else None


def _strip(data):
	return {k: v for k, v in data.items() if v is not None and v != ""}


def _latest(doctype, patient, fields):
	rows = frappe.get_all(
		doctype,
		filters={"patient": patient, "docstatus": ["<", 2]},
		fields=fields,
		order_by="creation desc",
		limit=1,
	)
	return rows[0] if rows else None


def _age(patient, triage):
	if patient.get("dob"):
		return max(int((getdate(today()) - getdate(patient.dob)).days // 365.25), 0)
	return int(flt((triage or {}).get("patient_age")))


def _lab_values(encounter):
	"""Glucose and HbA1c from this encounter's submitted lab tests. Glucose is sent in mg/dL; a result of 40 or
	less is taken to be mmol/L and converted (x18)."""
	out = {}
	tests = frappe.get_all(
		"Lab Test",
		filters={"rw_encounter": encounter, "docstatus": 1},
		fields=["name", "lab_test_name", "template"],
	)
	for test in tests:
		name = (test.lab_test_name or test.template or "").upper()
		values = frappe.get_all(
			"Normal Test Result", filters={"parent": test.name, "parenttype": "Lab Test"}, pluck="result_value"
		)
		number = None
		for value in values:
			match = re.search(r"\d+(?:\.\d+)?", str(value or ""))
			if match:
				number = float(match.group())
				break
		if number is None:
			continue
		if "HBA1C" in name or "A1C" in name:
			out["hba1c"] = number
		elif "GLUCOSE" in name:
			mgdl = number * 18 if number <= 40 else number
			out["fasting_glucose" if "FASTING" in name else "random_glucose"] = round(mgdl, 1)
	return out


# ---- Diabetes inputs: blood sugar recorded on the consultation, clinician answers, plain warnings --------------------
GLUCOSE_FIELDS = [
	{"fieldname": "rw_random_glucose", "fieldtype": "Float", "label": "Random blood glucose", "insert_after": "bmi", "precision": "1"},
	{"fieldname": "rw_fasting_glucose", "fieldtype": "Float", "label": "Fasting blood glucose", "insert_after": "rw_random_glucose", "precision": "1"},
	{"fieldname": "rw_glucose_unit", "fieldtype": "Select", "label": "Glucose unit", "options": "mg/dL\nmmol/L", "default": "mg/dL", "insert_after": "rw_fasting_glucose"},
	{"fieldname": "rw_hba1c", "fieldtype": "Float", "label": "HbA1c (%)", "insert_after": "rw_glucose_unit", "precision": "1"},
]

_DM_SYMPTOM_WORDS = (
	"polyuria", "polydips", "frequent urin", "passing urine often", "excessive thirst", "thirst",
	"weight loss", "losing weight", "blurred vision", "blurry vision",
)
_VOMIT_WORDS = ("vomit", "nausea")
_ABDOMINAL_WORDS = ("abdominal pain", "stomach pain", "belly pain")
_DEHYDRATION_WORDS = ("dehydrat",)
_BREATHING_WORDS = ("rapid breathing", "fast breathing", "kussmaul", "deep breathing")
_SKIP_WORDS = {"tab", "tablet", "tablets", "cap", "capsule", "capsules", "inj", "injection", "syrup", "oral"}


def install_glucose_fields():
	"""Safe to run again: adds the blood sugar fields to the consultation."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields({"Patient Encounter": GLUCOSE_FIELDS}, update=True)
	frappe.clear_cache(doctype="Patient Encounter")


def _glucose_mgdl(value, unit):
	number = _num(value)
	if number is None:
		return None
	return round(number * 18, 1) if str(unit or "").strip().lower().startswith("mmol") else round(number, 1)


def _investigations(enc, encounter):
	"""Blood sugar recorded on the consultation counts first (like a vital sign); submitted lab results fill the rest."""
	out = dict(_lab_values(encounter))
	unit = enc.get("rw_glucose_unit")
	for key, field in (("random_glucose", "rw_random_glucose"), ("fasting_glucose", "rw_fasting_glucose")):
		value = _glucose_mgdl(enc.get(field), unit)
		if value is not None:
			out[key] = value
	hba1c = _num(enc.get("rw_hba1c"))
	if hba1c is not None:
		out["hba1c"] = round(hba1c, 1)
	return out


def _has_any(text, words):
	return any(word in text for word in words)


def _generic_names(medicines):
	"""Keep the pharmacy item names and add their generic name, which is what the rules match on."""
	out = list(medicines)
	for name in medicines:
		for word in re.findall(r"[A-Za-z][A-Za-z\-]+", name or ""):
			if word.lower() in _SKIP_WORDS:
				continue
			generic = word.capitalize()
			if generic not in out:
				out.append(generic)
			break
	return out


def _clean_info(info):
	"""The clinician's answers from the dialog (a JSON text or a dict) -> {name: bool}."""
	if isinstance(info, str):
		try:
			info = frappe.parse_json(info)
		except Exception:
			info = {}
	info = info if isinstance(info, dict) else {}
	return {key: bool(int(info.get(key) or 0)) for key in ("symptoms", "family", "acute", "dka", "autoimmune", "danger")}


def _diabetes_history(text, bmi, info):
	"""Medical-history flags for the diabetes rules (only the ones that are true)."""
	vomiting = _has_any(text, _VOMIT_WORDS)
	abdominal = _has_any(text, _ABDOMINAL_WORDS)
	dehydration = _has_any(text, _DEHYDRATION_WORDS)
	breathing = _has_any(text, _BREATHING_WORDS)
	flags = {
		"obesity": bool(bmi and bmi >= 30),
		"overweight": bool(bmi and bmi >= 25),
		"diabetes_symptoms": info["symptoms"] or _has_any(text, _DM_SYMPTOM_WORDS),
		"family_history_diabetes": info["family"],
		"ketoacidosis_history": info["dka"],
		"autoimmune_disease": info["autoimmune"],
		"nausea_vomiting": vomiting,
		"abdominal_pain": abdominal,
		"dehydration": dehydration,
		"rapid_breathing": breathing,
		"danger_signs": info["danger"] or vomiting or abdominal or dehydration or breathing,
	}
	out = {key: True for key, value in flags.items() if value}
	if info["acute"]:
		out["diabetes_onset"] = "acute"
	return out


def _warnings(payload, diabetes):
	"""Plain reasons why the diabetes rules may say nothing (shown above the answer)."""
	if not diabetes:
		return []
	inv = payload.get("investigations") or {}
	history = payload.get("medical_history") or {}
	age = (payload.get("demographics") or {}).get("age") or 0
	out = []
	if not (inv.get("fasting_glucose") or inv.get("random_glucose") or inv.get("hba1c")):
		out.append(_("No blood glucose or HbA1c is recorded. The diabetes rules need at least one: record it on the consultation (next to the vital signs) or order the test, then ask again."))
		return out
	random_value, fasting, hba1c = inv.get("random_glucose") or 0, inv.get("fasting_glucose") or 0, inv.get("hba1c") or 0
	if random_value >= 200 and fasting < 126 and hba1c < 6.5 and not history.get("diabetes_symptoms"):
		out.append(_("A random glucose of 200 or more confirms diabetes only with symptoms (frequent urination, thirst, weight loss, blurred vision). Tick the symptoms if the patient has them, or record a fasting glucose or HbA1c."))
	if not random_value:
		out.append(_("The treatment rules are written for a random glucose. With only a fasting glucose or HbA1c they can confirm diabetes but suggest no starting medicine. Record a random glucose too, or use clinical judgement."))
	if age and age < 30 and history.get("diabetes_onset") != "acute":
		out.append(_("Under 30 years the rules suggest treatment only when Type 1 signs are ticked (sudden onset with previous ketoacidosis or autoimmune disease). Otherwise use clinical judgement or refer."))
	return out


def build_payload(encounter, hypertension=None, diabetes=None, info=None):
	"""(payload, notes). Raises a clear error when blood pressure is missing: the service requires it."""
	enc = frappe.get_doc("Patient Encounter", encounter)
	patient = frappe.get_doc("Patient", enc.patient)
	# Vital signs come from THIS consultation (pre-filled there from triage; the clinician may have edited them).
	# Triage only completes the chief complaint and the age when the consultation has none.
	triage = _latest("Triage Assessment", enc.patient, ["chief_complaint", "patient_age"]) or {}

	if not _num(enc.get("systole")) or not _num(enc.get("diastole")):
		frappe.throw(
			_("No blood pressure (systolic and diastolic) is recorded in this consultation. Fill in the vital signs on the consultation first.")
		)

	complaint = (enc.get("rw_chief_complaint") or triage.get("chief_complaint") or "").strip()
	diagnoses = [d.get("diagnosis") for d in (enc.get("diagnosis") or []) if d.get("diagnosis")]
	symptoms = [s.get("complaint") for s in (enc.get("symptoms") or []) if s.get("complaint")]
	text = " ".join([complaint] + diagnoses + symptoms).lower()
	if hypertension is None:
		hypertension = "hypertens" in text
	if diabetes is None:
		diabetes = "diabet" in text

	gender = {"Male": "Male", "Female": "Female"}.get(patient.get("sex"), "Other")
	allergies = [a.strip() for a in re.split(r"[,;\n]", patient.get("medication_allergies") or "") if a.strip()]
	medicines = [r.get("drug_presentation") for r in (enc.get("drug_prescription") or []) if r.get("drug_presentation")]
	info = _clean_info(info)
	history_extra = _diabetes_history(text, _num(enc.get("bmi")), info) if diabetes else {
		key: True for key, flag in (("obesity", (_num(enc.get("bmi")) or 0) >= 30), ("overweight", (_num(enc.get("bmi")) or 0) >= 25)) if flag
	}

	payload = {
		"demographics": _strip(
			{"patient_id": patient.name, "full_name": patient.get("patient_name") or patient.name, "gender": gender, "age": _age(patient, triage)}
		),
		"consultation": _strip(
			{"practitioner_name": enc.get("practitioner_name"), "chief_complaint": ", ".join(x for x in [complaint] + symptoms if x),
				 "facility_level": rwanda_facility.level_of(enc)}
		),
		"medical_history": {
			"hypertension": bool(hypertension),
			"diabetes": bool(diabetes),
			"current_medications": _generic_names(medicines),
			"medication_allergies": allergies,
			**history_extra,
		},
		"social_history": {},
		"physical_examination": _strip(
			{
				"systole": _num(enc.get("systole")),
				"diastole": _num(enc.get("diastole")),
				"pulse": _num(enc.get("pulse")),
				"respiration_rate": _num(enc.get("rr")),
				"temperature": _num(enc.get("temp")),
				"spO2": _num(enc.get("spo2")),
				"height": _num(enc.get("height_cm")),
				"weight": _num(enc.get("weight_kg")),
				"bmi": _num(enc.get("bmi")),
			}
		),
		"investigations": _investigations(enc, encounter),
	}
	return payload, {"hypertension": bool(hypertension), "diabetes": bool(diabetes)}


def _summary_html(payload):
	p, i = payload["physical_examination"], payload.get("investigations") or {}
	parts = [
		"BP {0}/{1}".format(int(p["systole"]), int(p["diastole"])),
		"pulse {0}".format(int(p["pulse"])) if p.get("pulse") else "",
		"temp {0}".format(p["temperature"]) if p.get("temperature") else "",
		"SpO2 {0}".format(int(p["spO2"])) if p.get("spO2") else "",
		"glucose {0} mg/dL".format(i["random_glucose"]) if i.get("random_glucose") else "",
		"fasting glucose {0} mg/dL".format(i["fasting_glucose"]) if i.get("fasting_glucose") else "",
		"HbA1c {0}%".format(i["hba1c"]) if i.get("hba1c") else "",
		"facility level {0}".format(payload["consultation"]["facility_level"]) if payload.get("consultation", {}).get("facility_level") else "",
	]
	return "<p class='text-muted'>{0}: {1}</p>".format(_("Data sent from this consultation"), frappe.utils.escape_html(", ".join(x for x in parts if x)))


@frappe.whitelist()
def get_defaults(encounter):
	frappe.has_permission("Patient Encounter", "read", doc=encounter, throw=True)
	payload, flags = build_payload(encounter)
	# The symptom tick is guessed from the complaint whether or not diabetes is already ticked.
	as_diabetic, _flags = build_payload(encounter, None, True)
	return {
		**flags,
		"summary_html": _summary_html(payload),
		"diabetes_symptoms": bool(as_diabetic["medical_history"].get("diabetes_symptoms")),
	}


@frappe.whitelist()
def evaluate(encounter, hypertension=None, diabetes=None, diabetes_info=None):
	frappe.has_permission("Patient Encounter", "read", doc=encounter, throw=True)
	payload, _flags = build_payload(
		encounter,
		None if hypertension is None else bool(int(hypertension)),
		None if diabetes is None else bool(int(diabetes)),
		diabetes_info,
	)
	base = (frappe.conf.get("rw_cds_url") or "http://127.0.0.1:8000").rstrip("/")
	headers = {"Content-Type": "application/json"}
	if frappe.conf.get("rw_cds_api_key"):
		headers["Authorization"] = "Bearer " + frappe.conf.get("rw_cds_api_key")
	try:
		response = requests.post(base + ENDPOINT, json=payload, headers=headers, timeout=110)
		if response.status_code in (400, 422) and "facility_level" in (response.text or ""):
			# An older service that does not know the field: ask again without it. The level is still applied here.
			retry = {**payload, "consultation": {k: v for k, v in payload["consultation"].items() if k != "facility_level"}}
			response = requests.post(base + ENDPOINT, json=retry, headers=headers, timeout=110)
	except requests.RequestException:
		return {"ok": False, "message": _("The AI service could not be reached at {0}. Is it running?").format(base)}
	if response.status_code != 200:
		return {"ok": False, "message": _("The AI service answered with an error ({0}): {1}").format(response.status_code, response.text[:300])}
	data = response.json()
	decisions = data.get("clinical_decisions") or []
	level = payload["consultation"].get("facility_level")
	previous = previous_orders(payload["demographics"].get("patient_id"), encounter)
	return {
		"ok": bool(data.get("success")),
		"message": data.get("message"),
		"decisions": decisions,
		"explanations": data.get("explanations") or [],
		"options": build_options(decisions, previous),
		"facility_level": level,
		"warnings": _warnings(payload, _flags["diabetes"]),
		"notes": [rwanda_facility.facility_note(level, d) for d in decisions],
	}


# ---- Recommendation options: turn the AI's regimen text into choices the clinician can tick ----------------------
_EXAMPLE = re.compile(r"\(\s*Example\s*:\s*([^)]*)\)", re.I)


def _regimen_label(line):
	text = re.split(r"\(\s*Example\s*:", line, flags=re.I)[0].split("--")[0]
	text = re.sub(r"^\s*OR\s+", "", text, flags=re.I)
	return re.sub(r"\s+", " ", text).strip()


def _drug_items():
	return frappe.get_all("Item", filters={"item_group": ["like", "%Drug%"], "disabled": 0}, pluck="name")


def _items_for(token, items):
	token = token.strip().lower()
	if not token:
		return []
	return [name for name in items if name.lower().startswith(token)]


def _group(names, items):
	found, missing = [], []
	for name in names:
		match = _items_for(name, items)
		found.extend(m for m in match if m not in found)
		if not match:
			missing.append(name)
	return {"label": " / ".join(names), "items": found, "missing": missing}


def _test_key(text):
	text = re.split(r"\s+-\s+|\s+if\s+", text, maxsplit=1, flags=re.I)[0]
	return re.sub(r"\s+", " ", text).strip().lower()


def _child_column(parent_field, candidates):
	"""(child doctype, column) for a table on the consultation, using the first candidate that is a real column on this site."""
	field = frappe.get_meta("Patient Encounter").get_field(parent_field)
	child = field and field.options
	if not child:
		return None, None
	child_meta = frappe.get_meta(child)
	for name in candidates:
		if child_meta.has_field(name) and frappe.db.has_column(child, name):
			return child, name
	return child, None


def previous_orders(patient, encounter):
	"""Drugs and tests already ordered for this patient in earlier consultations: {name: date of the latest}.
	Shown beside the recommendation so the clinician can see it was already ordered. Never breaks the dialog:
	if anything about the tables is different on a site, it returns nothing and logs why."""
	out = {"drugs": {}, "tests": {}}
	try:
		meta = frappe.get_meta("Patient Encounter")
		fields = ["name", "creation"] + (["encounter_date"] if meta.has_field("encounter_date") else [])
		rows = frappe.get_all(
			"Patient Encounter",
			filters={"patient": patient, "docstatus": ["<", 2], "name": ["!=", encounter]},
			fields=fields,
		)
		dates = {r.get("name"): getdate(r.get("encounter_date") or r.get("creation")) for r in rows}
		if not dates:
			return out
		latest = {"drugs": {}, "tests": {}}
		for parent_field, candidates, key in (
			("drug_prescription", ("drug_presentation", "drug_code", "drug_name"), "drugs"),
			("lab_test_prescription", ("lab_test_code", "lab_test"), "tests"),
		):
			child, column = _child_column(parent_field, candidates)
			if not child or not column:
				continue
			for row in frappe.get_all(child, filters={"parenttype": "Patient Encounter", "parent": ["in", list(dates)]}, fields=["parent", column]):
				value, date = row.get(column), dates.get(row.get("parent"))
				if value and date and (value not in latest[key] or date > latest[key][value]):
					latest[key][value] = date
		for key in latest:
			out[key] = {name: frappe.utils.formatdate(date) for name, date in latest[key].items()}
	except Exception:
		frappe.log_error(title="AI Decision Support: earlier orders could not be read")
		return {"drugs": {}, "tests": {}}
	return out


def build_options(decisions, previous=None):
	"""For each decision: regimens (with the drugs to choose from, matched to the pharmacy list), notes and tests
	(matched to the lab test list). The AI text is read, nothing is invented: a drug or test that is not in the
	lists is reported as missing and cannot be added."""
	items = _drug_items()
	templates = frappe.get_all("Lab Test Template", fields=["name", "lab_test_name"])
	previous = previous or {"drugs": {}, "tests": {}}
	out = []
	for decision in decisions or []:
		regimens, notes, seen, seen_notes = [], [], set(), set()
		for line in decision.get("medications") or []:
			label = _regimen_label(line)
			key = label.lower()[:40]
			if not label or key in seen:
				continue
			example = _EXAMPLE.search(line)
			if example:
				groups = [
					_group([n.strip() for n in re.split(r"\s+OR\s+|/|,", part, flags=re.I) if n.strip()], items)
					for part in re.split(r"\s+PLUS\s+", example.group(1), flags=re.I)
				]
				regimens.append({"label": label, "groups": groups})
			else:
				direct = _items_for(label.split(" ")[0], items)
				if direct:
					regimens.append({"label": label, "groups": [{"label": label.split(" ")[0], "items": direct, "missing": []}]})
				else:
					note_key = re.sub(r"\s+", " ", re.sub(r"\([^)]*\)", "", label)).strip().lower()
					if note_key not in seen_notes:
						seen_notes.add(note_key)
						notes.append(label)
			seen.add(key)
		tests, seen_tests = [], set()
		for line in decision.get("tests") or []:
			key = _test_key(line)
			if not key or key in seen_tests:
				continue
			seen_tests.add(key)
			template = None
			for t in templates:
				name = (t.lab_test_name or t.name or "").lower()
				if name == key or (len(key) > 4 and key in name) or (len(name) > 4 and name in key):
					template = t.name
					break
			tests.append({"label": re.split(r"\s+-\s+", line, maxsplit=1)[0].strip(), "template": template,
				"previous": previous["tests"].get(template) if template else None})
		for regimen in regimens:
			for group in regimen["groups"]:
				group["previous"] = {name: previous["drugs"][name] for name in group["items"] if name in previous["drugs"]}
		out.append({"regimens": regimens, "notes": notes, "tests": tests})
	return out


# Placeholder hypertension drugs so the regimen choices can be tried. Replace with the real pharmacy list.
HYPERTENSION_DRUGS = [("Losartan 50 mg tablet", 60), ("Lisinopril 10 mg tablet", 50), ("Indapamide 1.5 mg tablet", 40)]


def seed_hypertension_drugs():
	"""bench --site SITE execute healthcare.healthcare.rwanda_cds.seed_hypertension_drugs"""
	for name, price in HYPERTENSION_DRUGS:
		if frappe.db.exists("Item", name):
			print("already:", name)
		else:
			frappe.get_doc({
				"doctype": "Item", "item_code": name, "item_name": name, "item_group": "Drug",
				"stock_uom": "Nos", "is_stock_item": 1, "has_batch_no": 1, "has_expiry_date": 1,
			}).insert(ignore_permissions=True)
			print("created:", name)
		if not frappe.db.exists("Item Price", {"item_code": name, "price_list": "Standard Selling"}):
			frappe.get_doc({"doctype": "Item Price", "item_code": name, "price_list": "Standard Selling",
							"price_list_rate": price}).insert(ignore_permissions=True)
			print("price:", name, price)
	frappe.db.commit()
