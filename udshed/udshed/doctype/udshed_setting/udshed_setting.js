// Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
// For license information, please see license.txt

// Matricules : aperçu du prochain matricule avec les réglages saisis (avant enregistrement).
frappe.ui.form.on("Udshed Setting", {
	refresh: (frm) => {
		apercu_matricule(frm);
		// Réglages des modules non inclus dans la licence : masqués (les valeurs sont conservées).
		const masques = (frappe.boot.udshed_licence && frappe.boot.udshed_licence.reglages_masques) || [];
		masques.forEach((champ) => frm.fields_dict[champ] && frm.set_df_property(champ, "hidden", 1));
		if (frappe.user.has_role("System Manager")) {
			// Module du paquet udshed.bundle.js, chargé à la demande s'il manque (paquet pas encore recompilé).
			frm.add_custom_button(__("Diagnostic des e-mails"), () => {
				if (window.Udshed && Udshed.Envois) return Udshed.Envois.diagnostic();
				frappe.require("/assets/udshed/js/udshed/envois.js", () => Udshed.Envois && Udshed.Envois.diagnostic());
			});
		}
	},
	// Le planning ouvert ensuite suit tout de suite le réglage, sans recharger la page.
	after_save: (frm) => {
		frappe.boot.udshed_planning_jours = { nombre: frm.doc.inclure_dimanche_planning ? 7 : 6 };
	},
	format_matricule: (frm) => apercu_matricule(frm),
	mode_lettre_matricule: (frm) => apercu_matricule(frm),
	lettre_matricule_fixe: (frm) => apercu_matricule(frm),
});

function apercu_matricule(frm) {
	const champ = frm.get_field("apercu_matricule");
	if (!champ) return;
	frappe.call({
		method: "udshed.utils.matricule.apercu",
		args: {
			format_matricule: frm.doc.format_matricule,
			mode_lettre_matricule: frm.doc.mode_lettre_matricule,
			lettre_matricule_fixe: frm.doc.lettre_matricule_fixe,
		},
		error_msg: " ",
		callback: (r) => {
			const m = r.message || {};
			champ.$wrapper.html(`<div class="text-muted small">${__("Prochain matricule")} (${frappe.utils.escape_html(m.annee || "")}) :</div>
				<div style="font-size:18px;font-weight:600;letter-spacing:1px">${frappe.utils.escape_html(m.exemple || "—")}</div>`);
		},
	}).fail(() => champ.$wrapper.html(`<div class="text-danger small">${__("Format invalide")}</div>`));
}

// Configuration générale des vacations : la colonne « Niveau » des prestations ne sert que sur la fiche de la filière.
frappe.ui.form.on("Udshed Setting", {
	onload(frm) {
		const grid = frm.fields_dict.prestations_vacation && frm.fields_dict.prestations_vacation.grid;
		if (grid) grid.update_docfield_property("niveau", "hidden", 1);
	},
});
