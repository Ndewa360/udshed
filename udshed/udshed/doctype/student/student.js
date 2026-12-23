// Dialogue « Changer de classe » (public/js/udshed/changer_classe.js, dans udshed.bundle.js) : chargé à la demande
// si le bundle du navigateur est antérieur (cache, bench build pas encore relancé).
// Scripts de formulaire exécutés dans la portée globale : définitions partagées via window (pas de const).
window.udshed_changer_classe = window.udshed_changer_classe || function (args) {
	const pret = window.Udshed && Udshed.changerClasse ? Promise.resolve()
		: frappe.require("/assets/udshed/js/udshed/changer_classe.js");
	return Promise.resolve(pret).then(() => Udshed.changerClasse(args));
};
window.UDSHED_ROLES_CLASSE = window.UDSHED_ROLES_CLASSE || ["System Manager", "Registration Manager", "Agent de scolarité"];

frappe.ui.form.on("Student", {

	refresh(frm) {
		// Dossier disciplinaire (absences par niveau, sanctions, recompenses) : udshed/utils/discipline.py
		if (!frm.is_new()) {
			frm.add_custom_button(__("Dossier disciplinaire"), () =>
				window.open(`/api/method/udshed.utils.discipline.telecharger_dossier?student=${encodeURIComponent(frm.doc.name)}`),
				__("Documents"));
			frm.add_custom_button(__("Nouvelle mesure disciplinaire"), () =>
				frappe.new_doc("Mesure Disciplinaire", { student: frm.doc.name }), __("Documents"));
			// Mauvaise classe à l'inscription : correction directe (dernière inscription annuelle).
			if (frappe.session.user === "Administrator" || frappe.user.has_role(window.UDSHED_ROLES_CLASSE))
				frm.add_custom_button(__("Changer de classe"), () =>
					window.udshed_changer_classe({ student: frm.doc.name, onDone: () => frm.reload_doc() }));
		}
		frm.set_df_property("cycle", "read_only", 1);
		frm.set_df_property("nom_complet", "read_only", 1);
		udshed_niveaux_etudiant(frm);

		// Afficher le matricule d'inscription en bleu en haut du formulaire
		if (!frm.is_new()) {
			frm.set_intro(`Matricule : ${frm.doc.matricule || frm.doc.name}`, "blue");
		}
	},

	nom(frm) {
		frm.set_value("nom_complet", `${frm.doc.matricule || ""} - ${frm.doc.nom || ""} ${frm.doc.prenom || ""}`.replace(/ - $/, "").replace(/^ - /, "").trim());
	},

	prenom(frm) {
		frm.set_value("nom_complet", `${frm.doc.matricule || ""} - ${frm.doc.nom || ""} ${frm.doc.prenom || ""}`.replace(/ - $/, "").replace(/^ - /, "").trim());
	},

	matricule(frm) {
		frm.set_value("nom_complet", `${frm.doc.matricule || ""} - ${frm.doc.nom || ""} ${frm.doc.prenom || ""}`.replace(/ - $/, "").replace(/^ - /, "").trim());
	},

	filiere(frm) {
		udshed_niveaux_etudiant(frm);
	},

	niveau_actuel(frm) {
		let level = frm.doc.niveau_actuel || "";
		if (!level) {
			frm.set_value("cycle", "");
			return;
		}

		let cycle = "Licence";
		if (level.startsWith("Licence")) {
			cycle = "Licence";
		} else if (level.startsWith("Master")) {
			cycle = "Master";
		} else if (level.startsWith("BTS")) {
			cycle = "BTS";
		}
		frm.set_value("cycle", cycle);
	}
});

// Niveau actuel : liste des niveaux de la filière de l'étudiant.
function udshed_niveaux_etudiant(frm) {
	if (!frm.doc.filiere) return;
	frappe.call({ method: "udshed.api.candidature.get_niveaux_filiere", args: { filiere: frm.doc.filiere } })
		.then((r) => frm.set_df_property("niveau_actuel", "options", r.message || []));
}
