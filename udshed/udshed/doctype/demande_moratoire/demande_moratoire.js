// Demande de moratoire : avis du comptable, décision du Recteur / Vice-Recteur, document de décision.
frappe.ui.form.on("Demande Moratoire", {
	refresh(frm) {
		if (frm.is_new()) return;
		const roles = frappe.user_roles;
		const api = "udshed.utils.moratoire.";
		const ouvert = ["Demandée", "En étude"].includes(frm.doc.statut);
		if (ouvert && (roles.includes("Comptable") || roles.includes("System Manager"))) {
			frm.add_custom_button(__("Avis du comptable"), () => {
				frappe.prompt([
					{ fieldname: "avis", fieldtype: "Select", label: __("Avis"), options: ["Favorable", "Réservé", "Défavorable"], reqd: 1 },
					{ fieldname: "commentaire", fieldtype: "Small Text", label: __("Commentaire") },
				], (v) => frappe.xcall(api + "donner_avis", { demande: frm.doc.name, ...v }).then(() => frm.reload_doc()),
				__("Avis du comptable"));
			});
		}
		if (ouvert && (roles.includes("Recteur") || roles.includes("Vice-Recteur") || roles.includes("System Manager"))) {
			frm.add_custom_button(__("Accorder"), () => {
				frappe.prompt([
					{ fieldname: "date_moratoire", fieldtype: "Date", label: __("Nouvelle échéance"), reqd: 1,
					  default: frm.doc.date_souhaitee },
					{ fieldname: "montant_accorde", fieldtype: "Currency", label: __("Montant accordé"), reqd: 1,
					  default: frm.doc.montant },
					{ fieldname: "motif", fieldtype: "Small Text", label: __("Observations") },
				], (v) => frappe.xcall(api + "decider", { demande: frm.doc.name, decision: "Accordée", ...v })
					.then(() => frm.reload_doc()), __("Accorder le moratoire"));
			}, __("Décision"));
			frm.add_custom_button(__("Refuser"), () => {
				frappe.prompt([{ fieldname: "motif", fieldtype: "Small Text", label: __("Motif du refus"), reqd: 1 }],
					(v) => frappe.xcall(api + "decider", { demande: frm.doc.name, decision: "Refusée", ...v })
						.then(() => frm.reload_doc()), __("Refuser le moratoire"));
			}, __("Décision"));
		}
		if (["Accordée", "Refusée", "Respectée", "Non respectée"].includes(frm.doc.statut)) {
			frm.add_custom_button(__("Décision (PDF)"), () =>
				window.open(`/api/method/${api}telecharger_decision?demande=${encodeURIComponent(frm.doc.name)}`));
		}
	},
});
