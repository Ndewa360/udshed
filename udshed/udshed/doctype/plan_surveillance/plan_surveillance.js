// Plan de surveillance : rotation des groupes, publication, fiche de répartition.
frappe.ui.form.on("Plan Surveillance", {
	refresh(frm) {
		if (frm.is_new()) return;
		const api = "udshed.utils.surveillance.";
		frm.add_custom_button(__("Générer la rotation"), () =>
			frappe.xcall(api + "generer_rotation", { plan: frm.doc.name }).then((n) => {
				frappe.show_alert({ message: __("{0} créneau(x) affecté(s).", [n]), indicator: "green" });
				frm.reload_doc();
			}));
		if (frm.doc.statut !== "Publié" && (frm.doc.affectations || []).length) {
			frm.add_custom_button(__("Publier et prévenir les surveillants"), () =>
				frappe.xcall(api + "publier_plan", { plan: frm.doc.name }).then(() => frm.reload_doc())).addClass("btn-primary");
		}
		frm.add_custom_button(__("Fiche de répartition (PDF)"), () =>
			window.open(`/api/method/${api}telecharger_repartition?plan=${encodeURIComponent(frm.doc.name)}`));
	},
});
