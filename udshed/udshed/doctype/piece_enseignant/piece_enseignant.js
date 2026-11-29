// Pièce du dossier enseignant : validation ou rejet par le responsable des partenariats.
frappe.ui.form.on("Piece Enseignant", {
	refresh(frm) {
		if (frm.is_new()) return;
		const gestion = frappe.user_roles.some((r) => ["System Manager", "Responsable des partenariats"].includes(r));
		if (!gestion || frm.doc.statut !== "Déposée") return;
		const api = "udshed.utils.dossier_enseignant.controler_piece";
		frm.add_custom_button(__("Valider"), () =>
			frappe.xcall(api, { piece: frm.doc.name, statut: "Validée" }).then(() => frm.reload_doc())).addClass("btn-primary");
		frm.add_custom_button(__("Rejeter"), () => frappe.prompt(
			{ fieldname: "commentaire", fieldtype: "Small Text", label: __("Motif (envoyé à l'enseignant)"), reqd: 1 },
			(v) => frappe.xcall(api, { piece: frm.doc.name, statut: "Rejetée", commentaire: v.commentaire }).then(() => frm.reload_doc()),
			__("Rejeter la pièce")));
	},
});
