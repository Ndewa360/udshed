// Surveillance d'une épreuve : tirage au sort, groupe du plan, rapport, état des surveillances.
frappe.ui.form.on("Surveillance Examen", {
	refresh(frm) {
		if (frm.is_new()) return;
		const api = "udshed.utils.surveillance.";
		frm.add_custom_button(__("État des surveillances (PDF)"), () => frappe.prompt([
			{ fieldname: "debut", fieldtype: "Date", label: __("Du"), reqd: 1, default: frm.doc.date },
			{ fieldname: "fin", fieldtype: "Date", label: __("Au"), reqd: 1, default: frm.doc.date },
			{ fieldname: "type_epreuve", fieldtype: "Select", label: __("Type"), options: ["", "Examen", "Contrôle continu", "Rattrapage", "Concours"] },
		], (v) => window.open(`/api/method/${api}telecharger_etat?` + $.param({ faculte: frm.doc.faculte, ...v })),
		__("État des surveillances")));
		frm.add_custom_button(__("Rapport"), () => frappe.prompt([
			{ fieldname: "nb_presents", fieldtype: "Int", label: __("Étudiants présents"), default: frm.doc.nb_presents },
			{ fieldname: "nb_copies", fieldtype: "Int", label: __("Copies remises"), default: frm.doc.nb_copies },
			{ fieldname: "incidents", fieldtype: "Small Text", label: __("Incidents"), default: frm.doc.incidents },
			{ fieldname: "rapport", fieldtype: "Text", label: __("Rapport"), reqd: 1, default: frm.doc.rapport },
		], (v) => frappe.xcall(api + "rediger_rapport", { surveillance: frm.doc.name, ...v }).then(() => frm.reload_doc()),
		__("Rapport de surveillance")));
		if (frm.doc.statut === "Planifiée") {
			frm.add_custom_button(__("Tirer au sort"), () => {
				frappe.prompt([
					{ fieldname: "nombre", fieldtype: "Int", label: __("Nombre de surveillants"), default: frm.doc.nombre_surveillants || 2, reqd: 1 },
					{ fieldname: "toutes_facultes", fieldtype: "Check", label: __("Puiser dans toutes les facultés") },
				], (v) => frappe.xcall(api + "tirer_au_sort", { surveillance: frm.doc.name, ...v }).then(() => frm.reload_doc()),
				__("Désigner des surveillants au hasard"));
			}, __("Surveillants"));
			frm.add_custom_button(__("Groupe du plan"), () =>
				frappe.xcall(api + "depuis_plan", { surveillance: frm.doc.name }).then(() => frm.reload_doc()), __("Surveillants"));
			frm.add_custom_button(__("Prévenir les surveillants"), () =>
				frappe.xcall(api + "prevenir", { surveillance: frm.doc.name }).then((n) =>
					frappe.show_alert({ message: __("{0} surveillant(s) prévenu(s).", [n]), indicator: "green" })), __("Surveillants"));
		}
	},
});
