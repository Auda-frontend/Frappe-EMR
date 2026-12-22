"""Healthcare workspaces for pharmacy and stock, laid out like the Billing Desk.

    "Pharmacy"          : dispensing queue and the Pharmacy shelf
    "Stock Management"  : receiving, requests, transfers, stock on hand, items and prices

Both sit under the Healthcare workspace in the sidebar. Run once per site (running it again rebuilds both
pages; the previous content is saved next to the site files):
    bench --site SITE execute healthcare.healthcare.rwanda_workspaces.build_workspaces
"""
import json
import uuid

import frappe

MODULE = "Healthcare"
PARENT = "Healthcare"
STOCK_PAGE = "Stock Management"
PHARMACY_PAGE = "Pharmacy"
MAIN = "Main%20Store%20-%20HB"
SHELF = "Pharmacy%20-%20HB"
OLD_CARDS = ["Waiting for Release", "Requests Awaiting Approval", "Medicines in Catalogue"]


def _id():
    return uuid.uuid4().hex[:10]


def _header(text):
    return {"id": _id(), "type": "header", "data": {"text": '<span class="h4"><b>%s</b></span>' % text, "col": 12}}


def _spacer():
    return {"id": _id(), "type": "spacer", "data": {"col": 12}}


def _shortcut_block(label, col=3):
    return {"id": _id(), "type": "shortcut", "data": {"shortcut_name": label, "col": col}}


def _card_block(label, col=4):
    return {"id": _id(), "type": "card", "data": {"card_name": label, "col": col}}


def counter(label, doctype, filters, color="Grey"):
    return {"label": label, "type": "DocType", "link_to": doctype, "doc_view": "List",
            "stats_filter": json.dumps(filters), "color": color}


def action(label, url, color="Grey"):
    return {"label": label, "type": "URL", "url": url, "color": color}


def doc(label, doctype):
    return {"label": label, "link_type": "DocType", "link_to": doctype}


def report(label, name, ref):
    return {"label": label, "link_type": "Report", "link_to": name, "report_ref_doctype": ref, "is_query_report": 1}


def stock_page():
    shortcuts = [
        counter("Waiting for Release", "Medication Dispensing", {"pharmacy_queue_status": "Waiting", "docstatus": 0}, "Green"),
        counter("Requests Awaiting Approval", "Material Request", {"docstatus": 0, "material_request_type": "Material Transfer"}, "Orange"),
        counter("Goods in Transit", "Stock Entry", {"docstatus": 1, "add_to_transit": 1, "per_transferred": ["<", 100]}),
        counter("Draft Receipts", "Stock Entry", {"docstatus": 0, "purpose": "Material Receipt"}),
        counter("Medicines in Catalogue", "Item", {"item_group": "Drug", "disabled": 0}),
        counter("Stores", "Warehouse", {"is_group": 0, "disabled": 0}),
        action("Receive Stock", "/app/stock-entry/new?stock_entry_type=Material%20Receipt&to_warehouse=" + MAIN, "Green"),
        action("New Stock Request", "/app/material-request/new?material_request_type=Material%20Transfer", "Green"),
        action("Pharmacy Queue", "/app/medication-dispensing?pharmacy_queue_status=Waiting&docstatus=0"),
        action("Pharmacy Shelf", "/app/query-report/Stock%20Balance?warehouse=" + SHELF),
    ]
    cards = [
        ("Receive Stock", [doc("Stock Entry (Receipts and Transfers)", "Stock Entry"), doc("Supplier", "Supplier"), doc("Batch", "Batch")]),
        ("Distribute", [doc("Material Request", "Material Request"), doc("Stock Entry", "Stock Entry"), doc("Warehouse", "Warehouse")]),
        ("Dispense", [doc("Medication Dispensing", "Medication Dispensing"), doc("Consultation", "Patient Encounter"),
                      doc("Sales Invoice", "Sales Invoice")]),
        ("Stock on Hand", [report("Stock Balance", "Stock Balance", "Stock Ledger Entry"),
                           report("Batches and Expiry", "Batch-Wise Balance History", "Batch"),
                           report("Stock Ledger", "Stock Ledger", "Stock Ledger Entry"),
                           report("Stock Ageing", "Stock Ageing", "Item"),
                           report("Item-wise Stock Projection", "Stock Projected Qty", "Item")]),
        ("Items and Prices", [doc("Item", "Item"), doc("Item Price", "Item Price"), doc("Item Group", "Item Group"),
                              doc("Unit of Measure", "UOM")]),
        ("Setup", [doc("Stock Settings", "Stock Settings"), doc("Warehouse", "Warehouse"), doc("Price List", "Price List")]),
    ]
    blocks = [_header("Stock Management")]
    blocks += [_shortcut_block(s["label"], 3) for s in shortcuts[:6]]
    blocks += [_spacer(), _header("Quick actions")]
    blocks += [_shortcut_block(s["label"], 3) for s in shortcuts[6:]]
    blocks += [_spacer()] + [_card_block(c[0], 4) for c in cards]
    return blocks, shortcuts, cards


def pharmacy_page():
    shortcuts = [
        counter("Waiting for Release", "Medication Dispensing", {"pharmacy_queue_status": "Waiting", "docstatus": 0}, "Green"),
        counter("Ready for Billing", "Medication Dispensing", {"overall_status": "Ready for Billing", "docstatus": 0}),
        counter("Awaiting Payment", "Medication Dispensing", {"overall_status": "Partially Paid", "docstatus": 0}, "Orange"),
        counter("Dispensed", "Medication Dispensing", {"collected_status": "Collected", "docstatus": 1}),
        action("Pharmacy Shelf", "/app/query-report/Stock%20Balance?warehouse=" + SHELF),
        action("Request from Main Store", "/app/material-request/new?material_request_type=Material%20Transfer&set_warehouse=" + SHELF, "Green"),
        action("Open Stock Management", "/app/stock-management", "Blue"),
    ]
    cards = [
        ("Dispensing", [doc("Medication Dispensing", "Medication Dispensing"), doc("Consultation", "Patient Encounter"),
                        doc("Patient", "Patient")]),
        ("Pharmacy Stock", [report("Stock Balance", "Stock Balance", "Stock Ledger Entry"),
                            report("Batches and Expiry", "Batch-Wise Balance History", "Batch"),
                            doc("Material Request", "Material Request")]),
        ("Prices", [doc("Item", "Item"), doc("Item Price", "Item Price")]),
    ]
    blocks = [_header("Pharmacy")]
    blocks += [_shortcut_block(s["label"], 3) for s in shortcuts[:4]]
    blocks += [_spacer()] + [_shortcut_block(s["label"], 3) for s in shortcuts[4:]]
    blocks += [_spacer()] + [_card_block(c[0], 4) for c in cards]
    return blocks, shortcuts, cards


def _backup(name):
    if not frappe.db.exists("Workspace", name):
        return None
    path = frappe.get_site_path("workspace_backup_%s.json" % name.replace(" ", "_"))
    with open(path, "w") as f:
        f.write(json.dumps(frappe.get_doc("Workspace", name).as_dict(), default=str, indent=1))
    return path


def _save_workspace(name, built, parent, sequence, icon):
    blocks, shortcuts, cards = built
    backup = _backup(name)
    existing = frappe.db.exists("Workspace", name)
    if existing:
        ws = frappe.get_doc("Workspace", name)
        ws.shortcuts, ws.links, ws.number_cards = [], [], []
    else:
        ws = frappe.get_doc({"doctype": "Workspace", "name": name, "label": name, "title": name})
    ws.update({"module": MODULE, "public": 1, "is_hidden": 0, "icon": icon, "sequence_id": sequence,
               "parent_page": parent or "", "content": json.dumps(blocks)})
    for s in shortcuts:
        ws.append("shortcuts", s)
    for label, links in cards:
        ws.append("links", {"type": "Card Break", "label": label, "hidden": 0, "is_query_report": 0,
                            "link_count": len(links), "onboard": 0})
        for l in links:
            ws.append("links", dict(l, type="Link", hidden=0, onboard=0))
    ws.save(ignore_permissions=True) if existing else ws.insert(ignore_permissions=True)
    print("[%s] %s: %d shortcuts, %d link groups%s%s" % (
        "rebuilt" if existing else "created", name, len(shortcuts), len(cards),
        ", under " + parent if parent else ", top level (no Healthcare workspace found)",
        (", old copy in " + backup) if backup else ""))


def build_workspaces():
    print("== Workspaces for pharmacy and stock ==")
    parent = None
    for candidate in (frappe.db.get_value("Workspace", "Billing Desk", "parent_page"), PARENT):
        if candidate and frappe.db.exists("Workspace", candidate):
            parent = candidate
            break
    for label in OLD_CARDS:  # the first version used number cards; counters now live on shortcuts
        if frappe.db.exists("Number Card", label):
            frappe.delete_doc("Number Card", label, force=1, ignore_permissions=True)
    _save_workspace(STOCK_PAGE, stock_page(), parent, 3, "stock")
    _save_workspace(PHARMACY_PAGE, pharmacy_page(), parent, 4, "pill")
    frappe.db.commit()
    frappe.clear_cache()
    print("-- other workspaces that still link to stock screens --")
    stocky = ("Item", "Stock Entry", "Warehouse", "Material Request", "Stock Ledger", "Stock Balance", "Batch")
    rows = frappe.get_all("Workspace Shortcut", filters={"link_to": ["in", stocky]}, fields=["parent", "label", "link_to"]) \
        + frappe.get_all("Workspace Link", filters={"link_to": ["in", stocky]}, fields=["parent", "label", "link_to"])
    for r in rows:
        if r.parent not in (STOCK_PAGE, PHARMACY_PAGE):
            print("  %s: %s -> %s" % (r.parent, r.label, r.link_to))
    print("done. Reload the browser (Ctrl+Shift+R). Pages: /app/pharmacy and /app/stock-management")
