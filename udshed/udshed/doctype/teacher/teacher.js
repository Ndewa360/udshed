// Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
// For license information, please see license.txt
frappe.ui.form.on("Teacher", {
	refresh(frm) {
        if( frappe.user.has_role('System Manager') || frappe.user.has_role("Administrator"))
        {
            if( frm.doc.user) {
                frm.add_custom_button(__('Compte utilisateur'), () => {
                    frappe.set_route("Form","User",frm.doc.user)
                });
            }
        }
    },
});

// Contrats de l'enseignant : la convention à signer est produite par le modèle « Convention de vacation »
// (documents enseignants, service des partenariats) ; le contrat signé est le fichier joint à la ligne.
frappe.ui.form.on('Teacher Academic Contract', {
    download_signed_contract(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (!row.signed_contract) {
            frappe.msgprint(__("Joignez d'abord le contrat signé sur cette ligne."));
            return;
        }
        window.open(row.signed_contract, "_blank");
    },
    download_contract_to_signed(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        const q = new URLSearchParams({ type_acte: "Convention de vacation", format: "docx", teacher: frm.doc.name });
        if (row.academic_year) q.set("academic_year", row.academic_year);
        window.open(`/api/method/udshed.api.documents_enseignant.telecharger?${q.toString()}`);
    },
});
