"""Rwanda stock management, Phase C: distribution inside the facility.

    Main Store  --(Pharmacy requests)-->  Pharmacy (Dispensary)  --(unit requests)-->  unit stores
                                          <---------- returns, with a reason ----------

* A unit raises a Material Request to the Pharmacy; the Pharmacy raises one to the Main Store.
  Anyone allowed may save a request; only a Stock Manager can submit (approve) it.
* The sender issues from the approved request. Stock leaves the sender at once and waits in
  "Goods In Transit" until the receiver confirms (ERPNext "in transit" entries).
* Each store can only be issued from by its own role: Store Keeper (Main Store), Pharmacist (Pharmacy),
  Nurse (unit stores). A Stock Manager can do all of it.
* Returns (unit -> Pharmacy, Pharmacy -> Main Store) need a reason.

    bench --site SITE execute healthcare.healthcare.rwanda_distribution.selftest
"""
import frappe
from frappe import _
from frappe.utils import add_days, flt, nowdate

MAIN = "Main Store"
PHARMACY = "Pharmacy"
TRANSIT = "Goods In Transit"
APPROVER = "Stock Manager"
ISSUER_ROLE = {"main": "Store Keeper", "pharmacy": "Pharmacist", "unit": "Nurse"}
RETURN_REASONS = "\nExpired\nDamaged\nNot needed any more\nWrong item\nOther"

# (who asks, who supplies)
REQUEST_ROUTES = {("unit", "pharmacy"), ("pharmacy", "main")}
TRANSFER_ROUTES = {("main", "pharmacy"), ("pharmacy", "unit")}
RETURN_ROUTES = {("unit", "pharmacy"), ("pharmacy", "main")}

CUSTOM_FIELDS = {
    "Material Request": [
        {"fieldname": "rw_urgency", "fieldtype": "Select", "label": "Urgency",
         "options": "Routine\nUrgent", "default": "Routine", "insert_after": "schedule_date"},
        {"fieldname": "rw_request_reason", "fieldtype": "Small Text", "label": "Reason for the request",
         "insert_after": "rw_urgency"},
    ],
    "Stock Entry": [
        {"fieldname": "rw_is_return", "fieldtype": "Check", "label": "This is a return", "read_only": 1,
         "insert_after": "rw_discrepancy_note"},
        {"fieldname": "rw_return_reason", "fieldtype": "Select", "label": "Reason for the return",
         "options": RETURN_REASONS, "depends_on": "eval:doc.rw_is_return", "insert_after": "rw_is_return"},
    ],
}

# role -> {doctype: rights}
PERMISSIONS = {
    "Nurse": {"Material Request": ("read", "write", "create"), "Item": ("read",), "Warehouse": ("read",),
              "Batch": ("read",), "Bin": ("read",), "Stock Entry": ("read", "write", "create", "submit")},
    "Pharmacist": {"Material Request": ("read", "write", "create"), "Stock Entry": ("read", "write", "create", "submit"),
                   "Item": ("read",), "Warehouse": ("read",), "Batch": ("read",), "Bin": ("read",),
                   "Item Price": ("read",)},
    "Store Keeper": {"Material Request": ("read", "write", "create"), "Stock Entry": ("read", "write", "create", "submit"),
                     "Item": ("read",), "Warehouse": ("read",), "Batch": ("read",), "Bin": ("read",),
                     "Supplier": ("read",), "Item Price": ("read",)},
}


# --------------------------------------------------------------------------- setup (every migrate)
def _abbr():
    return frappe.db.get_value("Company", {}, "abbr")


def _wh(base):
    return "%s - %s" % (base, _abbr())


def install_rwanda_distribution():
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
    transit = _wh(TRANSIT)
    if frappe.db.exists("Warehouse", transit):
        for name in _store_names():
            if frappe.db.get_value("Warehouse", name, "default_in_transit_warehouse") != transit:
                frappe.db.set_value("Warehouse", name, "default_in_transit_warehouse", transit)


def _unit_stores():
    return {w for w in frappe.get_all("Healthcare Service Unit", filters={"warehouse": ["is", "set"]}, pluck="warehouse")
            if w and w != _wh(PHARMACY)}


def _store_names():
    return [_wh(MAIN), _wh(PHARMACY)] + sorted(_unit_stores())


# --------------------------------------------------------------------------- the rules (pure, tested)
def kind(warehouse, main, pharmacy, transit, units):
    if warehouse == main:
        return "main"
    if warehouse == pharmacy:
        return "pharmacy"
    if warehouse == transit:
        return "transit"
    if warehouse in units:
        return "unit"
    return "other"


def request_route_error(asker, supplier):
    """Message if a request from <asker> to <supplier> is not allowed, else None."""
    if (asker, supplier) not in REQUEST_ROUTES:
        return ("A unit requests from the Pharmacy, and the Pharmacy requests from the Main Store "
                "(asked: %s from %s)." % (asker, supplier))


def transfer_route_error(src, dst):
    """For a direct transfer. Returns (error, is_return)."""
    if (src, dst) in TRANSFER_ROUTES:
        return None, False
    if (src, dst) in RETURN_ROUTES:
        return None, True
    return "Stock cannot move from %s to %s here. Allowed: Main Store to Pharmacy to a unit, and returns back." % (src, dst), False


def role_error(store_kind, roles):
    need = ISSUER_ROLE.get(store_kind)
    if need and need not in roles and APPROVER not in roles:
        return "Only %s (or a Stock Manager) can issue from this store." % need


def _ctx():
    return (_wh(MAIN), _wh(PHARMACY), _wh(TRANSIT), _unit_stores())


# --------------------------------------------------------------------------- hooks
def validate_request(doc, method=None):
    """Material Request: only the allowed routes."""
    main, pharmacy, transit, units = _ctx()
    if doc.material_request_type == "Purchase":
        for row in doc.items:
            if (row.get("warehouse") or doc.get("set_warehouse")) not in (main, None, ""):
                frappe.throw(_("Row {0}: purchases are ordered for the Main Store only.").format(row.idx))
        return
    if doc.material_request_type != "Material Transfer":
        frappe.throw(_("Only Material Transfer (from another store) and Purchase requests are used here."))
    for row in doc.items:
        to_wh = row.get("warehouse") or doc.get("set_warehouse")
        asker = kind(to_wh, main, pharmacy, transit, units)
        if not row.get("from_warehouse") and not doc.get("set_from_warehouse"):
            row.from_warehouse = {"unit": pharmacy, "pharmacy": main}.get(asker)
            if row.from_warehouse and asker == "unit":
                doc.set_from_warehouse = pharmacy
            elif row.from_warehouse and asker == "pharmacy":
                doc.set_from_warehouse = main
        src = row.get("from_warehouse") or doc.get("set_from_warehouse")
        err = request_route_error(asker, kind(src, main, pharmacy, transit, units))
        if err:
            frappe.throw(_("Row {0}: {1}").format(row.idx, err))


def require_approver(doc, method=None):
    if APPROVER not in frappe.get_roles():
        frappe.throw(_("Only a Stock Manager can approve (submit) a stock request."), frappe.PermissionError)


def validate_transfer(doc, method=None):
    if doc.get("purpose") != "Material Transfer":
        return
    main, pharmacy, transit, units = _ctx()
    roles = frappe.get_roles()
    is_return = False
    for row in doc.items:
        src = kind(row.get("s_warehouse"), main, pharmacy, transit, units)
        dst = kind(row.get("t_warehouse"), main, pharmacy, transit, units)
        err = role_error(src, roles)
        if err and src != "transit":
            frappe.throw(_("Row {0}: {1}").format(row.idx, err))
        if "transit" in (src, dst):
            continue
        err, ret = transfer_route_error(src, dst)
        if err:
            frappe.throw(_("Row {0}: {1}").format(row.idx, err))
        is_return = is_return or ret
    doc.rw_is_return = 1 if is_return else 0
    if is_return and not doc.get("rw_return_reason"):
        frappe.throw(_("Say why the stock is being returned (Reason for the return)."))


# --------------------------------------------------------------------------- self test
def selftest():
    """Walks one request through the whole route inside a transaction, then rolls everything back."""
    from erpnext.stock.doctype.material_request.material_request import make_in_transit_stock_entry
    from erpnext.stock.doctype.stock_entry.stock_entry import make_stock_in_entry

    main, pharmacy, transit, units = _ctx()
    assert units, "no unit store is linked to a service unit"
    unit = sorted(units)[0]
    item = frappe.db.get_value("Item", {"has_batch_no": 1, "item_group": "Drug", "disabled": 0}, "name")
    assert item, "no medicine with batch tracking"
    results = []

    def check(name, ok, why=""):
        results.append((name, bool(ok), why))

    def qty(wh):
        return flt(frappe.db.get_value("Bin", {"item_code": item, "warehouse": wh}, "actual_qty"))

    def batches(se):
        out = []
        for r in se.items:
            if r.serial_and_batch_bundle:
                out += frappe.get_all("Serial and Batch Entry", filters={"parent": r.serial_and_batch_bundle},
                                      fields=["batch_no", "qty"])
        return [(b.batch_no, abs(flt(b.qty))) for b in out]

    def receipt(batch, days):
        se = frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Receipt",
                             "purpose": "Material Receipt", "to_warehouse": main, "rw_receipt_type": "RMS Delivery",
                             "items": [{"item_code": item, "qty": 50, "t_warehouse": main, "basic_rate": 5,
                                        "rw_batch_no": batch, "rw_expiry_date": str(add_days(nowdate(), days))}]})
        se.insert(ignore_permissions=True)
        se.submit()

    def request(to_wh, from_wh, n):
        mr = frappe.get_doc({"doctype": "Material Request", "material_request_type": "Material Transfer",
                             "schedule_date": add_days(nowdate(), 1), "set_warehouse": to_wh,
                             "set_from_warehouse": from_wh,
                             "items": [{"item_code": item, "qty": n, "warehouse": to_wh, "from_warehouse": from_wh,
                                        "schedule_date": add_days(nowdate(), 1)}]})
        mr.insert(ignore_permissions=True)
        mr.submit()
        return mr

    def move(mr, step):
        out = make_in_transit_stock_entry(mr.name, transit)
        out.insert(ignore_permissions=True)
        out.submit()
        print("  %s: rows %s" % (step, [(r.s_warehouse, r.t_warehouse, r.qty) for r in out.items]))
        got = frappe.get_doc("Stock Entry", out.name)
        enter = make_stock_in_entry(out.name)
        enter.insert(ignore_permissions=True)
        before = [(r.s_warehouse, r.t_warehouse) for r in enter.items]
        enter.submit()
        print("  %s receive: rows %s" % (step, before))
        return got

    try:
        receipt("ST-LATE", 500)
        receipt("ST-EARLY", 200)
        check("two batches received into the Main Store", qty(main) >= 100, "main=%s" % qty(main))

        mr1 = request(pharmacy, main, 30)
        check("Pharmacy request to Main Store approved", mr1.docstatus == 1)
        out1 = move(mr1, "Main -> Pharmacy")
        check("issue picked the earliest-expiry batch", batches(out1) and batches(out1)[0][0] == "ST-EARLY",
              str(batches(out1)))
        check("Pharmacy received 30, nothing left in transit", qty(pharmacy) >= 30 and qty(transit) == 0,
              "pharmacy=%s transit=%s" % (qty(pharmacy), qty(transit)))

        mr2 = request(unit, pharmacy, 10)
        move(mr2, "Pharmacy -> " + unit)
        check("unit received 10", qty(unit) == 10, "unit=%s" % qty(unit))

        try:
            request(unit, main, 5)
            check("a unit cannot request from the Main Store", False, "was accepted")
        except Exception as e:
            check("a unit cannot request from the Main Store", "requests from the Pharmacy" in str(e), str(e)[:90])

        ret = frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Transfer",
                              "purpose": "Material Transfer",
                              "items": [{"item_code": item, "qty": 4, "s_warehouse": unit, "t_warehouse": pharmacy}]})
        try:
            ret.insert(ignore_permissions=True)
            check("a return needs a reason", False, "was accepted")
        except Exception as e:
            check("a return needs a reason", "why the stock is being returned" in str(e), str(e)[:90])
        ret.rw_return_reason = "Not needed any more"
        ret.insert(ignore_permissions=True)
        ret.submit()
        check("return with a reason works", qty(unit) == 6, "unit=%s" % qty(unit))
    except Exception as e:
        import traceback
        results.append(("run stopped", False, traceback.format_exc()[-600:]))
    frappe.db.rollback()
    bad = 0
    for name, ok, why in results:
        print("%s  %s %s" % ("PASS" if ok else "FAIL", name, why))
        bad += 0 if ok else 1
    print("ALL PASS (rolled back, nothing saved)" if not bad else "%d FAILED" % bad)
