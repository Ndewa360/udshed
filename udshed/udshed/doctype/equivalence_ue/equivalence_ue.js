// Correspondance entre grilles : UE remplacée par une UE de la nouvelle grille, ou matière à matière.
frappe.ui.form.on("Equivalence UE", {
	setup(frm) {
		const ues = () => ({ query: "udshed.api.equivalences.ues_de_la_filiere", filters: { filiere: frm.doc.filiere || "" } });
		frm.set_query("ancienne_ue", ues);
		frm.set_query("nouvelle_ue", ues);
	},
	refresh(frm) {
		if (frm.doc.type_equivalence !== "Matière") {
			frm.set_intro(__("L'étudiant en dette sur l'ancienne UE refera toutes les matières de la nouvelle UE (dans sa classe d'origine). Valider la nouvelle UE solde l'ancienne."), "blue");
		}
	},
});
