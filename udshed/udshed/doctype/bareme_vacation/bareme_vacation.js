// Barème de vacation : niveaux de la filière choisie (classe précise, facultative).
frappe.ui.form.on("Bareme Vacation", {
	refresh(frm) { niveaux_bareme(frm); },
	filiere(frm) {
		frm.set_value("niveau", "");
		niveaux_bareme(frm);
	},
	portee(frm) {
		if (frm.doc.portee !== "Faculté") frm.set_value("faculte", "");
		if (frm.doc.portee !== "Filière") { frm.set_value("filiere", ""); frm.set_value("niveau", ""); }
	},
});

function niveaux_bareme(frm) {
	if (!frm.doc.filiere) {
		frm.set_df_property("niveau", "options", [""]);
		return;
	}
	frappe.xcall("udshed.utils.bareme_vacations.niveaux", { filiere: frm.doc.filiere }).then((liste) => {
		frm.set_df_property("niveau", "options",
			[{ value: "", label: __("Toute la filière") }].concat((liste || []).map((n) => ({ value: n.name, label: n.level }))));
		frm.refresh_field("niveau");
	});
}
