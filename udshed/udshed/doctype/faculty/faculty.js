// Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
// For license information, please see license.txt

// Tarifs des vacations : la colonne « Niveau » ne sert que sur la fiche de la filière.
frappe.ui.form.on("Faculty", {
	onload(frm) {
		["taux_vacation", "prestations_vacation"].forEach((champ) => {
			const grid = frm.fields_dict[champ] && frm.fields_dict[champ].grid;
			if (grid) grid.update_docfield_property("niveau", "hidden", 1);
		});
	},
});
