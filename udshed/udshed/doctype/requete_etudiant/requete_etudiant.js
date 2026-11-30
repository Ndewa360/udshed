// Requête étudiante : prise en charge, réponse, rejet, clôture, accès à la note (réclamation).
// Doyen / vice-doyen : transfert à l'enseignant de la matière pour avis ; l'enseignant répond (et propose la nouvelle
// note) ; la requête revient au doyen, qui approuve la correction (« Correction de note liée ») puis répond.
frappe.ui.form.on("Requete Etudiant", {
	refresh(frm) {
		if (frm.is_new() || ["Répondue", "Rejetée", "Clôturée"].includes(frm.doc.statut)) return;
		const api = "udshed.api.requetes.";
		frappe.call(api + "droits_requete", { requete: frm.doc.name }).then((r) => {
			const d = r.message || {};
			if (d.repondre_enseignant) return boutons_enseignant(frm, d, api);
			if (!d.traiter) {
				if (frm.doc.destinataire === "Enseignant de la matière")
					frm.dashboard.set_headline(__("Requête chez l'enseignant de la matière ({0}) : sa réponse vous reviendra.",
						[frappe.utils.escape_html(frm.doc.enseignant || "")]));
				return;
			}
			boutons_traitement(frm, d, api);
		});
	},
});

function boutons_traitement(frm, d, api) {
	if (frm.doc.statut === "Soumise") {
		frm.add_custom_button(__("Prendre en charge"), () =>
			frappe.call(api + "prendre_en_charge", { requete: frm.doc.name }).then(() => frm.reload_doc()));
	}
	const repondre = (statut) => frappe.prompt(
		{ fieldname: "reponse", fieldtype: "Small Text", label: __("Réponse à l'étudiant"), reqd: 1, default: frm.doc.reponse },
		(v) => frappe.call(api + "repondre", { requete: frm.doc.name, reponse: v.reponse, statut }).then(() => frm.reload_doc()),
		statut === "Rejetée" ? __("Rejeter la requête") : __("Répondre"));
	frm.add_custom_button(__("Répondre"), () => repondre("Répondue")).addClass("btn-primary");
	// Réorienter vers le bon service (décanat, doyen, comptabilité, DAA, Rectorat, Président).
	frm.add_custom_button(__("Transférer"), () => frappe.prompt([
		{ fieldname: "destinataire", fieldtype: "Select", label: __("Nouveau destinataire"), reqd: 1,
		  options: (frappe.meta.get_docfield("Requete Etudiant", "destinataire").options || "").split("\n")
			.filter((o) => o && o !== frm.doc.destinataire && o !== "Enseignant de la matière") },
		{ fieldname: "note", fieldtype: "Small Text", label: __("Note (transmise à l'étudiant)") },
	], (v) => frappe.call(api + "transferer", { requete: frm.doc.name, ...v }).then(() => frm.reload_doc()),
	__("Transférer la requête")));
	if (d.transferer_enseignant) {
		frm.add_custom_button(__("Transférer à l'enseignant"), () => frappe.prompt([
			{ fieldname: "enseignant", fieldtype: "Select", label: __("Enseignant de la matière"), reqd: 1,
			  options: d.enseignants.join("\n"), default: d.enseignants[0] },
			{ fieldname: "note", fieldtype: "Small Text", label: __("Consigne pour l'enseignant") },
		], (v) => frappe.call(api + "transferer_enseignant", { requete: frm.doc.name, ...v }).then(() => frm.reload_doc()),
		__("Demander l'avis de l'enseignant")));
	}
	frm.add_custom_button(__("Rejeter"), () => repondre("Rejetée"));
	frm.add_custom_button(__("Clôturer"), () => repondre("Clôturée"));
	if (frm.doc.correction_note) {
		frm.add_custom_button(__("Correction de note liée"), () => frappe.set_route("Form", "Correction Note", frm.doc.correction_note));
	} else if (frm.doc.type_requete === "Réclamation de note") {
		frm.add_custom_button(__("Ouvrir la note pour correction"), () =>
			frappe.call(api + "note_concernee", { requete: frm.doc.name }).then((r) =>
				frappe.set_route("Form", "Session Examen Note", r.message)));
	}
}

// Enseignant consulté : sa réponse, et pour une réclamation la nouvelle note proposée (appliquée par le doyen).
function boutons_enseignant(frm, d, api) {
	frm.dashboard.set_headline(__("Le doyen / vice-doyen vous demande votre avis sur cette requête."));
	frm.add_custom_button(__("Répondre au doyen"), () => {
		const champs = [{ fieldname: "reponse", fieldtype: "Small Text", label: __("Votre réponse"), reqd: 1 }];
		if ((d.composantes || []).length) {
			champs.push({ fieldtype: "HTML", fieldname: "aide", options: `<p class="text-muted small">${__("Pour corriger la note, indiquez la nouvelle valeur des composantes concernées (laissez vide sinon). La correction sera appliquée par le doyen / vice-doyen.")}</p>` });
			d.composantes.forEach((c, i) => champs.push({
				// Champ texte : vide = pas de correction (un champ numérique vaudrait 0 par défaut).
				fieldname: "c" + i, fieldtype: "Data", label: `${c.composante} (${__("actuelle")} : ${c.valeur == null ? "—" : c.valeur})`,
			}));
		}
		frappe.prompt(champs, (v) => {
			const lignes = (d.composantes || [])
				.map((c, i) => ({ champ: c.champ, brut: String(v["c" + i] || "").trim().replace(",", ".") }))
				.filter((l) => l.brut !== "")
				.map((l) => ({ champ: l.champ, nouvelle_valeur: parseFloat(l.brut) }));
			if (lignes.some((l) => isNaN(l.nouvelle_valeur) || l.nouvelle_valeur < 0 || l.nouvelle_valeur > 20)) {
				frappe.msgprint(__("Une note doit être un nombre entre 0 et 20."));
				return;
			}
			frappe.call(api + "repondre_enseignant", { requete: frm.doc.name, reponse: v.reponse, lignes })
				.then(() => frm.reload_doc());
		}, __("Avis de l'enseignant"), __("Envoyer"));
	}).addClass("btn-primary");
}
