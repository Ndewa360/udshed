// Tarifs des vacations : la colonne « Niveau » propose les niveaux de la filière (libellés).
function udshed_niveaux_tarifs(frm) {
	const niveaux = [...new Set((frm.doc.field_of_study_level || []).map((r) => r.level).filter(Boolean))];
	["taux_vacation", "prestations_vacation"].forEach((champ) => {
		const grid = frm.fields_dict[champ] && frm.fields_dict[champ].grid;
		if (!grid) return;
		grid.update_docfield_property("niveau", "options", [""].concat(niveaux).join("\n"));
		grid.refresh();
	});
}

frappe.ui.form.on("Field of study", {
	refresh: udshed_niveaux_tarifs,
	before_save: function (frm) {
		if (frm.doc.field_of_study_level.length == 0) {
			frappe.show_alert({ message:__('Niveaux d\'études manquants.'), indicator:'red' });
			frappe.throw(null);
		}
	},
});

frappe.ui.form.on("Field of study Level", {
	field_of_study_level_add: function (frm, cdt, cdn) {
		let row = locals[cdt][cdn];
		let max_order = 0;
		$.each(frm.doc.field_of_study_level, function (_i, r) {
			if (r.name !== row.name && (r.order || 0) > max_order) {
				max_order = r.order || 0;
			}
		});
		row.order = max_order + 1;
		frm.refresh_field("field_of_study_level");
	},

	order: function (frm, cdt, cdn) {
		let row = locals[cdt][cdn];
		if (!row.order || row.order < 1) {
			row.order = 1;
			frm.refresh_field("field_of_study_level");
		}
	},

	level: udshed_niveaux_tarifs,
	field_of_study_level_remove: udshed_niveaux_tarifs,

	field_of_study_level_move: function (frm, cdt, cdn) {
		// Après un drag & drop, l'ordre = la position de la ligne dans le tableau
		$.each(frm.doc.field_of_study_level, function (i, r) {
			r.order = i + 1;
		});
		frm.refresh_field("field_of_study_level");
	},
});
