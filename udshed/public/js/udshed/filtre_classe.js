// Filtre « Classe » commun (Planning, Grille d'enseignement, Fiches de cours, Saisie des notes) : filière + niveau
// en un seul champ avec recherche, liste fournie par le serveur selon le rôle (udshed.api.filtre_classe.classes).
// La classe et le semestre choisis sont mémorisés et partagés entre ces pages.
window.Udshed = window.Udshed || {};

window.Udshed.FiltreClasse = window.Udshed.FiltreClasse || {
	_lire(cle) {
		try { return localStorage.getItem(`${cle}.${frappe.session.user}`); } catch (e) { return null; }
	},
	_ecrire(cle, valeur) {
		try {
			if (valeur) localStorage.setItem(`${cle}.${frappe.session.user}`, valeur);
		} catch (e) { /* stockage indisponible : sans effet */ }
	},
	memoire() { return this._lire("udshed.classe"); },
	retenir(niveau) { this._ecrire("udshed.classe", niveau); },
	semestre() {
		const s = this._lire("udshed.semestre");
		return ["Semestre 1", "Semestre 2"].includes(s) ? s : null;
	},
	retenirSemestre(s) { this._ecrire("udshed.semestre", s); },
	annee() { return (window.Udshed.Session && Udshed.Session.annee()) || null; },

	/**
	 * Ajoute le champ « Classe » à la page (tout de suite, pour garder l'ordre des filtres) puis charge la liste.
	 * options : usage (planning | grille | cours | notes), initial (classe imposée : lien, adresse…),
	 *   vide (ne rien présélectionner), change(classe|null), pret(ctrl) une fois la liste chargée.
	 * Classe : {value, label, description, filiere, faculty, niveau_label}.
	 */
	creer(page, options = {}) {
		const FC = this;
		const admin = frappe.user.has_role("System Manager") || frappe.session.user === "Administrator";
		const ctrl = { classes: [], courante: null };
		ctrl.trouver = (n) => ctrl.classes.find((c) => String(c.value) === String(n || "")) || null;
		const field = page.add_field({
			fieldtype: "Autocomplete",
			label: __("Classe"),
			fieldname: "classe",
			options: [],
			max_items: 200,
			change() {
				if (!ctrl.charge) return;
				const c = ctrl.trouver(this.get_value());
				if ((c && c.value) === (ctrl.courante && ctrl.courante.value)) return;
				ctrl.courante = c;
				if (c) FC.retenir(c.value);
				if (options.change) options.change(c);
			},
		});
		ctrl.field = field;
		// Choisir une classe sans déclencher `change` (navigation interne : barre des classes…). Une classe hors
		// liste (cours lié d'une autre filière, par exemple) est ajoutée si sa description complète est fournie.
		ctrl.choisir = (niveau, classe) => {
			let c = ctrl.trouver(niveau);
			if (!c && classe && classe.value) {
				ctrl.classes.push(classe);
				field.set_data(ctrl.classes);
				c = classe;
			}
			ctrl.courante = c;
			field.set_input(c ? c.value : "");
			if (c) FC.retenir(c.value);
			return c;
		};
		ctrl.pret = frappe.xcall("udshed.api.filtre_classe.classes", { usage: options.usage || "planning", academic_year: FC.annee() })
			.catch(() => [])
			.then((classes) => {
				ctrl.classes = classes || [];
				field.set_data(ctrl.classes);
				const seule = ctrl.classes.length === 1 ? ctrl.classes[0] : null;
				ctrl.courante = ctrl.trouver(options.initial) || (options.vide ? seule : (ctrl.trouver(FC.memoire()) || seule
					|| (!admin && options.premier !== false ? ctrl.classes[0] || null : null)));
				if (ctrl.courante) {
					field.set_input(ctrl.courante.value);
					FC.retenir(ctrl.courante.value);
				}
				if (!ctrl.classes.length && !admin) field.$wrapper.hide();
				if (seule && !admin) field.$input.prop("disabled", true).attr("title", __("Seule classe de votre périmètre."));
				ctrl.charge = true;
				if (options.pret) options.pret(ctrl);
				return ctrl;
			});
		return ctrl;
	},
};
