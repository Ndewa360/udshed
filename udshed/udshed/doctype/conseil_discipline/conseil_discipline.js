// Conseil de discipline : convocation des étudiants, clôture (mesures créées), procès-verbal.
frappe.ui.form.on("Conseil Discipline", {
	refresh(frm) {
		if (frm.is_new()) return;
		const api = "udshed.utils.discipline.";
		if (frm.doc.statut === "Brouillon") {
			frm.add_custom_button(__("Convoquer les étudiants"), () =>
				frappe.xcall(api + "convoquer", { conseil: frm.doc.name }).then(() => frm.reload_doc()));
		}
		if (frm.doc.statut !== "Clôturé") {
			frm.add_custom_button(__("Clôturer et appliquer les décisions"), () =>
				frappe.confirm(__("Les décisions seront appliquées (mesures, pénalités) et les étudiants prévenus. Continuer ?"),
					() => frappe.xcall(api + "cloturer", { conseil: frm.doc.name }).then(() => frm.reload_doc()))).addClass("btn-primary");
		}
		frm.add_custom_button(__("Procès-verbal (PDF)"), () =>
			window.open(`/api/method/${api}telecharger_pv?conseil=${encodeURIComponent(frm.doc.name)}`));
	},
});
