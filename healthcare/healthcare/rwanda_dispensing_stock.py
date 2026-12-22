"""Rwanda stock management, Phase D: releasing medicines to the patient.

Releasing = submitting the Medication Dispensing record (button "Release Medicines"):
  * every paid, available line is issued from the Pharmacy store by ONE stock issue
  * batches are taken earliest-expiry first, expired batches are never used
  * each line records the batches and quantity actually released; the stock issue links back to the record
  * if the shelf holds less than prescribed, the release is refused unless "Release what is available" is ticked
  * the record becomes Collected / Dispensed and the pharmacy queue entry is Completed
Cancelling the record (Stock Manager only, with a reason written first) cancels the stock issue, so the
medicines are back on the shelf.

    bench --site SITE execute healthcare.healthcare.rwanda_dispensing_stock.selftest
"""
import json

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, now_datetime, nowdate

RELEASER = "Pharmacist"
APPROVER = "Stock Manager"
SCRIPT_NAME = "Rwanda Medication Dispensing Release"

CUSTOM_FIELDS = {
    "Medication Dispensing": [
        {"fieldname": "rw_release_section", "fieldtype": "Section Break", "label": "Stock release",
         "insert_after": "notes"},
        {"fieldname": "rw_allow_partial", "fieldtype": "Check", "label": "Release what is available (the rest is owed)",
         "insert_after": "rw_release_section"},
        {"fieldname": "rw_stock_entry", "fieldtype": "Link", "options": "Stock Entry", "label": "Stock issue",
         "read_only": 1, "no_copy": 1, "insert_after": "rw_allow_partial"},
        {"fieldname": "rw_reversal_reason", "fieldtype": "Small Text", "label": "Reason for reversing the release",
         "allow_on_submit": 1, "no_copy": 1, "insert_after": "rw_stock_entry"},
    ],
    "Dispensing Line": [
        {"fieldname": "rw_released_qty", "fieldtype": "Float", "label": "Released", "read_only": 1, "no_copy": 1,
         "insert_after": "quantity"},
        {"fieldname": "rw_batches", "fieldtype": "Small Text", "label": "Batches released", "read_only": 1,
         "no_copy": 1, "in_list_view": 1, "columns": 2, "insert_after": "rw_released_qty"},
    ],
    "Stock Entry": [
        {"fieldname": "rw_dispensing", "fieldtype": "Link", "options": "Medication Dispensing",
         "label": "Dispensed for", "read_only": 1, "no_copy": 1, "insert_after": "rw_return_reason"},
    ],
}

PERMISSIONS = {
    "Pharmacist": {"Medication Dispensing": ("read", "write", "submit"), "Dispensing Line": ("read",)},
    "Stock Manager": {"Medication Dispensing": ("read", "write", "submit", "cancel")},
}

CLIENT_SCRIPT = r"""
frappe.ui.form.on("Medication Dispensing", {
  refresh(frm) {
    if (frm.is_new() || frm.doc.docstatus !== 0 || frm.doc.collected_status === "Outside") return;
    frm.add_custom_button(__("Release Medicines"), () => {
      frappe.call({
        method: "healthcare.healthcare.rwanda_dispensing_stock.release_preview",
        args: { dispensing: frm.doc.name }, freeze: true,
      }).then((r) => {
        const p = r.message || {};
        const esc = frappe.utils.escape_html;
        let html = "";
        if ((p.problems || []).length) {
          html += '<div class="text-danger" style="margin-bottom:8px">' +
            p.problems.map((x) => esc(x)).join("<br>") + "</div>";
        }
        html += '<table class="table table-bordered"><tr><th>Medicine</th><th>Qty</th><th>Taken from</th></tr>';
        (p.rows || []).forEach((x) => {
          const note = x.short ? ' <span class="text-danger">(short by ' + x.short + ")</span>" : "";
          html += "<tr><td>" + esc(x.medicine) + "</td><td>" + x.released + " of " + x.wanted + note +
            "</td><td>" + esc(x.batches || "-") + "</td></tr>";
        });
        html += "</table>";
        const hasShort = (p.rows || []).some((x) => x.short);
        const fields = [{ fieldtype: "HTML", fieldname: "body", options: html }];
        if (hasShort) {
          fields.push({ fieldtype: "Check", fieldname: "partial", label: __("Release what is available (the rest is owed)"),
            default: frm.doc.rw_allow_partial ? 1 : 0 });
        }
        const d = new frappe.ui.Dialog({
          title: __("Release medicines"), fields: fields, primary_action_label: __("Release"),
          primary_action(values) {
            if ((p.problems || []).length) { d.hide(); return; }
            d.hide();
            const go = () => frm.savesubmit();
            if (hasShort) { frm.set_value("rw_allow_partial", values.partial ? 1 : 0).then(go); } else { go(); }
          },
        });
        d.show();
      });
    }).addClass("btn-primary");
  },
});
"""


# --------------------------------------------------------------------------- setup (every migrate)
def install_rwanda_dispensing_stock():
    """Safe to run on every migrate."""
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    from frappe.permissions import add_permission, update_permission_property

    create_custom_fields(CUSTOM_FIELDS, update=True)
    for role, docs in PERMISSIONS.items():
        if not frappe.db.exists("Role", role):
            continue
        for doctype, rights in docs.items():
            add_permission(doctype, role, 0)
            for right in rights:
                update_permission_property(doctype, role, 0, right, 1)
    if frappe.db.exists("Client Script", SCRIPT_NAME):
        doc = frappe.get_doc("Client Script", SCRIPT_NAME)
        if doc.script != CLIENT_SCRIPT or not doc.enabled:
            doc.script, doc.enabled = CLIENT_SCRIPT, 1
            doc.save(ignore_permissions=True)
    else:
        frappe.get_doc({"doctype": "Client Script", "name": SCRIPT_NAME, "dt": "Medication Dispensing",
                        "view": "Form", "enabled": 1, "script": CLIENT_SCRIPT}).insert(ignore_permissions=True)
    install_owed_script()


# --------------------------------------------------------------------------- the plan (pure, tested)
def plan_release(lines, batches, today):
    """lines: [{"idx", "item", "qty"}]; batches: {item: [{"batch", "qty", "expiry"}]}.
    Earliest expiry first; expired batches (expiry on or before today) are never used; a batch is shared
    out across lines in order. Returns (rows, short): rows = [{"idx","item","batch","qty","expiry"}],
    short = [{"idx","item","wanted","got"}]."""
    left = {}
    for item, bl in batches.items():
        usable = [dict(b) for b in bl if flt(b["qty"]) > 0 and (not b.get("expiry") or b["expiry"] > today)]
        usable.sort(key=lambda b: (b.get("expiry") is None, b.get("expiry") or today, b["batch"]))
        left[item] = usable
    rows, short = [], []
    for ln in lines:
        need = flt(ln["qty"])
        for b in left.get(ln["item"], []):
            if need <= 0:
                break
            take = min(need, flt(b["qty"]))
            if take > 0:
                rows.append({"idx": ln["idx"], "item": ln["item"], "batch": b["batch"], "qty": take,
                             "expiry": b.get("expiry")})
                b["qty"] = flt(b["qty"]) - take
                need -= take
        if need > 1e-9:
            short.append({"idx": ln["idx"], "item": ln["item"], "wanted": flt(ln["qty"]),
                          "got": flt(ln["qty"]) - need})
    return rows, short


def _pharmacy():
    from healthcare.healthcare.rwanda_distribution import PHARMACY, _wh

    return _wh(PHARMACY)


def _batches_for(items, warehouse):
    from erpnext.stock.doctype.batch.batch import get_batch_qty

    out = {}
    for item in set(items):
        got = get_batch_qty(item_code=item, warehouse=warehouse) or []
        names = [g.get("batch_no") for g in got if g.get("batch_no")]
        exp = {}
        if names:
            exp = {b.name: b.expiry_date for b in frappe.get_all(
                "Batch", filters={"name": ["in", names]}, fields=["name", "expiry_date"])}
        out[item] = [{"batch": g["batch_no"], "qty": flt(g.get("qty")),
                      "expiry": getdate(exp[g["batch_no"]]) if exp.get(g["batch_no"]) else None}
                     for g in got if g.get("batch_no")]
    return out


def _build(doc):
    """(rows, short, problems, lines) for a dispensing record."""
    lines = [l for l in doc.dispensing_lines if l.availability == "Available"]
    problems = []
    if not lines:
        problems.append("There is nothing to release: no line is marked Available.")
    unpaid = [l.medicine_name for l in lines if l.paid_status != "Paid"]
    if unpaid:
        problems.append("Not paid yet: %s." % ", ".join(unpaid))
    plan_lines = [{"idx": l.idx, "item": l.drug_code, "qty": l.quantity} for l in lines]
    rows, short = plan_release(plan_lines, _batches_for([l["item"] for l in plan_lines], _pharmacy()),
                               getdate(nowdate()))
    return rows, short, problems, lines


def usable_stock(item_code, warehouse):
    """Quantity that can really be dispensed: for batch items, only batches that have not expired."""
    if not frappe.db.get_value("Item", item_code, "has_batch_no"):
        return flt(frappe.db.sql(
            "select sum(actual_qty) from `tabBin` where item_code = %s and warehouse = %s",
            (item_code, warehouse))[0][0])
    today = getdate(nowdate())
    return sum(b["qty"] for b in _batches_for([item_code], warehouse)[item_code]
               if b["qty"] > 0 and (not b["expiry"] or b["expiry"] > today))


# --------------------------------------------------------------------------- hooks
def before_submit(doc, method=None):
    if doc.collected_status == "Outside":
        return
    roles = frappe.get_roles()
    if RELEASER not in roles and APPROVER not in roles:
        frappe.throw(_("Only a Pharmacist can release medicines."), frappe.PermissionError)
    rows, short, problems, lines = _build(doc)
    if problems:
        frappe.throw("<br>".join(problems), title=_("Cannot release"))
    if short and not doc.get("rw_allow_partial"):
        names = {l.idx: l.medicine_name for l in lines}
        frappe.throw(_("Not enough usable stock (expired batches do not count): {0}. "
                       "Tick 'Release what is available' to release the rest later.").format(
            "; ".join("%s needs %s, %s available" % (names[s["idx"]], s["wanted"], s["got"]) for s in short)),
            title=_("Short of stock"))
    if not rows:
        frappe.throw(_("No usable stock for any line."), title=_("Short of stock"))
    doc.flags.rw_plan = rows
    doc.collected_status = "Collected"
    doc.collected_at = now_datetime()
    doc.collected_by = frappe.session.user
    doc.pharmacy_queue_status = "Completed"
    doc.overall_status = "Dispensed"


def on_submit(doc, method=None):
    rows = doc.flags.get("rw_plan")
    if not rows:
        return
    warehouse = _pharmacy()
    se = frappe.get_doc({
        "doctype": "Stock Entry", "stock_entry_type": "Material Issue", "purpose": "Material Issue",
        "from_warehouse": warehouse, "rw_dispensing": doc.name,
        "remarks": "Dispensed to %s (%s)" % (doc.patient_name, doc.name),
        "items": [{"item_code": r["item"], "qty": r["qty"], "s_warehouse": warehouse, "batch_no": r["batch"],
                   "use_serial_batch_fields": 1, "allow_zero_valuation_rate": 1} for r in rows]})
    se.insert(ignore_permissions=True)
    se.submit()
    by_line = {}
    for r in rows:
        by_line.setdefault(r["idx"], []).append(r)
    for l in doc.dispensing_lines:
        got = by_line.get(l.idx, [])
        frappe.db.set_value("Dispensing Line", l.name, {
            "rw_released_qty": sum(r["qty"] for r in got),
            "rw_batches": ", ".join("%s x%s (exp %s)" % (r["batch"], r["qty"], r["expiry"] or "-") for r in got),
        })
    frappe.db.set_value("Medication Dispensing", doc.name, "rw_stock_entry", se.name)


def on_cancel(doc, method=None):
    if not doc.get("rw_stock_entry"):
        return
    if APPROVER not in frappe.get_roles():
        frappe.throw(_("Only a Stock Manager can reverse a release."), frappe.PermissionError)
    reason = (doc.get("rw_reversal_reason") or "").strip()
    if not reason:
        frappe.throw(_("Write the reason for reversing the release first, save it, then cancel."))
    se = frappe.get_doc("Stock Entry", doc.rw_stock_entry)
    if se.docstatus == 1:
        se.cancel()
    for name in (doc.get("rw_owed_entries") or "").replace(",", " ").split():
        extra = frappe.get_doc("Stock Entry", name)
        if extra.docstatus == 1:
            extra.cancel()
    doc.add_comment("Info", "Release reversed, medicines returned to the Pharmacy: %s" % reason)


@frappe.whitelist()
def release_preview(dispensing):
    doc = frappe.get_doc("Medication Dispensing", dispensing)
    doc.check_permission("read")
    rows, short, problems, lines = _build(doc)
    shorts = {s["idx"]: s for s in short}
    out = []
    for l in lines:
        got = [r for r in rows if r["idx"] == l.idx]
        released = sum(r["qty"] for r in got)
        out.append({"medicine": l.medicine_name, "wanted": flt(l.quantity), "released": released,
                    "short": flt(l.quantity) - released if l.idx in shorts else 0,
                    "batches": ", ".join("%s x%s (exp %s)" % (r["batch"], r["qty"], r["expiry"] or "-")
                                         for r in got)})
    return {"rows": out, "problems": problems}


# --------------------------------------------------------------------------- self test
def selftest():
    """Releases and reverses dummy dispensing records inside a transaction that is rolled back."""
    pharmacy = _pharmacy()
    item = frappe.db.get_value("Item", {"has_batch_no": 1, "item_group": "Drug", "disabled": 0}, "name")
    enc = frappe.db.get_value("Patient Encounter", {}, ["name", "patient", "patient_name"], as_dict=True)
    assert item and enc, "need a batch-tracked medicine and at least one Patient Encounter"
    results = []

    def check(name, ok, why=""):
        results.append((name, bool(ok), why))

    def qty():
        return flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": pharmacy}, "actual_qty"))

    def receive(batch, days, n):
        se = frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Receipt",
                             "purpose": "Material Receipt", "to_warehouse": pharmacy, "rw_receipt_type": "Opening Stock",
                             "items": [{"item_code": item, "qty": n, "t_warehouse": pharmacy, "basic_rate": 5,
                                        "rw_batch_no": batch, "rw_expiry_date": str(add_days(nowdate(), days))}]})
        se.insert(ignore_permissions=True)
        se.submit()

    def dispensing(n, paid=True, partial=0):
        d = frappe.get_doc({
            "doctype": "Medication Dispensing", "patient": enc.patient, "patient_name": enc.patient_name,
            "patient_encounter": enc.name, "visit_date": nowdate(), "rw_allow_partial": partial,
            "dispensing_lines": [{"medicine_name": "selftest", "drug_code": item, "quantity": n,
                                  "availability": "Available", "invoiced": 1 if paid else 0,
                                  "paid_status": "Paid" if paid else "Not Paid"}]})
        d.insert(ignore_permissions=True)
        return d

    def refused(name, fn, word):
        frappe.db.savepoint("rw_refused")
        try:
            fn()
            check(name, False, "was accepted")
        except Exception as e:
            frappe.db.rollback(save_point="rw_refused")
            check(name, word.lower() in str(e).lower(), str(e)[:100])

    try:
        start = qty()
        receive("RL-EARLY", 200, 5)
        receive("RL-LATE", 500, 20)
        d = dispensing(8)
        d.submit()
        d.reload()
        lines = d.dispensing_lines
        check("release submits, stock issue made", bool(d.rw_stock_entry) and qty() == start + 17, "qty=%s" % qty())
        check("earliest expiry first, then the next batch", "RL-EARLY x5" in (lines[0].rw_batches or "")
              and "RL-LATE x3" in (lines[0].rw_batches or ""), lines[0].rw_batches)
        check("record Collected / Dispensed / queue Completed", d.collected_status == "Collected"
              and d.overall_status == "Dispensed" and d.pharmacy_queue_status == "Completed",
              "%s %s %s" % (d.collected_status, d.overall_status, d.pharmacy_queue_status))
        check("stock issue links back to the record", frappe.db.get_value("Stock Entry", d.rw_stock_entry,
                                                                           "rw_dispensing") == d.name)

        refused("unpaid line is refused", lambda: dispensing(1, paid=False).submit(), "not paid")
        refused("short stock is refused", lambda: dispensing(100).submit(), "not enough usable stock")
        before = qty()
        p = dispensing(100, partial=1)
        p.submit()
        p.reload()
        given = flt(p.dispensing_lines[0].rw_released_qty)
        check("partial release gives what exists", given > 0 and qty() == before - given,
              "released=%s before=%s now=%s" % (given, before, qty()))

        d2 = frappe.get_doc("Medication Dispensing", d.name)
        refused("reversal needs a reason", d2.cancel, "reason for reversing")
        d2 = frappe.get_doc("Medication Dispensing", d.name)
        d2.db_set("rw_reversal_reason", "selftest")
        before = qty()
        d2.cancel()
        check("reversal puts the medicines back", qty() == before + 8, "before=%s now=%s" % (before, qty()))
    except Exception:
        import traceback
        results.append(("run stopped", False, traceback.format_exc()[-700:]))
    frappe.db.rollback()
    bad = 0
    for name, ok, why in results:
        print("%s  %s %s" % ("PASS" if ok else "FAIL", name, why))
        bad += 0 if ok else 1
    print("ALL PASS (rolled back, nothing saved)" if not bad else "%d FAILED" % bad)



# --------------------------------------------------------------------------- owed medicines (Phase D4)
OWED_FIELDS = {
    "Medication Dispensing": [
        {"fieldname": "rw_owed_entries", "fieldtype": "Small Text", "label": "Stock issues for owed medicines",
         "read_only": 1, "allow_on_submit": 1, "no_copy": 1, "insert_after": "rw_stock_entry"},
    ],
}

OWED_SCRIPT_NAME = "Rwanda Medication Dispensing Owed"
OWED_SCRIPT = r"""
frappe.ui.form.on("Medication Dispensing", {
  refresh(frm) {
    if (frm.doc.docstatus !== 1 || frm.doc.collected_status === "Outside") return;
    const owed = (frm.doc.dispensing_lines || []).filter(
      (l) => l.availability === "Available" && (l.quantity || 0) - (l.rw_released_qty || 0) > 0.000001);
    if (!owed.length) return;
    frm.dashboard.add_comment(
      __("Owed to the patient: ") + owed.map((l) => l.medicine_name + " x" +
        ((l.quantity || 0) - (l.rw_released_qty || 0))).join(", "), "orange", true);
    frm.add_custom_button(__("Release Owed Medicines"), () => {
      frappe.confirm(__("Issue the owed medicines from the Pharmacy now?"), () => {
        frappe.call({
          method: "healthcare.healthcare.rwanda_dispensing_stock.release_owed",
          args: { dispensing: frm.doc.name }, freeze: true,
        }).then((r) => { frappe.show_alert({ message: (r.message || {}).message, indicator: "green" }); frm.reload_doc(); });
      });
    }).addClass("btn-primary");
  },
});
"""


def install_owed_script():
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    create_custom_fields(OWED_FIELDS, update=True)
    if frappe.db.exists("Client Script", OWED_SCRIPT_NAME):
        doc = frappe.get_doc("Client Script", OWED_SCRIPT_NAME)
        if doc.script != OWED_SCRIPT or not doc.enabled:
            doc.script, doc.enabled = OWED_SCRIPT, 1
            doc.save(ignore_permissions=True)
    else:
        frappe.get_doc({"doctype": "Client Script", "name": OWED_SCRIPT_NAME, "dt": "Medication Dispensing",
                        "view": "Form", "enabled": 1, "script": OWED_SCRIPT}).insert(ignore_permissions=True)


def _owed_plan(doc):
    lines = [l for l in doc.dispensing_lines
             if l.availability == "Available" and flt(l.quantity) - flt(l.rw_released_qty) > 1e-9]
    plan_lines = [{"idx": l.idx, "item": l.drug_code, "qty": flt(l.quantity) - flt(l.rw_released_qty)} for l in lines]
    rows, short = plan_release(plan_lines, _batches_for([p["item"] for p in plan_lines], _pharmacy()),
                               getdate(nowdate()))
    return rows, short, lines


@frappe.whitelist()
def release_owed(dispensing):
    """Issue what was owed after a partial release, as far as the shelf allows."""
    doc = frappe.get_doc("Medication Dispensing", dispensing)
    doc.check_permission("read")
    roles = frappe.get_roles()
    if RELEASER not in roles and APPROVER not in roles:
        frappe.throw(_("Only a Pharmacist can release medicines."), frappe.PermissionError)
    if doc.docstatus != 1 or doc.collected_status == "Outside":
        frappe.throw(_("Only a released (submitted) dispensing record can have owed medicines."))
    rows, short, lines = _owed_plan(doc)
    if not lines:
        frappe.throw(_("Nothing is owed on this record."))
    if not rows:
        frappe.throw(_("There is still no usable stock for the owed medicines."), title=_("Short of stock"))
    warehouse = _pharmacy()
    se = frappe.get_doc({
        "doctype": "Stock Entry", "stock_entry_type": "Material Issue", "purpose": "Material Issue",
        "from_warehouse": warehouse, "rw_dispensing": doc.name,
        "remarks": "Owed medicines for %s (%s)" % (doc.patient_name, doc.name),
        "items": [{"item_code": r["item"], "qty": r["qty"], "s_warehouse": warehouse, "batch_no": r["batch"],
                   "use_serial_batch_fields": 1, "allow_zero_valuation_rate": 1} for r in rows]})
    se.insert(ignore_permissions=True)
    se.submit()
    by_line = {}
    for r in rows:
        by_line.setdefault(r["idx"], []).append(r)
    for l in doc.dispensing_lines:
        got = by_line.get(l.idx, [])
        if not got:
            continue
        text = ", ".join("%s x%s (exp %s)" % (r["batch"], r["qty"], r["expiry"] or "-") for r in got)
        frappe.db.set_value("Dispensing Line", l.name, {
            "rw_released_qty": flt(l.rw_released_qty) + sum(r["qty"] for r in got),
            "rw_batches": ((l.rw_batches + "; ") if l.rw_batches else "") + text})
    frappe.db.set_value("Medication Dispensing", doc.name, "rw_owed_entries",
                        ((doc.get("rw_owed_entries") or "") + " " + se.name).strip())
    doc.add_comment("Info", "Owed medicines released with stock issue %s" % se.name)
    left = len(short)
    return {"message": _("Released. Still owed: {0} line(s).").format(left) if left else _("All owed medicines released."),
            "stock_entry": se.name, "still_owed": left}


def owed_report():
    """Console list of everything still owed to patients."""
    rows = frappe.db.sql("""
        select d.name, d.patient_name, d.visit_date, l.medicine_name, l.quantity, ifnull(l.rw_released_qty, 0)
        from `tabMedication Dispensing` d join `tabDispensing Line` l on l.parent = d.name
        where d.docstatus = 1 and d.collected_status != 'Outside' and l.availability = 'Available'
          and l.quantity - ifnull(l.rw_released_qty, 0) > 0.000001
        order by d.visit_date""")
    print("== Owed medicines: %d line(s) ==" % len(rows))
    for r in rows:
        print("%s  %s  %s  %s  owed %s of %s" % (r[0], r[2], r[1], r[3], r[4] - r[5], r[4]))
