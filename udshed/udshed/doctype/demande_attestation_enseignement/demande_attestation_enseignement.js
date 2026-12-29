// Demande d'attestation d'enseignement : transmission au vice-doyen, signature ou refus, téléchargement.
frappe.ui.form.on("Demande Attestation Enseignement", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.disable_save();
		const API = "udshed.utils.attestations_enseignement.";
		const roles = frappe.user_roles;
		const gestion = roles.includes("Responsable des partenariats") || roles.includes("System Manager");
		const appel = (m, args) => frappe.xcall(API + m, { demande: frm.doc.name, ...(args || {}) }).then(() => frm.reload_doc());
		const refuser = () => frappe.prompt([{ fieldname: "motif", fieldtype: "Small Text", label: __("Motif du refus"), reqd: 1 }],
			(v) => appel("refuser", v), __("Refuser l'attestation"));
		if (frm.doc.statut === "Demandée" && gestion) {
			frm.add_custom_button(__("Transmettre au vice-doyen"), () => frappe.prompt(
				[{ fieldname: "commentaire", fieldtype: "Small Text", label: __("Commentaire (facultatif)") }],
				(v) => appel("transmettre", v), __("Transmettre"))).addClass("btn-primary");
			frm.add_custom_button(__("Refuser"), refuser);
		}
		if (frm.doc.statut === "Transmise au vice-doyen") {
			frappe.db.get_value("Faculty", frm.doc.faculte, "vice_doyen").then((r) => {
				const vd = (r.message || {}).vice_doyen;
				if (vd === frappe.session.user || roles.includes("System Manager")) {
					frm.add_custom_button(__("Aperçu"), () =>
						window.open(`/api/method/${API}apercu?demande=${encodeURIComponent(frm.doc.name)}`, "_blank"));
					frm.add_custom_button(__("Signer l'attestation"), () => frappe.confirm(
						__("Signer l'attestation d'enseignement de {0} ?", [frappe.utils.escape_html(frm.doc.nom_enseignant)]),
						() => appel("signer"))).addClass("btn-primary");
					frm.add_custom_button(__("Refuser"), refuser);
				}
			});
		}
		if (frm.doc.statut === "Signée") {
			const url = (format) => `/api/method/${API}telecharger?demande=${encodeURIComponent(frm.doc.name)}&format=${format}`;
			frm.add_custom_button(__("PDF"), () => window.open(url("pdf")), __("Attestation signée"));
			frm.add_custom_button(__("Word"), () => window.open(url("docx")), __("Attestation signée"));
		}
	},
});
