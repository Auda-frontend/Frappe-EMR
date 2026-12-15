# -*- coding: utf-8 -*-
# Pre-fill the consultation vital signs (Patient Encounter) from the triage record (Triage Assessment).
#
# Rule: the vitals are filled once, when the consultation has none recorded yet (or is new).
# Only empty fields are filled, so anything typed by a nurse or doctor is never overwritten,
# and the values stay editable.

import frappe
from frappe.utils import getdate, today

# (Triage Assessment columns to try, in order; Patient Encounter field; number type)
# The first candidate that really exists in the triage table is used, so an older spelling
# ("temerature", "bm") or the current one ("temperature", "bmi") both work.
FIELD_MAP = (
    (("hr",), "pulse", int),
    (("temperature", "temerature"), "temp", float),
    (("spo2",), "spo2", int),
    (("rr",), "rr", int),
    (("sbp",), "systole", int),
    (("bp_diastolic",), "diastole", int),
    (("weight",), "weight_kg", float),
    (("height",), "height_cm", float),
    (("bmi", "bm"), "bmi", float),
)
ENCOUNTER_VITALS = [entry[1] for entry in FIELD_MAP]

HOOK_PATH = "healthcare.healthcare.rwanda_vitals_prefill.prefill_vitals_on_validate"
API_PATH = "healthcare.healthcare.rwanda_vitals_prefill.get_triage_vitals"
CLIENT_SCRIPT_NAME = "Rwanda Consultation Vitals Prefill"

CLIENT_SCRIPT = """
const RW_VITAL_FIELDS = ["pulse", "temp", "spo2", "rr", "systole", "diastole", "weight_kg", "height_cm", "bmi"];

frappe.ui.form.on("Patient Encounter", {
    refresh(frm) {
        rw_prefill_vitals_from_triage(frm);
    },
});

function rw_prefill_vitals_from_triage(frm) {
    if (frm.doc.docstatus !== 0 || frm.__rw_vitals_checked || !frm.doc.patient) return;
    frm.__rw_vitals_checked = true;

    const empty = (value) => !value || Number(value) === 0;
    const nothing_recorded = RW_VITAL_FIELDS.every((field) => empty(frm.doc[field]));
    if (!(frm.is_new() || nothing_recorded)) return;

    frappe
        .xcall("healthcare.healthcare.rwanda_vitals_prefill.get_triage_vitals", {
            patient: frm.doc.patient,
            rw_triage: frm.doc.rw_triage || null,
            rw_queue: frm.doc.rw_queue || null,
            encounter_date: frm.doc.encounter_date || null,
        })
        .then((r) => {
            if (!r || !r.fields) return;
            let filled = 0;
            Object.keys(r.fields).forEach((field) => {
                if (empty(frm.doc[field])) {
                    frm.set_value(field, r.fields[field]);
                    filled += 1;
                }
            });
            if (r.rw_triage && !frm.doc.rw_triage) {
                frm.set_value("rw_triage", r.rw_triage);
            }
            if (filled) {
                frappe.show_alert({
                    message: __("Vital signs filled from triage. Check them and edit if needed."),
                    indicator: "green",
                });
            }
        });
}
"""


def _number(value, kind):
    """Return a positive number of the wanted type, or None when not recorded."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number <= 0:
        return None
    if kind is int:
        return int(number + 0.5)
    return round(number, 2)


def _is_empty(value):
    try:
        return float(value) == 0
    except (TypeError, ValueError):
        return not value


def _resolved():
    """[(triage column, encounter field, type)] using the columns that exist in the triage table."""
    found = []
    for candidates, encounter_field, kind in FIELD_MAP:
        for column in candidates:
            if frappe.db.has_column("Triage Assessment", column):
                found.append((column, encounter_field, kind))
                break
    return found


def _triage_fields():
    return ["name", "patient", "queue", "vital_signs_record", "creation"] + [entry[0] for entry in _resolved()]


def _latest(filters):
    rows = frappe.get_all(
        "Triage Assessment",
        filters=filters,
        fields=_triage_fields(),
        order_by="creation desc",
        limit_page_length=1,
    )
    return rows[0] if rows else None


def _day_range(on_date):
    day = getdate(on_date)
    return [f"{day} 00:00:00", f"{day} 23:59:59.999999"]


def find_triage(patient=None, rw_triage=None, rw_queue=None, on_date=None):
    """Find the triage record of a consultation. Three routes, in this order:

    1. the Vital Signs record linked in rw_triage (Triage Assessment.vital_signs_record);
    2. the queue entry of the visit (Triage Assessment.queue);
    3. the latest completed triage of the same patient on the same day.
    """
    if rw_triage:
        row = _latest({"vital_signs_record": rw_triage, "docstatus": ["!=", 2]})
        if row:
            return row
    if rw_queue:
        row = _latest({"queue": rw_queue, "docstatus": ["!=", 2]})
        if row:
            return row
    if patient:
        row = _latest(
            {
                "patient": patient,
                "docstatus": 1,
                "creation": ["between", _day_range(on_date or today())],
            }
        )
        if row:
            return row
    return None


def triage_values(row):
    """Patient Encounter field -> value, for every vital the triage actually recorded."""
    values = {}
    for triage_field, encounter_field, kind in _resolved():
        number = _number(row.get(triage_field), kind)
        if number is not None:
            values[encounter_field] = number
    return values


def _is_new(doc):
    checker = getattr(doc, "is_new", None)
    if callable(checker):
        return bool(checker())
    return bool(doc.get("__islocal"))


def _set(doc, fieldname, value):
    setter = getattr(doc, "set", None)
    if callable(setter):
        setter(fieldname, value)
    else:
        doc[fieldname] = value


def apply_prefill(doc):
    """Fill the empty vital fields of a draft consultation. Returns what was done ({} = nothing)."""
    if int(doc.get("docstatus") or 0) != 0:
        return {}
    if not (doc.get("patient") or doc.get("rw_triage") or doc.get("rw_queue")):
        return {}

    nothing_recorded = all(_is_empty(doc.get(field)) for field in ENCOUNTER_VITALS)
    if not (_is_new(doc) or nothing_recorded):
        return {}

    row = find_triage(
        patient=doc.get("patient"),
        rw_triage=doc.get("rw_triage"),
        rw_queue=doc.get("rw_queue"),
        on_date=doc.get("encounter_date"),
    )
    if not row:
        return {}

    filled = {}
    for fieldname, value in triage_values(row).items():
        if _is_empty(doc.get(fieldname)):
            _set(doc, fieldname, value)
            filled[fieldname] = value

    linked = False
    if row.get("vital_signs_record") and not doc.get("rw_triage"):
        _set(doc, "rw_triage", row.get("vital_signs_record"))
        linked = True

    return {"triage": row.get("name"), "filled": filled, "linked": linked}


def prefill_vitals_on_validate(doc, method=None):
    """doc_events hook (Patient Encounter, before_validate). Never blocks a save."""
    try:
        apply_prefill(doc)
    except Exception:
        frappe.log_error(title="Vitals pre-fill from triage", message=frappe.get_traceback())


@frappe.whitelist()
def get_triage_vitals(patient=None, rw_triage=None, rw_queue=None, encounter_date=None):
    """Used by the consultation form when it opens."""
    frappe.has_permission("Patient Encounter", "read", throw=True)
    row = find_triage(patient=patient, rw_triage=rw_triage, rw_queue=rw_queue, on_date=encounter_date)
    if not row:
        return {}
    return {
        "triage": row.get("name"),
        "rw_triage": row.get("vital_signs_record"),
        "fields": triage_values(row),
    }


def install_rwanda_vitals_prefill():
    """Create or refresh the form script. Safe to run on every migrate."""
    values = {
        "dt": "Patient Encounter",
        "view": "Form",
        "enabled": 1,
        "script": CLIENT_SCRIPT,
    }
    if frappe.db.exists("Client Script", CLIENT_SCRIPT_NAME):
        doc = frappe.get_doc("Client Script", CLIENT_SCRIPT_NAME)
        doc.update(values)
        doc.save(ignore_permissions=True)
    else:
        doc = frappe.get_doc({"doctype": "Client Script", "name": CLIENT_SCRIPT_NAME, "__newname": CLIENT_SCRIPT_NAME, **values})
        doc.insert(ignore_permissions=True)
    frappe.db.commit()


def selftest():
    """Read-only checks against the real site. Nothing is saved."""
    results = []

    def check(label, ok, detail=""):
        print(("PASS  " if ok else "FAIL  ") + label + (("  (" + str(detail) + ")") if detail else ""))
        results.append(bool(ok))

    def skip(label, why):
        print("SKIP  " + label + "  (" + why + ")")

    # 1. every field name used exists on the real doctypes
    encounter_meta = frappe.get_meta("Patient Encounter")
    missing_enc = [f for f in ENCOUNTER_VITALS + ["rw_triage", "rw_queue", "encounter_date"] if not encounter_meta.has_field(f)]
    check("all Patient Encounter fields exist", not missing_enc, missing_enc)
    mapped = {entry[1] for entry in _resolved()}
    unmapped = [f for f in ENCOUNTER_VITALS if f not in mapped]
    check("every vital has a column in the triage table", not unmapped, unmapped)
    missing_tri = [f for f in ("queue", "vital_signs_record", "patient", "creation") if not frappe.db.has_column("Triage Assessment", f)]
    check("triage link columns exist", not missing_tri, missing_tri)

    # 2. wiring
    hooks = (frappe.get_hooks("doc_events") or {}).get("Patient Encounter") or {}
    registered = hooks.get("before_validate") or []
    if isinstance(registered, str):
        registered = [registered]
    check("before_validate hook registered", HOOK_PATH in registered, registered)

    script = frappe.db.get_value("Client Script", CLIENT_SCRIPT_NAME, ["enabled", "dt", "view", "script"], as_dict=True)
    check(
        "form script installed and enabled",
        bool(script) and script.enabled and script.dt == "Patient Encounter" and script.view == "Form" and API_PATH in (script.script or ""),
    )

    # 3. behaviour, on real triage data (read-only)
    rows = frappe.get_all(
        "Triage Assessment",
        filters={"docstatus": 1, "vital_signs_record": ["is", "set"], "hr": [">", 0]},
        fields=_triage_fields(),
        order_by="creation desc",
        limit_page_length=1,
    )
    if not rows:
        skip("behaviour checks", "no submitted triage with vitals on this site")
        return _finish(results)
    triage = rows[0]
    expected = triage_values(triage)
    check("triage has values to copy", len(expected) > 0, expected)

    # route 1: rw_triage -> Vital Signs record -> Triage Assessment
    doc = frappe._dict(docstatus=0, patient=triage.patient, rw_triage=triage.vital_signs_record, pulse=0, systole=0)
    result = apply_prefill(doc)
    check("route 1 (linked Vital Signs record) fills", all(doc.get(k) == v for k, v in expected.items()), result.get("filled"))

    # route 3: same patient, same day, no link
    day = str(getdate(triage.creation))
    latest_same_day = _latest({"patient": triage.patient, "docstatus": 1, "creation": ["between", _day_range(day)]})
    doc = frappe._dict(docstatus=0, patient=triage.patient, encounter_date=day)
    result = apply_prefill(doc)
    check(
        "route 3 (same patient, same day) fills and links the triage",
        bool(result) and doc.get("pulse") == _number(latest_same_day.get("hr"), int) and doc.get("rw_triage") == latest_same_day.get("vital_signs_record"),
        result.get("triage"),
    )

    # route 2: queue entry
    queued = frappe.get_all(
        "Triage Assessment",
        filters={"queue": ["is", "set"], "docstatus": ["!=", 2], "hr": [">", 0]},
        fields=["queue"],
        order_by="creation desc",
        limit_page_length=1,
    )
    if queued:
        by_queue = _latest({"queue": queued[0].queue, "docstatus": ["!=", 2]})
        doc = frappe._dict(docstatus=0, rw_queue=queued[0].queue)
        apply_prefill(doc)
        check("route 2 (queue entry) fills", doc.get("pulse") == _number(by_queue.get("hr"), int))
    else:
        skip("route 2 (queue entry)", "no triage with a queue entry on this site")

    # typed values are never overwritten (new form, partly typed)
    doc = frappe._dict(docstatus=0, patient=triage.patient, rw_triage=triage.vital_signs_record, pulse=99, __islocal=1)
    apply_prefill(doc)
    check("typed pulse kept, empty fields filled", doc.get("pulse") == 99 and doc.get("systole") == expected.get("systole", doc.get("systole")))

    # a saved consultation that already has vitals is left alone
    doc = frappe._dict(docstatus=0, patient=triage.patient, rw_triage=triage.vital_signs_record, pulse=70, name="X")
    check("consultation that already has vitals is untouched", apply_prefill(doc) == {} and not doc.get("systole"))

    # submitted consultation is left alone
    doc = frappe._dict(docstatus=1, patient=triage.patient, rw_triage=triage.vital_signs_record)
    check("submitted consultation is untouched", apply_prefill(doc) == {} and not doc.get("pulse"))

    # nothing to find
    doc = frappe._dict(docstatus=0, patient="NO-SUCH-PATIENT", encounter_date=day)
    check("no triage record: nothing filled, no error", apply_prefill(doc) == {} and not doc.get("pulse"))

    # the real hook on a real, unsaved document
    encounter = frappe.new_doc("Patient Encounter")
    encounter.patient = triage.patient
    encounter.rw_triage = triage.vital_signs_record
    prefill_vitals_on_validate(encounter)
    check("hook fills a new Patient Encounter document", encounter.pulse == expected.get("pulse"), encounter.pulse)

    # the form API
    api = get_triage_vitals(patient=triage.patient, rw_triage=triage.vital_signs_record)
    check("form API returns the triage values", api.get("fields") == expected, api.get("triage"))

    # number rules
    check("SpO2 96.5 rounds to 97", _number(96.5, int) == 97)
    check("zero and blank mean not recorded", _number(0, int) is None and _number(None, float) is None and _number("", int) is None)

    return _finish(results)


def _finish(results):
    failed = results.count(False)
    print("ALL PASS" if not failed else f"{failed} CHECK(S) FAILED")
    return not failed
