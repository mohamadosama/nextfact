import frappe
from frappe import _
from frappe.utils import cint


POS_RECEIPT_FIELDS = (
    "custom_nf_receipt_company_name",
    "custom_nf_receipt_header_extra",
    "custom_nf_receipt_address",
    "custom_nf_receipt_phone",
    "custom_nf_receipt_email",
    "custom_nf_tax_regime_label",
    "custom_nf_receipt_language",
    "custom_nf_receipt_paper",
    "custom_nf_sfe_isf",
    "custom_nf_receipt_footer",
    "custom_nf_show_fx_on_receipt",
    "custom_nf_delivery_note_show_prices",
)


def _format_address(addr):
    parts = [
        (addr.get("address_line1") or "").strip(),
        (addr.get("address_line2") or "").strip(),
        (addr.get("city") or "").strip(),
        (addr.get("state") or "").strip(),
        (addr.get("country") or "").strip(),
    ]
    return ", ".join(p for p in parts if p)


def _resolve_company_address_name(company_name, explicit_address=None):
    if explicit_address and frappe.db.exists("Address", explicit_address):
        return explicit_address
    if not company_name:
        return ""
    rows = frappe.db.sql(
        """
        SELECT a.name
        FROM `tabAddress` a
        INNER JOIN `tabDynamic Link` dl ON dl.parent = a.name
        WHERE dl.parenttype = 'Address'
          AND dl.link_doctype = 'Company'
          AND dl.link_name = %s
          AND IFNULL(a.disabled, 0) = 0
        ORDER BY IFNULL(a.is_primary_address, 0) DESC, a.creation ASC
        LIMIT 1
        """,
        (company_name,),
        as_dict=True,
    )
    return rows[0].name if rows else ""


def get_company_receipt_defaults(company_name, address_name=None):
    """Fetch receipt-relevant fields from Company (+ optional akl_custom fields) and linked Address."""
    out = {
        "company": company_name or "",
        "address_name": "",
        "receipt_company_name": "",
        "receipt_header_extra": "",
        "receipt_address": "",
        "receipt_phone": "",
        "receipt_email": "",
        "receipt_language": "",
        "receipt_footer": "",
        "company_tax_id": "",
    }
    if not company_name or not frappe.db.exists("Company", company_name):
        return out

    comp = frappe.get_doc("Company", company_name)
    out["company_tax_id"] = (comp.get("tax_id") or "").strip()

    # Support optional akl_custom company receipt fields when installed
    akl_title = (comp.get("akl_pos_receipt_company_title") or "").strip()
    out["receipt_company_name"] = akl_title or (comp.get("company_name") or company_name).strip()

    header_lines = [
        (comp.get(f"akl_pos_receipt_header_line_{i}") or "").strip()
        for i in (1, 2, 3)
    ]
    out["receipt_header_extra"] = " · ".join(x for x in header_lines if x)

    footer_lines = [
        (comp.get(f"akl_pos_receipt_footer_line_{i}") or "").strip()
        for i in (1, 2, 3)
    ]
    out["receipt_footer"] = "\n".join(x for x in footer_lines if x)

    akl_lang = (comp.get("akl_pos_receipt_language") or "").strip().lower()
    if akl_lang in ("en", "fr"):
        out["receipt_language"] = akl_lang
    elif akl_lang.startswith("fr"):
        out["receipt_language"] = "fr"
    elif akl_lang.startswith("en"):
        out["receipt_language"] = "en"

    resolved_addr_name = _resolve_company_address_name(company_name, explicit_address=address_name)
    addr = frappe.get_doc("Address", resolved_addr_name) if resolved_addr_name else None
    out["address_name"] = resolved_addr_name

    if addr:
        out["receipt_address"] = _format_address(addr)
        out["receipt_phone"] = (addr.get("phone") or comp.get("phone_no") or "").strip()
        out["receipt_email"] = (addr.get("email_id") or comp.get("email") or comp.get("website") or "").strip()
    else:
        out["receipt_phone"] = (comp.get("phone_no") or "").strip()
        out["receipt_email"] = (comp.get("email") or comp.get("website") or "").strip()

    return out


def get_pos_profile_overrides(pos_profile_name):
    """Read NextFact receipt override fields from POS Profile."""
    if not pos_profile_name or not frappe.db.exists("POS Profile", pos_profile_name):
        return {}
    pp = frappe.get_doc("POS Profile", pos_profile_name)
    return {
        "name": pp.name,
        "company": pp.company,
        "company_address": pp.get("company_address") or "",
        "receipt_company_name": (pp.get("custom_nf_receipt_company_name") or "").strip(),
        "receipt_header_extra": (pp.get("custom_nf_receipt_header_extra") or "").strip(),
        "receipt_address": (pp.get("custom_nf_receipt_address") or "").strip(),
        "receipt_phone": (pp.get("custom_nf_receipt_phone") or "").strip(),
        "receipt_email": (pp.get("custom_nf_receipt_email") or "").strip(),
        "tax_regime_label": (pp.get("custom_nf_tax_regime_label") or "").strip(),
        "receipt_language": (pp.get("custom_nf_receipt_language") or "").strip(),
        "receipt_paper": (pp.get("custom_nf_receipt_paper") or "").strip(),
        "sfe_isf": (pp.get("custom_nf_sfe_isf") or "").strip(),
        "receipt_footer": (pp.get("custom_nf_receipt_footer") or "").strip(),
        "show_fx_on_receipt": (pp.get("custom_nf_show_fx_on_receipt") or "").strip(),
        "delivery_note_show_prices": (pp.get("custom_nf_delivery_note_show_prices") or "").strip(),
    }


def _pick_with_source(candidates):
    """Pick first non-empty (value, source) from [(value, source), ...]."""
    for val, src in candidates:
        if val not in (None, ""):
            return val, src
    return "", "global"


def _parse_tri_bool(val, global_default):
    if val == "Yes":
        return 1, "pos_profile"
    if val == "No":
        return 0, "pos_profile"
    return cint(global_default), "global"


def find_mapping_for_pos_profile(pos_profile_name=None, company_name=None):
    """Find best DRC POS Mapping for preview/context of a POS Profile."""
    if pos_profile_name:
        parent_names = frappe.db.get_all(
            "DRC POS Mapping Profile",
            filters={"pos_profile": pos_profile_name, "parenttype": "DRC POS Mapping"},
            pluck="parent",
        )
        if parent_names:
            enabled = frappe.get_all(
                "DRC POS Mapping",
                filters={"name": ["in", parent_names], "enabled": 1},
                pluck="name",
                limit=1,
            )
            chosen = enabled[0] if enabled else parent_names[0]
            return frappe.get_doc("DRC POS Mapping", chosen)

    if company_name:
        m_names = frappe.get_all(
            "DRC POS Mapping",
            filters={"company": company_name, "enabled": 1},
            order_by="is_default_for_desk desc, creation asc",
            pluck="name",
            limit=1,
        )
        if m_names:
            return frappe.get_doc("DRC POS Mapping", m_names[0])

    return None


def resolve_effective_receipt_config(pos_profile_name=None, company_name=None, mapping=None, settings=None):
    """
    Merge receipt settings with fallback hierarchy:
      POS Profile override -> Company (+ Address) -> DRC POS Mapping -> Global DRC Fact Settings.
    Returns both `effective` values and per-field `sources`.
    """
    if settings is None:
        settings = frappe.get_single("DRC Fact Settings")

    pos_ovr = get_pos_profile_overrides(pos_profile_name) if pos_profile_name else {}
    resolved_company = pos_ovr.get("company") or company_name or (mapping.company if mapping else "") or ""
    comp_def = get_company_receipt_defaults(
        resolved_company,
        address_name=pos_ovr.get("company_address"),
    )

    if mapping is None and (pos_profile_name or resolved_company):
        mapping = find_mapping_for_pos_profile(pos_profile_name, resolved_company)

    sources = {}
    effective = {}

    fields_map = {
        "receipt_company_name": [
            (pos_ovr.get("receipt_company_name"), "pos_profile"),
            (comp_def.get("receipt_company_name"), "company"),
            ((settings.receipt_company_name or "").strip(), "global"),
            (resolved_company, "company"),
        ],
        "receipt_header_extra": [
            (pos_ovr.get("receipt_header_extra"), "pos_profile"),
            (comp_def.get("receipt_header_extra"), "company"),
        ],
        "receipt_address": [
            (pos_ovr.get("receipt_address"), "pos_profile"),
            (comp_def.get("receipt_address"), "company"),
        ],
        "receipt_phone": [
            (pos_ovr.get("receipt_phone"), "pos_profile"),
            (comp_def.get("receipt_phone"), "company"),
        ],
        "receipt_email": [
            (pos_ovr.get("receipt_email"), "pos_profile"),
            (comp_def.get("receipt_email"), "company"),
        ],
        "tax_regime_label": [
            (pos_ovr.get("tax_regime_label"), "pos_profile"),
            ((settings.tax_regime_label or "").strip(), "global"),
            ("Régime Normal", "global"),
        ],
        "receipt_language": [
            (pos_ovr.get("receipt_language"), "pos_profile"),
            (comp_def.get("receipt_language"), "company"),
            ((settings.receipt_language or "").strip(), "global"),
            ("fr", "global"),
        ],
        "receipt_paper": [
            (pos_ovr.get("receipt_paper"), "pos_profile"),
            ((mapping.receipt_paper if mapping else "") or "", "mapping"),
            ("80mm", "global"),
        ],
        "sfe_isf": [
            (pos_ovr.get("sfe_isf"), "pos_profile"),
            ((settings.sfe_isf or "").strip(), "global"),
            ("MIN-LOG-01", "global"),
        ],
        "receipt_footer": [
            (pos_ovr.get("receipt_footer"), "pos_profile"),
            (comp_def.get("receipt_footer"), "company"),
            ((settings.receipt_footer or "").strip(), "global"),
        ],
    }

    for key, cand in fields_map.items():
        val, src = _pick_with_source(cand)
        effective[key] = val
        sources[key] = src

    fx_val, fx_src = _parse_tri_bool(pos_ovr.get("show_fx_on_receipt"), settings.show_fx_on_receipt)
    dn_val, dn_src = _parse_tri_bool(pos_ovr.get("delivery_note_show_prices"), settings.delivery_note_show_prices)
    effective["show_fx_on_receipt"] = fx_val
    sources["show_fx_on_receipt"] = fx_src
    effective["delivery_note_show_prices"] = dn_val
    sources["delivery_note_show_prices"] = dn_src

    # Always keep global DGI texts accessible as well
    effective["generated_by_text"] = (settings.generated_by_text or "Generated by DRCFACT").strip()
    effective["certification_text"] = (settings.certification_text or "").strip()
    effective["certified_software_text"] = (settings.certified_software_text or "").strip()

    effective["company"] = resolved_company
    effective["pos_profile"] = pos_profile_name or ""
    effective["address_name"] = comp_def.get("address_name") or ""
    effective["mapping_title"] = mapping.title if mapping else ""
    effective["mapping_nif"] = (mapping.company_nif if mapping else "") or comp_def.get("company_tax_id") or ""
    effective["emcf_nid"] = (mapping.emcf_nid if mapping else "") or ""
    effective["receipt_point_name"] = (mapping.receipt_point_name if mapping else "") or pos_profile_name or ""

    return {
        "effective": effective,
        "sources": sources,
        "pos_overrides": pos_ovr,
        "company_defaults": comp_def,
    }


@frappe.whitelist()
def fetch_company_receipt_defaults(company, company_address=None):
    """Desk helper for POS Profile form: fetch Company + Address receipt defaults."""
    frappe.only_for(["System Manager", "NextFact Admin", "Accounts Manager", "Sales Manager"])
    return get_company_receipt_defaults(company, address_name=company_address)


def nextfact_receipt_config(doc):
    """Jinja helper: resolve effective receipt config for DRC Fiscal Invoice or Sales Invoice."""
    if not doc:
        return resolve_effective_receipt_config()["effective"]
    doctype = getattr(doc, "doctype", "")
    pos_profile = None
    company = None
    mapping = None
    if doctype == "DRC Fiscal Invoice":
        pos_profile = doc.get("source_pos_profile")
        if doc.get("pos_mapping") and frappe.db.exists("DRC POS Mapping", doc.pos_mapping):
            mapping = frappe.get_doc("DRC POS Mapping", doc.pos_mapping)
            company = mapping.company
        if not pos_profile and doc.get("source_sales_invoice"):
            pos_profile, si_comp = frappe.db.get_value(
                "Sales Invoice", doc.source_sales_invoice, ["pos_profile", "company"]
            ) or (None, None)
            company = company or si_comp
    else:
        pos_profile = doc.get("pos_profile") or doc.get("source_pos_profile")
        company = doc.get("company")
    return resolve_effective_receipt_config(
        pos_profile_name=pos_profile,
        company_name=company,
        mapping=mapping,
    )["effective"]

