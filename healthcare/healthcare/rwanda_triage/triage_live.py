# -*- coding: utf-8 -*-
"""Adult triage rules agreed on 4 December 2026: fields, live scoring and the section flow.

The rules themselves live in tews.py (one source of truth). This module only
  * adds the two new fields (blood glucose, severe dehydration) and hides the old
    convulsion and coma glucose readings (their saved values are kept),
  * answers the form while the nurse types (preview), using the same rules as the server,
  * installs the form script that shows the result and the section flow.
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

from healthcare.healthcare.rwanda_triage.tews import FORMS, detect_form_type, triage_state

CUSTOM_FIELDS = {
    "Triage Assessment": [
        {
            "fieldname": "glucose",
            "fieldtype": "Float",
            "label": "Blood Glucose (mg/dL)",
            "insert_after": "alarm_hypoglycemia",
            "description": "Independent of convulsion or coma. Below 60 mg/dL is an emergency (RED).",
        },
        {
            "fieldname": "severe_dehydration",
            "fieldtype": "Check",
            "label": "Severe Dehydration",
            "insert_after": "dehydration_sunken_eyes",
            "read_only": 1,
            "description": "Ticked automatically when any dehydration sign above is selected. Emergency (RED).",
        },
    ]
}

# The old readings tied to convulsion and coma. Hidden, not deleted, so saved values are kept.
HIDDEN_FIELDS = ("convulsion_glucose", "coma_glucose")

PREVIEW_PATH = "healthcare.healthcare.rwanda_triage.triage_live.preview"
CLIENT_SCRIPT_NAME = "Rwanda Triage Live Scoring"

CLIENT_SCRIPT = """
// Live scoring and section flow for the Triage Assessment.
// The rules are on the server (tews.py); this only asks for the result and shows it.
const RW_FLOW_VITALS = ["sb_vitals"];
const RW_FLOW_VERY_URGENT = ["sb_very_urgent", "sb_very_urgent_infant", "sb_very_urgent_maternity"];
const RW_FLOW_URGENT = ["sb_urgent", "sb_urgent_infant", "sb_urgent_maternity"];
const RW_SCORE_FIELDS = ["mobility_score", "rr_score", "hr_score", "sbp_score", "temp_score", "avpu_score", "trauma_score"];
const RW_NEVER_WATCH = new Set(RW_SCORE_FIELDS.concat(["tews_score", "triage_color", "calculated_triage_color", "severe_dehydration"]));
const RW_WATCH_TYPES = ["Check", "Int", "Float", "Select"];

frappe.ui.form.on("Triage Assessment", {
    refresh(frm) {
        rw_live_register(frm);
        rw_live_schedule(frm, 0);
    },
});

function rw_live_register(frm) {
    // Every input that can change the result asks for a fresh calculation. Registered once.
    if (window.__rw_triage_live_registered) return;
    window.__rw_triage_live_registered = true;
    (frm.meta.fields || []).forEach((df) => {
        if (RW_WATCH_TYPES.includes(df.fieldtype) && !RW_NEVER_WATCH.has(df.fieldname)) {
            frappe.ui.form.on("Triage Assessment", df.fieldname, (f) => rw_live_schedule(f, 350));
        }
    });
}

function rw_live_schedule(frm, delay) {
    if (frm.__rw_applying || frm.doc.docstatus !== 0) return;
    clearTimeout(frm.__rw_timer);
    frm.__rw_timer = setTimeout(() => rw_live_run(frm), delay);
}

function rw_live_run(frm) {
    const seq = (frm.__rw_seq = (frm.__rw_seq || 0) + 1);
    frappe
        .xcall("healthcare.healthcare.rwanda_triage.triage_live.preview", { doc: JSON.stringify(frm.doc) })
        .then(
            (state) => {
                if (seq === frm.__rw_seq) rw_live_apply(frm, state);
            },
            () => {}
        );
}

function rw_live_set(frm, fieldname, value) {
    const current = frm.doc[fieldname];
    const same = current === value || ((current === undefined || current === null || current === "") && (value === null || value === ""));
    if (same) return;
    frm.doc[fieldname] = value;
    if (frm.fields_dict[fieldname]) frm.refresh_field(fieldname);
}

function rw_live_apply(frm, state) {
    if (!state || state.error) return;
    frm.__rw_applying = true;
    try {
        const scores = state.component_scores || {};
        RW_SCORE_FIELDS.forEach((field) => rw_live_set(frm, field, scores[field] === undefined ? null : scores[field]));
        rw_live_set(frm, "tews_score", state.tews_total === undefined ? null : state.tews_total);

        Object.keys(state.derived || {}).forEach((field) => rw_live_set(frm, field, state.derived[field]));

        rw_live_set(frm, "calculated_triage_color", state.colour || null);
        if (!frm.doc.manual_priority_override) {
            rw_live_set(frm, "triage_color", state.colour || null);
            if (frm.script_manager) frm.script_manager.trigger("triage_color");
        }

        const show = (names, visible) =>
            names.forEach((name) => {
                if (frm.fields_dict[name]) frm.toggle_display(name, !!visible);
            });
        show(RW_FLOW_VITALS, state.show_vitals);
        show(RW_FLOW_VERY_URGENT, state.show_very_urgent);
        show(RW_FLOW_URGENT, state.show_urgent);
    } finally {
        frm.__rw_applying = false;
    }
}
"""


@frappe.whitelist()
def preview(doc):
    """Scores, colour, signs ticked by the system and the section flow for the form as it is now."""
    frappe.has_permission("Triage Assessment", "read", throw=True)
    data = frappe._dict(frappe.parse_json(doc) if isinstance(doc, str) else doc)

    form_type = data.get("form_type")
    try:
        if form_type not in FORMS:
            form_type = detect_form_type(data.get("date_of_birth"), data.get("is_maternity"), data.get("arrival_date"))
        return triage_state(form_type, data)
    except ValueError as error:
        return {"error": str(error)}


def _upsert_client_script():
    values = {"dt": "Triage Assessment", "view": "Form", "enabled": 1, "script": CLIENT_SCRIPT}
    if frappe.db.exists("Client Script", CLIENT_SCRIPT_NAME):
        script = frappe.get_doc("Client Script", CLIENT_SCRIPT_NAME)
        script.update(values)
        script.save(ignore_permissions=True)
    else:
        script = frappe.get_doc({"doctype": "Client Script", "name": CLIENT_SCRIPT_NAME, "__newname": CLIENT_SCRIPT_NAME, **values})
        script.insert(ignore_permissions=True)


def install_rwanda_triage_rules():
    """Safe to run on every migrate."""
    create_custom_fields(CUSTOM_FIELDS, update=True)
    for fieldname in HIDDEN_FIELDS:
        make_property_setter("Triage Assessment", fieldname, "hidden", "1", "Check")
    _upsert_client_script()
    frappe.db.commit()
    frappe.clear_cache(doctype="Triage Assessment")


def selftest():
    """Read-only checks against the real site. Nothing is saved."""
    from healthcare.healthcare.rwanda_triage import tews

    results = []

    def check(label, ok, detail=""):
        print(("PASS  " if ok else "FAIL  ") + label + (("  (" + str(detail) + ")") if detail else ""))
        results.append(bool(ok))

    meta = frappe.get_meta("Triage Assessment")
    check("glucose field exists", meta.has_field("glucose"))
    check("severe dehydration field exists", meta.has_field("severe_dehydration"))
    for fieldname in HIDDEN_FIELDS:
        field = meta.get_field(fieldname)
        check(f"{fieldname} is hidden", bool(field) and bool(field.hidden))

    script = frappe.db.get_value("Client Script", CLIENT_SCRIPT_NAME, ["enabled", "dt", "view", "script"], as_dict=True)
    check("form script installed and enabled", bool(script) and script.enabled and script.dt == "Triage Assessment" and PREVIEW_PATH in (script.script or ""))

    # the controller must have the new pieces
    from healthcare.healthcare.doctype.triage_assessment.triage_assessment import TriageAssessment

    check("controller has apply_derived_signs", hasattr(TriageAssessment, "apply_derived_signs"))

    def adult(**over):
        data = dict(form_type="Adult", mobility="0", rr=12, hr=80, sbp=120, bp_diastolic=70, temperature=36.8, avpu="Alert", trauma=0)
        data.update(over)
        return frappe._dict(data)

    check("normal adult is GREEN", tews.triage_state("Adult", adult())["colour"] == "GREEN")
    check("glucose 59 is RED", tews.triage_state("Adult", adult(glucose=59))["colour"] == "RED")
    check("glucose 60 is not an emergency", tews.triage_state("Adult", adult(glucose=60))["colour"] == "GREEN")
    check("glucose 0 (not recorded) is not an emergency", tews.triage_state("Adult", adult(glucose=0))["colour"] == "GREEN")
    for sign in tews.DEHYDRATION_SIGNS:
        state = tews.triage_state("Adult", adult(**{sign: 1}))
        check(f"{sign} alone gives severe dehydration and RED", state["colour"] == "RED" and state["derived"]["severe_dehydration"] == 1)

    # the live API
    api = preview(dict(adult(glucose=50)))
    check("preview API answers", api.get("colour") == "RED" and "show_vitals" in api, api.get("colour"))
    check("preview API reports a bad value instead of failing", "error" in preview(dict(adult(mobility="9"))))

    # the controller, on an unsaved document
    doc = frappe.new_doc("Triage Assessment")
    doc.update(dict(adult(glucose=45)))
    doc.apply_derived_signs()
    check("controller ticks hypoglycaemia from a low glucose", doc.alarm_hypoglycemia == 1)
    doc.calculate_and_set_triage_result()
    check("controller gives RED for a low glucose", doc.triage_color == "RED")

    doc = frappe.new_doc("Triage Assessment")
    doc.update(dict(adult(bp_diastolic=0)))
    try:
        doc.before_submit()
        check("submit without diastolic is refused", False)
    except frappe.ValidationError:
        check("submit without diastolic is refused", True)

    doc = frappe.new_doc("Triage Assessment")
    doc.update(dict(adult(bp_diastolic=0, dehydration_sunken_eyes=1)))
    doc.apply_derived_signs()
    doc.calculate_and_set_triage_result()
    try:
        doc.before_submit()
        check("emergency can be submitted without diastolic", True)
    except frappe.ValidationError:
        check("emergency can be submitted without diastolic", False)

    # the section flow
    flow = tews.triage_state("Adult", adult())
    check("normal patient: TEWS and very urgent signs shown, urgent signs shown", flow["show_vitals"] and flow["show_very_urgent"] and flow["show_urgent"])
    check("emergency sign hides the TEWS section", tews.triage_state("Adult", adult(alarm_not_breathing=1))["show_vitals"] is False)

    failed = results.count(False)
    print("ALL PASS" if not failed else f"{failed} CHECK(S) FAILED")
    return not failed
