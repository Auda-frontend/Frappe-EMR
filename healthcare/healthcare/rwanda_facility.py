# -*- coding: utf-8 -*-
"""Facility level (agreed at the 4 December 2026 check-in).

The facility has one level, set once in Healthcare Settings. Every consultation (Patient Encounter) starts
with it and can be changed for that visit. The level is sent to the AI service, and the rule messages state
what applies at that level (for example, hypertensive emergency is managed at tertiary hospitals only).

Install (safe to repeat; also runs from install_rwanda_cds on every migrate):
    bench --site SITE execute healthcare.healthcare.rwanda_facility.install_rwanda_facility_level
Check (read only):
    bench --site SITE execute healthcare.healthcare.rwanda_facility.selftest
"""

import frappe
from frappe import _

FIELD = "rw_facility_level"
LEVELS = ["Health Post", "Health Centre", "District Hospital", "Referral Hospital", "Tertiary"]
TERTIARY = "Tertiary"
# Used until the facility chooses its own. Health Centre is the level the minutes use as the example.
DEFAULT_LEVEL = "Health Centre"
SCRIPT_NAME = "Rwanda Facility Level Default"

# Where the field goes on the consultation: after the first of these that exists on the site.
ENCOUNTER_ANCHORS = ("practitioner_name", "practitioner", "patient_name", "patient")

CLIENT_SCRIPT = r"""
frappe.ui.form.on("Patient Encounter", {
	onload(frm) { rw_facility_default(frm); },
	refresh(frm) { rw_facility_default(frm); },
});

function rw_facility_default(frm) {
	// A new or draft consultation with no level takes the facility's level. A level the clinician chose stays.
	if (!frm.fields_dict.rw_facility_level || frm.doc.docstatus !== 0 || frm.doc.rw_facility_level) return;
	frappe.xcall("healthcare.healthcare.rwanda_facility.get_site_level").then((level) => {
		if (level && !frm.doc.rw_facility_level) frm.set_value("rw_facility_level", level);
	});
}
"""


def valid(level):
    return level if level in LEVELS else None


@frappe.whitelist()
def get_site_level():
    """The level set in Healthcare Settings, or the default until one is chosen."""
    try:
        level = frappe.db.get_single_value("Healthcare Settings", FIELD)
    except Exception:
        level = None
    return valid(level) or DEFAULT_LEVEL


def level_of(encounter):
    """The level for one consultation: its own, else the facility's."""
    return valid(encounter.get(FIELD)) or get_site_level()


def facility_note(level, decision):
    """One sentence the clinician should read for this decision at this level, or None."""
    text = " ".join(str(decision.get(key) or "") for key in ("diagnosis", "stage", "sub_classification")).lower()
    if "hypertens" not in text:
        return None
    if "emergency" in text:
        if level == TERTIARY:
            return _("Hypertensive emergency: this is managed at this tertiary hospital.")
        return _(
            "Hypertensive emergency is managed at tertiary hospitals only. At a {0}: first give medicine according to "
            "the patient's status and what this facility has, then refer the patient."
        ).format(level)
    if "urgency" in text:
        return _(
            "Hypertensive urgency can be managed at a {0}: give medicine and check blood pressure every 30 minutes. "
            "If after one hour blood pressure has not fallen by 25%, refer the patient."
        ).format(level)
    return None


def _first_existing(meta, names):
    for name in names:
        if meta.has_field(name):
            return name
    return None


def install_rwanda_facility_level():
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    options = "\n".join(LEVELS)
    encounter_field = {
        "fieldname": FIELD,
        "fieldtype": "Select",
        "label": "Facility Level",
        "options": options,
        "description": "Starts as the facility's level (Healthcare Settings). Change it only if this visit is at another level.",
    }
    anchor = _first_existing(frappe.get_meta("Patient Encounter"), ENCOUNTER_ANCHORS)
    if anchor:
        encounter_field["insert_after"] = anchor
    create_custom_fields(
        {
            "Healthcare Settings": [
                {
                    "fieldname": FIELD,
                    "fieldtype": "Select",
                    "label": "Facility Level",
                    "options": options,
                    "default": DEFAULT_LEVEL,
                    "description": "The level of this facility. New consultations start with it.",
                }
            ],
            "Patient Encounter": [encounter_field],
        },
        update=True,
    )

    existing = frappe.db.exists("Client Script", SCRIPT_NAME)
    if existing:
        doc = frappe.get_doc("Client Script", SCRIPT_NAME)
        doc.update({"script": CLIENT_SCRIPT, "enabled": 1, "dt": "Patient Encounter", "view": "Form"})
        doc.save(ignore_permissions=True)
    else:
        doc = frappe.new_doc("Client Script")
        doc.__newname = SCRIPT_NAME
        doc.update({"dt": "Patient Encounter", "view": "Form", "enabled": 1, "script": CLIENT_SCRIPT})
        doc.insert(ignore_permissions=True)
    frappe.clear_cache(doctype="Patient Encounter")
    frappe.db.commit()


def selftest(say=print):
    """Read only. Returns True when everything is in place."""
    problems = []

    def check(label, ok, detail=""):
        say(("  PASS  " if ok else "  FAIL  ") + label + (("  (" + str(detail) + ")") if detail and not ok else ""))
        if not ok:
            problems.append(label)

    check("Facility Level field on Healthcare Settings", frappe.get_meta("Healthcare Settings").has_field(FIELD))
    encounter_meta = frappe.get_meta("Patient Encounter")
    check("Facility Level field on the consultation", encounter_meta.has_field(FIELD))
    field = encounter_meta.get_field(FIELD)
    options = [o.strip() for o in str(getattr(field, "options", "") or "").split("\n") if o.strip()]
    check("it offers the five levels", options == LEVELS, options)
    check("the form script that fills it in is installed and enabled",
          bool(frappe.db.exists("Client Script", {"name": SCRIPT_NAME, "enabled": 1})))
    check("the facility level can be read", get_site_level() in LEVELS, get_site_level())

    emergency = {"diagnosis": "Hypertension", "stage": "Hypertensive Emergency"}
    check("emergency at Health Centre: says tertiary only and to refer", "tertiary hospitals only" in (facility_note("Health Centre", emergency) or "")
          and "refer" in facility_note("Health Centre", emergency))
    check("emergency at Tertiary: managed here", "managed at this tertiary" in (facility_note(TERTIARY, emergency) or ""))
    check("urgency note mentions the 30-minute checks", "30 minutes" in (facility_note("District Hospital", {"stage": "Hypertensive Urgency"}) or ""))
    check("no note for other decisions", facility_note("Health Post", {"diagnosis": "Diabetes"}) is None)

    say("")
    say("ALL PASS" if not problems else f"{len(problems)} PROBLEM(S) FOUND")
    return not problems
