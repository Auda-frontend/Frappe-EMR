"""Rwanda stock management, Phase A: foundation.

Run (dry run first, it changes nothing):
    bench --site SITE execute healthcare.healthcare.rwanda_stock.phase_a
Apply:
    bench --site SITE execute healthcare.healthcare.rwanda_stock.phase_a --kwargs "{'apply': 1}"

What it sets up (every step is idempotent, a second run only reports "already"):
  1. A "Main Store" warehouse (where RMS / donor stock is received).
  2. One warehouse per service unit (not Reception), linked to the unit.
     The existing "Pharmacy - HB" warehouse is the Dispensary and is linked
     to the Pharmacy unit.
  3. Medicines: batch number + expiry date tracking switched on.
     Placeholder seed stock must be cancelled first (ERPNext refuses to change
     batch tracking on items that have stock). Only vouchers that touch
     NOTHING but the medicine items are cancelled; anything else stops the run.
  4. Stock Settings: pick batches by earliest expiry (First Expiry First Out).
  5. Roles "Store Keeper" and "Pharmacist"; supplier groups and the RMS supplier.
"""
import frappe

MAIN_STORE_NAME = "Main Store"
DISPENSARY_UNIT = "Pharmacy - HB"
NO_OWN_STORE = {"Reception - HB", "Pharmacy - HB"}
ROLES = ["Store Keeper", "Pharmacist"]
SUPPLIER_GROUPS = ["Medical Supply", "Donors"]
RMS = "Rwanda Medical Supply (RMS)"


def _say(tag, msg):
    print("[%s] %s" % (tag, msg))


def _medicine_items():
    rows = frappe.get_all(
        "Item",
        or_filters=[["item_group", "like", "%Drug%"], ["item_group", "like", "%Medic%"]],
        filters={"disabled": 0},
        fields=["name", "has_batch_no", "has_expiry_date"],
    )
    return rows


def _warehouse_for(company_abbr, base):
    name = "%s - %s" % (base, company_abbr)
    return name


def phase_a(apply=0, force=0):
    apply = int(apply)
    force = int(force)
    mode = "APPLY" if apply else "DRY RUN (nothing is changed)"
    print("== Stock Phase A: %s ==" % mode)

    company = frappe.db.get_value("Company", {}, "name")
    abbr = frappe.db.get_value("Company", company, "abbr")
    root = "All Warehouses - %s" % abbr
    assert frappe.db.exists("Warehouse", root), "missing root warehouse " + root
    assert frappe.db.exists("Warehouse", "Pharmacy - %s" % abbr), "Pharmacy warehouse missing"

    # ---- 1 & 2. warehouses -------------------------------------------------
    wanted = [(MAIN_STORE_NAME, None)]
    units = frappe.get_all("Healthcare Service Unit", filters={"is_group": 0},
                           fields=["name", "warehouse"])
    for u in units:
        if u.name == DISPENSARY_UNIT:
            continue
        if u.name in NO_OWN_STORE:
            continue
        base = u.name.replace(" - %s" % abbr, "") + " Store"
        wanted.append((base, u.name))

    for base, unit in wanted:
        wh = _warehouse_for(abbr, base)
        if frappe.db.exists("Warehouse", wh):
            _say("already", "warehouse " + wh)
        else:
            _say("create", "warehouse " + wh)
            if apply:
                frappe.get_doc({
                    "doctype": "Warehouse", "warehouse_name": base, "company": company,
                    "parent_warehouse": root, "is_group": 0,
                }).insert(ignore_permissions=True)
        if unit:
            current = frappe.db.get_value("Healthcare Service Unit", unit, "warehouse")
            if current == wh:
                _say("already", "%s -> %s" % (unit, wh))
            else:
                _say("link", "%s -> %s" % (unit, wh))
                if apply:
                    frappe.db.set_value("Healthcare Service Unit", unit, "warehouse", wh)

    disp_wh = "Pharmacy - %s" % abbr
    if frappe.db.exists("Healthcare Service Unit", DISPENSARY_UNIT):
        if frappe.db.get_value("Healthcare Service Unit", DISPENSARY_UNIT, "warehouse") == disp_wh:
            _say("already", "%s -> %s (Dispensary)" % (DISPENSARY_UNIT, disp_wh))
        else:
            _say("link", "%s -> %s (Dispensary)" % (DISPENSARY_UNIT, disp_wh))
            if apply:
                frappe.db.set_value("Healthcare Service Unit", DISPENSARY_UNIT, "warehouse", disp_wh)

    # ---- 3. medicines: batch + expiry -------------------------------------
    meds = _medicine_items()
    todo = [m for m in meds if not (m.has_batch_no and m.has_expiry_date)]
    _say("info", "%d medicine items, %d need batch/expiry tracking" % (len(meds), len(todo)))
    if todo:
        codes = [m.name for m in todo]
        sle = frappe.get_all("Stock Ledger Entry",
                             filters={"item_code": ["in", codes], "is_cancelled": 0},
                             fields=["voucher_type", "voucher_no", "item_code"])
        vouchers = {}
        for r in sle:
            vouchers.setdefault((r.voucher_type, r.voucher_no), set()).add(r.item_code)
        all_in_voucher = {}
        for (vt, vn) in vouchers:
            items = frappe.get_all("Stock Ledger Entry",
                                   filters={"voucher_type": vt, "voucher_no": vn, "is_cancelled": 0},
                                   pluck="item_code")
            all_in_voucher[(vt, vn)] = set(items)
        foreign = [(k, sorted(v - set(codes))) for k, v in all_in_voucher.items() if v - set(codes)]
        if foreign:
            for k, extra in foreign:
                _say("STOP", "%s %s also moves non-medicine items %s" % (k[0], k[1], extra))
            raise SystemExit("Refusing to cancel vouchers that include other items. Nothing changed.")
        for (vt, vn) in sorted(vouchers):
            _say("cancel", "placeholder stock voucher %s %s" % (vt, vn))
            if apply:
                doc = frappe.get_doc(vt, vn)
                if doc.docstatus == 1:
                    doc.cancel()
        for m in todo:
            _say("batch+expiry", m.name)
            if apply:
                try:
                    item = frappe.get_doc("Item", m.name)
                    item.has_batch_no = 1
                    item.create_new_batch = 0
                    item.has_expiry_date = 1
                    item.save(ignore_permissions=True)
                except Exception as e:  # ERPNext refuses when other submitted documents use the item
                    _say("BLOCKED", "%s: %s" % (m.name, str(e)[:200]))
                    if force:
                        frappe.db.set_value("Item", m.name, {
                            "has_batch_no": 1, "create_new_batch": 0, "has_expiry_date": 1})
                        _say("forced", m.name + " (set directly, sandbox only)")
                    else:
                        _say("hint", "rerun with --kwargs \"{'apply': 1, 'force': 1}\" on a test site")

    # ---- 4. Stock Settings: earliest expiry first -------------------------
    field = frappe.get_meta("Stock Settings").get_field("pick_serial_and_batch_based_on")
    options = [o.strip() for o in (field.options or "").split("\n")]
    assert "Expiry" in options, "this ERPNext version has no 'Expiry' pick option: %s" % options
    cur = frappe.db.get_single_value("Stock Settings", "pick_serial_and_batch_based_on")
    if cur == "Expiry":
        _say("already", "Stock Settings pick by Expiry")
    else:
        _say("set", "Stock Settings pick_serial_and_batch_based_on: %s -> Expiry" % cur)
        if apply:
            frappe.db.set_single_value("Stock Settings", "pick_serial_and_batch_based_on", "Expiry")

    # ---- 5. roles, supplier groups, RMS -----------------------------------
    for r in ROLES:
        if frappe.db.exists("Role", r):
            _say("already", "role " + r)
        else:
            _say("create", "role " + r)
            if apply:
                frappe.get_doc({"doctype": "Role", "role_name": r, "desk_access": 1}
                               ).insert(ignore_permissions=True)
    for g in SUPPLIER_GROUPS:
        if frappe.db.exists("Supplier Group", g):
            _say("already", "supplier group " + g)
        else:
            _say("create", "supplier group " + g)
            if apply:
                frappe.get_doc({"doctype": "Supplier Group", "supplier_group_name": g,
                                "parent_supplier_group": "All Supplier Groups"}
                               ).insert(ignore_permissions=True)
    if frappe.db.exists("Supplier", RMS):
        _say("already", "supplier " + RMS)
    else:
        _say("create", "supplier " + RMS)
        if apply:
            frappe.get_doc({"doctype": "Supplier", "supplier_name": RMS,
                            "supplier_group": "Medical Supply", "supplier_type": "Company"}
                           ).insert(ignore_permissions=True)

    if apply:
        frappe.db.commit()
        frappe.clear_cache()
        print("== Phase A applied ==")
    else:
        print("== dry run finished, rerun with --kwargs \"{'apply': 1}\" to apply ==")
