"""Rwanda stock management, Phase B: item rules and the Receive Stock form.

Receiving stock = a Stock Entry of type Material Receipt into the Main Store. This module adds:
  * custom fields (Stock Settings rules, Item flags, receipt details, per-line batch / dates / discrepancy)
  * a check that runs when the entry is saved (see validate_receipt)
  * helpers: set_pack_size, seed_reorder_levels, receiving_status, selftest

Commands (bench --site SITE execute healthcare.healthcare.rwanda_receiving.<name>):
    receiving_status                      read-only overview
    seed_reorder_levels                   dry run; --kwargs "{'apply': 1}" applies
    set_pack_size --kwargs "{'item': 'ITEM', 'uom': 'Box', 'per_pack': 100, 'apply': 1}"
    selftest                              runs a receipt inside a transaction and rolls it back
"""
import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

MAIN_STORE = "Main Store"
PHARMACY_STORE = "Pharmacy"
RMS = "Rwanda Medical Supply (RMS)"
RECEIPT_TYPES = ["RMS Delivery", "Donation", "Transfer In", "Opening Stock"]
NO_PRICE_TYPES = ("Donation", "Opening Stock")
DAYS_PER_MONTH = 30.4375

DEFAULT_RULES = {
    "rw_min_shelf_life_months": 3,
    "rw_warn_shelf_life_months": 6,
    "rw_near_expiry_months": 6,
    "rw_critical_expiry_months": 3,
    "rw_markup_percent": 20,
    "rw_price_rounding": 1,
}
NEW_UOMS = ["Tablet", "Capsule", "Strip", "Bottle", "Vial", "Ampoule", "Tube", "Sachet", "Pack"]
NEW_ITEM_GROUPS = ["Medical Supplies", "Lab Reagents"]

CUSTOM_FIELDS = {
    "Stock Settings": [
        {"fieldname": "rw_expiry_section", "fieldtype": "Section Break", "label": "Rwanda stock rules"},
        {"fieldname": "rw_min_shelf_life_months", "fieldtype": "Int",
         "label": "Refuse receipt when expiry is less than (months)", "insert_after": "rw_expiry_section"},
        {"fieldname": "rw_warn_shelf_life_months", "fieldtype": "Int",
         "label": "Warn on receipt when expiry is less than (months)", "insert_after": "rw_min_shelf_life_months"},
        {"fieldname": "rw_expiry_col", "fieldtype": "Column Break", "insert_after": "rw_warn_shelf_life_months"},
        {"fieldname": "rw_near_expiry_months", "fieldtype": "Int",
         "label": "Near-expiry alert (months)", "insert_after": "rw_expiry_col"},
        {"fieldname": "rw_critical_expiry_months", "fieldtype": "Int",
         "label": "Critical expiry alert (months)", "insert_after": "rw_near_expiry_months"},
        {"fieldname": "rw_pricing_section", "fieldtype": "Section Break", "label": "Patient selling price",
         "insert_after": "rw_critical_expiry_months"},
        {"fieldname": "rw_markup_percent", "fieldtype": "Float",
         "label": "Markup on the buying price (%)", "insert_after": "rw_pricing_section"},
        {"fieldname": "rw_price_rounding", "fieldtype": "Float",
         "label": "Round selling price to the nearest", "insert_after": "rw_markup_percent"},
    ],
    "Item": [
        {"fieldname": "rw_essential_medicine", "fieldtype": "Check",
         "label": "On the essential medicines list", "insert_after": "item_group"},
        {"fieldname": "rw_storage_condition", "fieldtype": "Select",
         "label": "Storage condition",
         "options": "\nRoom temperature\nCold chain (2-8 C)\nProtect from light\nFreezer",
         "insert_after": "rw_essential_medicine"},
    ],
    "Stock Entry": [
        {"fieldname": "rw_receive_section", "fieldtype": "Section Break", "label": "Receipt details",
         "depends_on": "eval:doc.purpose=='Material Receipt'", "insert_after": "to_warehouse"},
        {"fieldname": "rw_receipt_type", "fieldtype": "Select", "label": "Received as",
         "options": "\n" + "\n".join(RECEIPT_TYPES), "insert_after": "rw_receive_section"},
        {"fieldname": "rw_supplier", "fieldtype": "Link", "options": "Supplier",
         "label": "Received from", "insert_after": "rw_receipt_type"},
        {"fieldname": "rw_receive_col", "fieldtype": "Column Break", "insert_after": "rw_supplier"},
        {"fieldname": "rw_delivery_note_no", "fieldtype": "Data", "label": "Delivery note no.",
         "insert_after": "rw_receive_col"},
        {"fieldname": "rw_received_by", "fieldtype": "Link", "options": "User", "label": "Received by",
         "default": "__user", "insert_after": "rw_delivery_note_no"},
        {"fieldname": "rw_discrepancy_note", "fieldtype": "Small Text",
         "label": "Delivery discrepancy note (short, damaged or wrong items)",
         "insert_after": "rw_received_by"},
    ],
    "Stock Entry Detail": [
        {"fieldname": "rw_batch_no", "fieldtype": "Data", "label": "Batch no.", "in_list_view": 1,
         "columns": 2, "depends_on": "eval:parent.purpose=='Material Receipt'", "insert_after": "item_code"},
        {"fieldname": "rw_expiry_date", "fieldtype": "Date", "label": "Expiry date", "in_list_view": 1,
         "columns": 2, "depends_on": "eval:parent.purpose=='Material Receipt'", "insert_after": "rw_batch_no"},
        {"fieldname": "rw_manufacture_date", "fieldtype": "Date", "label": "Manufacture date",
         "depends_on": "eval:parent.purpose=='Material Receipt'", "insert_after": "rw_expiry_date"},
        {"fieldname": "rw_ordered_qty", "fieldtype": "Float", "label": "Ordered quantity",
         "depends_on": "eval:parent.purpose=='Material Receipt'", "insert_after": "rw_manufacture_date"},
        {"fieldname": "rw_damaged_qty", "fieldtype": "Float", "label": "Damaged on arrival (not added to stock)",
         "depends_on": "eval:parent.purpose=='Material Receipt'", "insert_after": "rw_ordered_qty"},
    ],
}


# --------------------------------------------------------------------------- setup (every migrate)
def install_rwanda_receiving():
    """Safe to run on every migrate."""
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    create_custom_fields(CUSTOM_FIELDS, update=True)
    for fieldname, value in DEFAULT_RULES.items():
        if not frappe.db.get_single_value("Stock Settings", fieldname):
            frappe.db.set_single_value("Stock Settings", fieldname, value)
    for name in NEW_UOMS:
        if not frappe.db.exists("UOM", name):
            frappe.get_doc({"doctype": "UOM", "uom_name": name, "must_be_whole_number": 1}).insert(
                ignore_permissions=True)
    for name in NEW_ITEM_GROUPS:
        if not frappe.db.exists("Item Group", name):
            frappe.get_doc({"doctype": "Item Group", "item_group_name": name,
                            "parent_item_group": "All Item Groups", "is_group": 0}).insert(ignore_permissions=True)


# --------------------------------------------------------------------------- the rules (pure, tested)
def assess_line(today, expiry, manufactured, min_days, warn_days):
    """Return (errors, warnings) for one received line. Dates are datetime.date or None."""
    errors, warnings = [], []
    if not expiry:
        return ["the expiry date is required"], warnings
    if expiry <= today:
        errors.append("this batch is already expired (%s)" % expiry)
    else:
        left = (expiry - today).days
        if left < min_days:
            errors.append("only %d days to expiry; stock with less than %d days left is not accepted"
                          % (left, min_days))
        elif left < warn_days:
            warnings.append("short-dated: %d days to expiry" % left)
    if manufactured:
        if manufactured > today:
            errors.append("the manufacture date is in the future")
        elif manufactured >= expiry:
            errors.append("the manufacture date must be before the expiry date")
    return errors, warnings


def _rules():
    def val(name):
        v = frappe.db.get_single_value("Stock Settings", name)
        return int(v) if v else DEFAULT_RULES[name]

    return (round(val("rw_min_shelf_life_months") * DAYS_PER_MONTH),
            round(val("rw_warn_shelf_life_months") * DAYS_PER_MONTH))


def _is_medicine(item_group):
    g = (item_group or "").lower()
    return "drug" in g or "medic" in g


def _warehouse(base):
    abbr = frappe.db.get_value("Company", {}, "abbr")
    return "%s - %s" % (base, abbr)


# --------------------------------------------------------------------------- the check (hooked on Stock Entry)
def validate_receipt(doc, method=None):
    """Material Receipt: batch + expiry are mandatory for batch items, expired / nearly expired stock is
    stopped, the Batch is created, and the delivery is checked against what was ordered."""
    if doc.get("purpose") != "Material Receipt":
        return

    rtype = doc.get("rw_receipt_type") or "RMS Delivery"
    doc.rw_receipt_type = rtype
    if rtype == "RMS Delivery" and not doc.get("rw_supplier") and frappe.db.exists("Supplier", RMS):
        doc.rw_supplier = RMS
    if rtype in ("RMS Delivery", "Donation", "Transfer In") and not doc.get("rw_supplier"):
        frappe.throw(_("Say who the stock was received from (Received from)."))
    if not doc.get("rw_received_by"):
        doc.rw_received_by = frappe.session.user

    main_store = _warehouse(MAIN_STORE)
    min_days, warn_days = _rules()
    today = getdate(nowdate())
    discrepancy = False

    for row in doc.items:
        info = frappe.db.get_value(
            "Item", row.item_code, ["has_batch_no", "has_expiry_date", "item_group"], as_dict=True)
        if not info:
            continue
        label = _("Row {0} ({1})").format(row.idx, row.item_code)

        if not row.get("t_warehouse"):
            row.t_warehouse = doc.get("to_warehouse") or main_store
        if rtype != "Opening Stock" and row.t_warehouse != main_store:
            frappe.throw(_("{0}: receive stock into {1}, then issue it to the dispensary or a unit.")
                         .format(label, main_store))

        if _is_medicine(info.item_group) and not info.has_batch_no:
            frappe.throw(_("{0}: this medicine does not track batches. Switch on batch numbers on the item first.")
                         .format(label))

        if rtype not in NO_PRICE_TYPES and flt(row.get("basic_rate")) <= 0:
            frappe.throw(_("{0}: enter the price per unit (only donations and opening stock may be at zero).")
                         .format(label))
        if rtype in NO_PRICE_TYPES and flt(row.get("basic_rate")) <= 0:
            row.allow_zero_valuation_rate = 1

        ordered, damaged = flt(row.get("rw_ordered_qty")), flt(row.get("rw_damaged_qty"))
        if damaged < 0 or ordered < 0:
            frappe.throw(_("{0}: ordered and damaged quantities cannot be negative.").format(label))
        if ordered and abs(ordered - (flt(row.get("qty")) + damaged)) > 1e-9:
            discrepancy = True

        if not info.has_batch_no:
            continue

        batch_id = (row.get("rw_batch_no") or "").strip()
        if not batch_id:
            frappe.throw(_("{0}: the batch number is required.").format(label))
        expiry = getdate(row.rw_expiry_date) if row.get("rw_expiry_date") else None
        made = getdate(row.rw_manufacture_date) if row.get("rw_manufacture_date") else None
        errors, warnings = assess_line(today, expiry, made, min_days, warn_days)
        if errors:
            frappe.throw("<br>".join("%s: %s" % (label, e) for e in errors))
        for w in warnings:
            frappe.msgprint("%s: %s" % (label, w), indicator="orange", alert=True)

        name = _find_or_create_batch(batch_id, row.item_code, expiry, made, doc.get("rw_supplier"), label)
        row.rw_batch_no = name
        row.batch_no = name
        row.use_serial_batch_fields = 1

    if discrepancy and not (doc.get("rw_discrepancy_note") or "").strip():
        frappe.throw(_("Received plus damaged quantities differ from what was ordered. "
                       "Write what happened in the delivery discrepancy note."))


def _find_or_create_batch(batch_id, item, expiry, made, supplier, label):
    existing = frappe.db.get_value("Batch", batch_id, ["item", "expiry_date"], as_dict=True)
    if existing and existing.item != item:
        # the same batch number from another product: keep them apart
        batch_id = "%s-%s" % (batch_id, item)
        existing = frappe.db.get_value("Batch", batch_id, ["item", "expiry_date"], as_dict=True)
    if existing:
        if existing.expiry_date and getdate(existing.expiry_date) != expiry:
            frappe.throw(_("{0}: batch {1} already exists with expiry {2}, not {3}.")
                         .format(label, batch_id, existing.expiry_date, expiry))
        return batch_id
    frappe.get_doc({
        "doctype": "Batch", "batch_id": batch_id, "item": item,
        "expiry_date": expiry, "manufacturing_date": made, "supplier": supplier or None,
    }).insert(ignore_permissions=True)
    return batch_id


# --------------------------------------------------------------------------- helpers
def _medicines():
    return frappe.get_all(
        "Item", or_filters=[["item_group", "like", "%Drug%"], ["item_group", "like", "%Medic%"]],
        filters={"disabled": 0}, fields=["name", "stock_uom"], order_by="name")


def set_pack_size(item, uom, per_pack, apply=0):
    """One <uom> (for example a Box) holds <per_pack> of the item's stock unit, so a delivery can be
    typed in boxes."""
    apply, per_pack = int(apply), flt(per_pack)
    assert per_pack > 0, "per_pack must be more than 0"
    doc = frappe.get_doc("Item", item)
    for r in doc.uoms:
        if r.uom == uom:
            print("[already] %s: 1 %s = %s %s" % (item, uom, r.conversion_factor, doc.stock_uom))
            return
    print("[%s] %s: 1 %s = %s %s" % ("add" if apply else "would add", item, uom, per_pack, doc.stock_uom))
    if apply:
        doc.append("uoms", {"uom": uom, "conversion_factor": per_pack})
        doc.save(ignore_permissions=True)
        frappe.db.commit()


def seed_reorder_levels(apply=0):
    """Starter reorder levels so the low-stock report has something to work with. Replace with real
    numbers per facility. Only items with no reorder rows are touched."""
    apply = int(apply)
    print("== reorder levels: %s ==" % ("APPLY" if apply else "DRY RUN"))
    plan = ((_warehouse(PHARMACY_STORE), 100, 300, "Transfer"), (_warehouse(MAIN_STORE), 300, 1000, "Purchase"))
    for wh, *_rest in plan:
        assert frappe.db.exists("Warehouse", wh), "missing warehouse " + wh
    for it in _medicines():
        doc = frappe.get_doc("Item", it.name)
        if doc.reorder_levels:
            print("[already] %s" % it.name)
            continue
        print("[%s] %s" % ("set" if apply else "would set", it.name))
        if apply:
            for wh, level, qty, kind in plan:
                doc.append("reorder_levels", {"warehouse": wh, "warehouse_reorder_level": level,
                                              "warehouse_reorder_qty": qty, "material_request_type": kind})
            doc.save(ignore_permissions=True)
    if apply:
        frappe.db.commit()
    else:
        print("nothing changed. Add --kwargs \"{'apply': 1}\" to apply.")


def receiving_status():
    print("== Receiving status ==")
    for dt, fields in CUSTOM_FIELDS.items():
        have = [f["fieldname"] for f in fields
                if frappe.db.exists("Custom Field", {"dt": dt, "fieldname": f["fieldname"]})]
        print("%-20s custom fields %d of %d" % (dt, len(have), len(fields)))
    for fieldname in DEFAULT_RULES:
        print("rule %-28s %s" % (fieldname, frappe.db.get_single_value("Stock Settings", fieldname)))
    print("UOMs:", [u for u in NEW_UOMS if frappe.db.exists("UOM", u)])
    print("Item groups:", [g for g in NEW_ITEM_GROUPS if frappe.db.exists("Item Group", g)])
    print("hook registered:", "rwanda_receiving.validate_receipt" in
          str(frappe.get_hooks("doc_events").get("Stock Entry", "")))
    print("-- medicines: stock unit / pack sizes / reorder rows --")
    for it in _medicines():
        doc = frappe.get_doc("Item", it.name)
        packs = ["1 %s=%s" % (u.uom, u.conversion_factor) for u in doc.uoms if u.uom != doc.stock_uom]
        print("%-40s %-8s %-18s reorder:%d" % (it.name[:40], doc.stock_uom, ",".join(packs) or "-",
                                               len(doc.reorder_levels)))


def selftest():
    """Try the rules on a throw-away receipt. Everything is rolled back at the end."""
    items = [i for i in _medicines() if frappe.db.get_value("Item", i.name, "has_batch_no")]
    assert items, "no medicine with batch tracking"
    item = items[0].name
    store = _warehouse(MAIN_STORE)
    future = str(add_days(nowdate(), 400))

    def entry(batch, expiry, rtype="RMS Delivery", rate=5, qty=10):
        return frappe.get_doc({
            "doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "purpose": "Material Receipt",
            "to_warehouse": store, "rw_receipt_type": rtype,
            "items": [{"item_code": item, "qty": qty, "t_warehouse": store, "basic_rate": rate,
                       "rw_batch_no": batch, "rw_expiry_date": expiry}]})

    results = []

    def expect_fail(name, doc, word):
        try:
            doc.insert(ignore_permissions=True)
            results.append((name, False, "was accepted"))
        except Exception as e:
            ok = word.lower() in str(e).lower()
            results.append((name, ok, "" if ok else str(e)[:80]))

    expect_fail("no batch number", entry("", future), "batch number")
    expect_fail("no expiry date", entry("T-1", None), "expiry date")
    expect_fail("expired", entry("T-2", str(add_days(nowdate(), -5))), "expired")
    expect_fail("too close to expiry", entry("T-3", str(add_days(nowdate(), 20))), "not accepted")
    expect_fail("no price", entry("T-4", future, rate=0), "price")
    try:
        doc = entry("SELFTEST-OK", future)
        doc.insert(ignore_permissions=True)
        doc.submit()
        bal = frappe.db.get_value("Bin", {"item_code": item, "warehouse": store}, "actual_qty")
        batch_ok = bool(frappe.db.exists("Batch", {"batch_id": "SELFTEST-OK", "item": item}))
        results.append(("good receipt submits, batch created, stock in Main Store",
                        batch_ok and flt(bal) >= 10, "bin=%s batch=%s" % (bal, batch_ok)))
        price = frappe.db.get_value("Item Price", {"item_code": item, "price_list": PRICE_LIST},
                                    "price_list_rate")
        results.append(("selling price = buying price 5 + markup", flt(price) == compute_price(5, *_pricing()),
                        "price=%s" % price))
    except Exception as e:
        results.append(("good receipt submits", False, str(e)[:200]))
    frappe.db.rollback()
    bad = 0
    for name, ok, why in results:
        print("%s  %s %s" % ("PASS" if ok else "FAIL", name, why))
        bad += 0 if ok else 1
    print("ALL PASS (rolled back, nothing saved)" if not bad else "%d FAILED" % bad)


# --------------------------------------------------------------------------- selling price follows the buying price
PRICE_LIST = "Standard Selling"


def compute_price(unit_cost, markup_percent, rounding):
    """Selling price = buying price + markup %, rounded to the nearest <rounding>."""
    import math

    price = flt(unit_cost) * (1 + flt(markup_percent) / 100.0)
    step = flt(rounding) or 1
    return round(math.floor(price / step + 0.5) * step, 4)


def _pricing():
    markup = flt(frappe.db.get_single_value("Stock Settings", "rw_markup_percent")) or DEFAULT_RULES["rw_markup_percent"]
    rounding = flt(frappe.db.get_single_value("Stock Settings", "rw_price_rounding")) or DEFAULT_RULES["rw_price_rounding"]
    return markup, rounding


def update_selling_prices(doc, method=None):
    """A delivery was received: the selling price of each item becomes (buying price + markup), so every unit in
    stock sells at the latest price. Donations and opening stock have no buying price and change nothing."""
    if doc.get("purpose") != "Material Receipt" or (doc.get("rw_receipt_type") or "RMS Delivery") in NO_PRICE_TYPES:
        return
    if not frappe.db.exists("Price List", PRICE_LIST):
        frappe.msgprint(_("Price list {0} not found, selling prices were not updated.").format(PRICE_LIST))
        return
    markup, rounding = _pricing()
    currency = frappe.db.get_value("Price List", PRICE_LIST, "currency")
    for row in doc.items:
        unit_cost = flt(row.get("basic_rate")) / (flt(row.get("conversion_factor")) or 1)
        if unit_cost <= 0:
            continue
        new = compute_price(unit_cost, markup, rounding)
        uom = frappe.db.get_value("Item", row.item_code, "stock_uom")
        existing = frappe.db.get_value("Item Price", {"item_code": row.item_code, "price_list": PRICE_LIST},
                                       ["name", "price_list_rate"], as_dict=True)
        old = flt(existing.price_list_rate) if existing else None
        if existing and old == new:
            continue
        if existing:
            frappe.db.set_value("Item Price", existing.name, "price_list_rate", new)
        else:
            frappe.get_doc({"doctype": "Item Price", "item_code": row.item_code, "price_list": PRICE_LIST,
                            "price_list_rate": new, "currency": currency, "selling": 1, "uom": uom}
                           ).insert(ignore_permissions=True)
        frappe.get_doc("Item", row.item_code).add_comment(
            "Info", "Selling price %s -> %s (buying price %s + %s%%), receipt %s" % (
                "none" if old is None else old, new, round(unit_cost, 4), markup, doc.name))
