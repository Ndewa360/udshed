// Événement : occupe le planning des classes et les salles choisies.
// À chaque enregistrement, les cours déjà programmés sur la plage sont listés : l'utilisateur confirme leur
// suppression, ou l'événement n'est pas enregistré (le serveur refuse aussi : evenement.py).
frappe.ui.form.on("Evenement", {
	setup(frm) {
		frm.set_query("filiere", "publics", (doc, cdt, cdn) => {
			const r = locals[cdt][cdn];
			return r.faculte ? { filters: { faculte: r.faculte } } : {};
		});
		frm.set_query("niveau", "publics", (doc, cdt, cdn) => ({ filters: { parent: locals[cdt][cdn].filiere || "" } }));
		frm.set_query("salle", "salles", (doc, cdt, cdn) => {
			const r = locals[cdt][cdn];
			return r.batiment ? { filters: { parent: r.batiment } } : {};
		});
	},
	type_evenement: (frm) => titre_intervenants(frm),
	refresh(frm) {
		titre_intervenants(frm);
		if (frm.is_new() || !frappe.model.can_read("Evenement")) return;
		frm.add_custom_button(__("Participants et présences"), () => {
			frappe.route_options = { evenement: frm.doc.name };
			frappe.set_route("evenements");
		});
	},
	before_save(frm) {
		return module_evenements().then((M) => M.confirmer(frm.doc)).then((noms) => {
			if (noms === null) {
				frappe.validated = false;
				frappe.show_alert({ message: __("Événement non enregistré : les cours sont conservés."), indicator: "orange" });
				return;
			}
			frm.doc.seances_confirmees = JSON.stringify(noms);
		});
	},
});

// Conférenciers, accompagnateurs ou intervenants selon le type (udshed/utils/evenements.py : INTERVENANTS).
function titre_intervenants(frm) {
	const titres = { "Conférence": __("Conférenciers"), "Sortie scolaire": __("Accompagnateurs") };
	const titre = titres[frm.doc.type_evenement] || __("Intervenants");
	const grille = (frm.fields_dict.intervenants || {}).grid;
	// Frappe ne redessine pas le titre d'un tableau quand sa propriété change.
	if (grille) $(grille.wrapper).find("label.control-label").first().text(titre);
}

frappe.ui.form.on("Evenement Intervenant", {
	enseignant(frm, cdt, cdn) {
		if (locals[cdt][cdn].enseignant) frappe.model.set_value(cdt, cdn, "nom", "");
	},
});

frappe.ui.form.on("Evenement Public", {
	faculte(frm, cdt, cdn) {
		const r = locals[cdt][cdn];
		if (r.filiere) frappe.model.set_value(cdt, cdn, { filiere: "", niveau: "" });
	},
	filiere(frm, cdt, cdn) {
		if (locals[cdt][cdn].niveau) frappe.model.set_value(cdt, cdn, "niveau", "");
	},
});

frappe.ui.form.on("Evenement Salle", {
	batiment(frm, cdt, cdn) {
		if (locals[cdt][cdn].salle) frappe.model.set_value(cdt, cdn, "salle", "");
	},
});

// Module du paquet udshed.bundle.js, chargé à la demande s'il manque (paquet pas encore recompilé).
function module_evenements() {
	if (window.Udshed && Udshed.Evenements) return Promise.resolve(Udshed.Evenements);
	return new Promise((ok) => frappe.require("/assets/udshed/js/udshed/evenements.js", () => ok(Udshed.Evenements)));
}
