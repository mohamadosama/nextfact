frappe.ui.form.on("POS Profile", {
    refresh(frm) {
        frm.add_custom_button(__("Fetch Defaults from Company"), () => {
            nextfact_fetch_company_defaults(frm, { overwrite: true });
        }, __("NextFact"));
    },
    company(frm) {
        nextfact_fetch_company_defaults(frm, { overwrite: false });
    },
    company_address(frm) {
        nextfact_fetch_company_defaults(frm, { overwrite: false });
    }
});

function nextfact_fetch_company_defaults(frm, { overwrite = false } = {}) {
    if (!frm.doc.company) return;
    frappe.call({
        method: "nextfact.api.receipt_profile.fetch_company_receipt_defaults",
        args: {
            company: frm.doc.company,
            company_address: frm.doc.company_address || null
        },
        callback(r) {
            const d = r.message;
            if (!d) return;
            const fieldMap = {
                custom_nf_receipt_company_name: d.receipt_company_name,
                custom_nf_receipt_header_extra: d.receipt_header_extra,
                custom_nf_receipt_address: d.receipt_address,
                custom_nf_receipt_phone: d.receipt_phone,
                custom_nf_receipt_email: d.receipt_email,
                custom_nf_receipt_language: d.receipt_language,
                custom_nf_receipt_footer: d.receipt_footer
            };
            let updated = 0;
            Object.entries(fieldMap).forEach(([fieldname, val]) => {
                if (!val) return;
                if (overwrite || !frm.doc[fieldname]) {
                    frm.set_value(fieldname, val);
                    updated += 1;
                }
            });
            if (overwrite) {
                frappe.show_alert({
                    message: updated
                        ? __("Loaded {0} receipt field(s) from Company {1}", [updated, frm.doc.company])
                        : __("No additional receipt defaults found on Company {0}", [frm.doc.company]),
                    indicator: updated ? "green" : "blue"
                });
            }
        }
    });
}
