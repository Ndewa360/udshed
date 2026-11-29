// Acquis antérieurs : la scolarité propose, le doyen / vice-doyen valide ou rejette.
frappe.ui.form.on("Acquis Anterieur", {
	refresh(frm) {
		if (frm.is_new()) return;
		const roles = frappe.user_roles;
		const decideur = ["Doyen", "Vice-Doyen", "System Manager"].some(r => roles.includes(r));
		const indic = { "Proposé": "orange", "Validé": "green", "Rejeté": "red" }[frm.doc.statut] || "gray";
		frm.page.set_indicator(__(frm.doc.statut), indic);
		const appel = (method, motif) => frappe.call({
			method: `udshed.utils.acquis_anterieurs.${method}`, args: { name: frm.doc.name, motif }, freeze: true,
		}).then(() => frm.reload_doc());
		if (decideur && frm.doc.statut === "Proposé") {
			frm.add_custom_button(__("Valider la reconnaissance"), () => frappe.prompt(
				{ fieldtype: "Small Text", fieldname: "motif", label: __("Observation (facultatif)") },
				(v) => appel("valider", v.motif), __("Valider les acquis antérieurs")), __("Décision"));
			frm.add_custom_button(__("Rejeter"), () => frappe.prompt(
				{ fieldtype: "Small Text", fieldname: "motif", label: __("Motif du rejet"), reqd: 1 },
				(v) => appel("rejeter", v.motif), __("Rejeter les acquis antérieurs")), __("Décision"));
		}
		if (decideur && frm.doc.statut !== "Proposé") {
			frm.add_custom_button(__("Revoir la décision"), () => frappe.prompt(
				{ fieldtype: "Small Text", fieldname: "motif", label: __("Motif"), reqd: 1 },
				(v) => appel("revoir", v.motif), __("Repasser en proposition")), __("Décision"));
		}
		if (frm.doc.student) {
			frm.add_custom_button(__("Fiche étudiant"), () => frappe.set_route("Form", "Student", frm.doc.student));
		}
	},
	niveau_entree(frm) { proposer_niveaux(frm); },
	filiere(frm) { proposer_niveaux(frm); },
});

// Niveaux proposés d'office : ceux qui précèdent le niveau d'entrée (modifiable).
function proposer_niveaux(frm) {
	if (!frm.is_new() || !frm.doc.filiere || !frm.doc.niveau_entree || (frm.doc.niveaux || []).length) return;
	frappe.call({
		method: "udshed.utils.acquis_anterieurs.niveaux_a_reconnaitre",
		args: { filiere: frm.doc.filiere, niveau_entree: frm.doc.niveau_entree },
	}).then((r) => {
		(r.message || []).forEach(n => frm.add_child("niveaux", { niveau: n, reconnaissance: "Entière" }));
		frm.refresh_field("niveaux");
	});
}
