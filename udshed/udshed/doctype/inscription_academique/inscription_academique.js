// Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
// For license information, please see license.txt

// Inscription académique.
// - Année académique : liste des années (par défaut, l'année de travail de la session).
// - Filière : celles du périmètre de l'utilisateur ; Niveau : liste des niveaux de la filière choisie.
// - Hors candidature (ajout manuel, arrivée en cours d'année) : après l'enregistrement, on génère le
//   matricule et le dossier étudiant (compte, UE de la classe, frais, e-mail) ; la fiche se télécharge.
const IA_API = "udshed.api.inscription_import_export.";
const IA_GESTION = ["System Manager", "Registration Manager", "Agent de scolarité"];

frappe.ui.form.on("Inscription Academique", {
	setup(frm) {
		// Filières du périmètre (agent de scolarité : ses filières ; doyen : sa faculté).
		frm.set_query("filiere", () => {
			const ctx = frm.__udshed_filieres;
			return ctx ? { filters: { name: ["in", ctx.length ? ctx : ["__aucune__"]] } } : {};
		});
		if (window.Udshed && Udshed.Session && Udshed.Session.actif()) {
			Udshed.Session.contexte().then((c) => {
				frm.__udshed_filieres = c && !c.global ? (c.filieres || []).map((f) => f.value) : null;
			}).catch(() => {});
		}
	},

	onload(frm) {
		if (frm.is_new() && !frm.doc.annee_academique) {
			const annee = (window.Udshed && Udshed.Session && Udshed.Session.annee()) || frappe.defaults.get_user_default("academic_year");
			if (annee) frm.set_value("annee_academique", annee);
		}
	},

	refresh(frm) {
		charger_niveaux(frm);
		const gestion = frappe.user.has_role(IA_GESTION);

		// Inscription hors candidature sans matricule : étape suivante = dossier étudiant.
		if (!frm.is_new() && !frm.doc.dossier_origine && !frm.doc.matricule && gestion) {
			frm.dashboard.set_headline_alert(
				__("Étape suivante : générer le matricule. Le dossier étudiant, son compte, ses UE et ses frais sont alors créés."),
				"orange");
			frm.add_custom_button(__("Générer le matricule et télécharger la fiche"), () => generer(frm)).addClass("btn-primary");
			return;
		}

		if (!frm.is_new()) {
			frm.add_custom_button(__("Télécharger la fiche PDF"), function () {
				const url =
					"/api/method/frappe.utils.print_format.download_pdf" +
					"?doctype=Inscription%20Academique" +
					"&name=" + encodeURIComponent(frm.doc.name) +
					"&format=Fiche%20Officielle%20UDM" +
					"&no_letterhead=1";
				window.open(url, "_blank");
			}, __("Actions"));
		}
		if (!frm.is_new() && frm.doc.matricule && gestion) {
			// Grille saisie après l'inscription : inscrire l'étudiant aux UE de sa classe.
			frm.add_custom_button(__("Inscrire aux UE de la classe"), () =>
				frappe.call({ method: IA_API + "inscrire_aux_ue", args: { inscription: frm.doc.name }, freeze: true })
					.then((r) => frappe.show_alert({
						message: r.message ? __("{0} UE inscrite(s).", [r.message]) : __("L'étudiant est déjà inscrit aux UE de l'année."),
						indicator: "green",
					})), __("Actions"));
			// Une fois le dossier créé, filière / niveau / année ne changent plus ici (réinscription).
			["filiere", "classe", "annee_academique"].forEach((f) => frm.set_df_property(f, "read_only", 1));
		}
	},

	after_save(frm) {
		// Enchaînement : la fiche enregistrée, proposer tout de suite la création du dossier étudiant.
		if (!frm.doc.dossier_origine && !frm.doc.matricule && frappe.user.has_role(IA_GESTION)) {
			frappe.confirm(
				__("Inscription enregistrée. Générer maintenant le matricule et créer le dossier étudiant (compte, UE, frais, e-mail) ?"),
				() => generer(frm));
		}
	},

	dossier_origine(frm) {
		if (frm.doc.dossier_origine) {
			frappe.call({
				method: "frappe.client.get_value",
				args: {
					doctype: "Session Inscription Candidate",
					filters: { name: frm.doc.dossier_origine },
					fieldname: ["full_name", "email", "birthdate", "birth_place", "phone", "filiere", "niveau"],
				},
				callback(r) {
					if (r.message) {
						const d = r.message;
						if (!frm.doc.nom_prenom) frm.set_value("nom_prenom", d.full_name);
						if (!frm.doc.email) frm.set_value("email", d.email);
						if (!frm.doc.date_naissance) frm.set_value("date_naissance", d.birthdate);
						if (!frm.doc.lieu_naissance) frm.set_value("lieu_naissance", d.birth_place);
						if (!frm.doc.telephone) frm.set_value("telephone", d.phone);
						if (!frm.doc.filiere) frm.set_value("filiere", d.filiere);
						if (!frm.doc.classe) frm.set_value("classe", d.niveau);
					}
				},
			});
		}
	},

	filiere(frm) {
		charger_niveaux(frm, true);
	},
});

function generer(frm) {
	frappe.call({
		method: IA_API + "generer_matricule_et_fiche",
		args: { inscription: frm.doc.name },
		freeze: true,
		freeze_message: __("Génération du matricule…"),
		callback(r) {
			if (!r.message) return;
			frappe.show_alert({ message: __("Matricule attribué : {0}", [r.message.matricule]), indicator: "green" });
			frm.reload_doc();
			window.open(r.message.pdf_url, "_blank");
		},
	});
}

// Liste des niveaux de la filière choisie (champ « Niveau »). `vider` : la filière vient de changer.
function charger_niveaux(frm, vider) {
	if (!frm.doc.filiere) {
		frm.set_df_property("classe", "options", []);
		return;
	}
	frappe.call({
		method: "udshed.api.candidature.get_niveaux_filiere",
		args: { filiere: frm.doc.filiere },
		callback(r) {
			const niveaux = r.message || [];
			frm.set_df_property("classe", "options", niveaux);
			frm.set_df_property("classe", "description", niveaux.length ? "" : __("Aucun niveau configuré pour cette filière."));
			if (vider && frm.doc.classe && !niveaux.includes(frm.doc.classe)) frm.set_value("classe", "");
			if (niveaux.length === 1 && !frm.doc.classe) frm.set_value("classe", niveaux[0]);
		},
	});
}
