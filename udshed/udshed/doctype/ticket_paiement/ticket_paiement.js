// Ticket de paiement : impression et encaissement par le service financier.
frappe.ui.form.on("Ticket Paiement", {
	refresh(frm) {
		if (frm.is_new()) return;
		const api = "udshed.utils.tickets.";
		frm.add_custom_button(__("Ticket (PDF)"), () =>
			window.open(`/api/method/${api}telecharger?ticket=${encodeURIComponent(frm.doc.name)}`));
		const finances = frappe.user_roles.some((r) => ["Comptable", "System Manager"].includes(r));
		if (finances && frm.doc.statut === "Émis") {
			frm.add_custom_button(__("Encaisser"), () => {
				frappe.prompt([
					{ fieldname: "date_paiement", fieldtype: "Date", label: __("Date du paiement"), default: frappe.datetime.get_today(), reqd: 1 },
					{ fieldname: "reference_transaction", fieldtype: "Data", label: __("Référence de la transaction"),
					  description: __("N° de transaction Orange Money / MTN, bordereau bancaire…") },
					{ fieldname: "montant", fieldtype: "Currency", label: __("Montant reçu"), default: frm.doc.montant, reqd: 1 },
				], (v) => frappe.xcall(api + "encaisser", { ticket: frm.doc.name, ...v }).then(() => frm.reload_doc()),
				__("Encaisser le ticket"));
			}).addClass("btn-primary");
			frm.add_custom_button(__("Annuler le ticket"), () =>
				frappe.xcall(api + "annuler", { ticket: frm.doc.name }).then(() => frm.reload_doc()));
		}
	},
});
