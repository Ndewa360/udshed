// Changement de classe d'une inscription annuelle (filière et/ou niveau), sans réimport.
// Udshed.changerClasse({ reinscription | student, onDone }) — Liste des inscriptions, fiche étudiant,
// formulaire de l'inscription annuelle (udshed/utils/inscriptions_annuelles.py : changer_classe).
(function () {
	if (typeof frappe === "undefined") return;
	window.Udshed = window.Udshed || {};
	const API = "udshed.utils.inscriptions_annuelles.";
	const ROLES = ["System Manager", "Registration Manager", "Agent de scolarité"];
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));

	Udshed.peutChangerClasse = () => frappe.session.user === "Administrator" || frappe.user.has_role(ROLES);

	Udshed.changerClasse = function ({ reinscription, student, onDone } = {}) {
		frappe.xcall(API + "apercu_changement_classe", { reinscription, student }).then((a) => {
			const alertes = [];
			if (a.notes) alertes.push(__("{0} note(s) déjà saisie(s) dans la classe actuelle : elles restent attachées à {1} et ne sont pas déplacées.", [a.notes, esc(a.filiere)]));
			if ((a.dettes || []).length) alertes.push(__("Dettes d'années antérieures : {0}. Gardées si la filière ne change pas, retirées sinon.", [a.dettes.map(esc).join(", ")]));
			const d = new frappe.ui.Dialog({
				title: __("Changer de classe — {0}", [a.nom]),
				fields: [
					{ fieldtype: "HTML", fieldname: "actuelle", options: `<p>${__("Classe actuelle ({0}) : <b>{1} — {2}</b>", [esc(a.academic_year), esc(a.filiere), esc(a.niveau)])}</p>` },
					{
						fieldtype: "Link", fieldname: "filiere", label: __("Nouvelle filière"), options: "Field of study",
						reqd: 1, default: a.filiere,
						onchange() {
							const f = d.get_value("filiere");
							if (!f) return;
							frappe.xcall(API + "niveaux_filiere", { filiere: f }).then((niveaux) => {
								niveaux = niveaux || [];
								const avant = d.get_value("niveau");
								d.fields_dict.niveau.df.options = niveaux;
								d.fields_dict.niveau.refresh();
								// Même niveau gardé quand il existe dans la nouvelle filière (cas le plus courant).
								const meme = niveaux.find((n) => (n || "").toLowerCase() === (avant || a.niveau || "").toLowerCase());
								d.set_value("niveau", meme || niveaux[0] || "");
							});
						},
					},
					{ fieldtype: "Select", fieldname: "niveau", label: __("Nouveau niveau"), reqd: 1, options: a.niveaux || [], default: a.niveau },
					{ fieldtype: "Small Text", fieldname: "motif", label: __("Motif (gardé dans l'historique)") },
					{
						fieldtype: "HTML", fieldname: "infos", options: `<div class="small text-muted">
							<p>${__("L'inscription de l'année est déplacée (jamais dupliquée) : matières de la nouvelle classe, frais non entamés ajustés, fiche étudiant et fiche d'inscription mises à jour. Le matricule ne change pas.")}</p>
							${alertes.map((t) => `<p class="text-warning">${t}</p>`).join("")}</div>`,
					},
				],
				primary_action_label: __("Changer de classe"),
				primary_action(v) {
					frappe.xcall(API + "changer_classe", { reinscription: a.reinscription, filiere: v.filiere, niveau: v.niveau, motif: v.motif || "" })
						.then((r) => {
							d.hide();
							const suite = [];
							if ((r.a_completer || []).length) suite.push(__("à compléter : {0}", [r.a_completer.join(" ; ")]));
							if ((r.dettes_retirees || []).length) suite.push(__("dettes retirées : {0}", [r.dettes_retirees.join(", ")]));
							frappe.show_alert({
								message: __("Classe changée : {0} — {1}", [esc(r.filiere), esc(r.niveau)]) + (suite.length ? " (" + esc(suite.join(" ; ")) + ")" : ""),
								indicator: suite.length ? "orange" : "green",
							}, 8);
							if (typeof onDone === "function") onDone(r);
						});
				},
			});
			d.show();
		});
	};
})();
