// Événements : calendrier de la vie scolaire, participants et pointage des présences.
frappe.pages["evenements"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Événements"), single_column: true });
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
	const COULEURS = { "Conférence": "blue", "Sortie scolaire": "green", "Jour férié": "gray", "Autre": "orange" };
	const STATUTS = ["Inscrit", "Présent", "Absent", "Désisté"];
	const etat = { annee: null, type: "", statut: "", periode: "", annees: [], peut_gerer: false,
		evenements: [], presences: [] };

	$(`<style>
		.ev { max-width: 980px; margin: 0 auto; padding: 8px 12px 40px; }
		.ev-barre { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 14px; }
		.ev-barre select { width: auto; min-width: 150px; }
		.ev-carte { border: 1px solid var(--border-color); border-radius: 10px; padding: 12px 14px; margin-bottom: 8px;
			background: var(--card-bg); cursor: pointer; }
		.ev-carte:hover { border-color: var(--gray-400, #a0a7b4); }
		.ev-carte .ev-quand { color: var(--text-muted); font-size: 13px; }
		.ev-carte .ev-stats { font-size: 12px; color: var(--text-muted); white-space: nowrap; }
		.ev-entete { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
		.ev-titre { font-size: 18px; font-weight: 600; }
		.ev-actions { display: flex; flex-wrap: wrap; gap: 6px; margin: 12px 0; }
		.ev-outils { display: flex; align-items: center; gap: 6px; margin-bottom: 8px; }
		.ev-table { width: 100%; border-collapse: collapse; }
		.ev-table th, .ev-table td { padding: 7px 8px; border-bottom: 1px solid var(--border-color); text-align: left; }
		.ev-table th { font-size: 12px; color: var(--text-muted); font-weight: 600; }
		.ev-table select { width: auto; }
		.ev-vide { padding: 28px; text-align: center; color: var(--text-muted); border: 1px dashed var(--border-color); border-radius: 10px; }
		.ev-annule { opacity: .65; }
		@media (max-width: 640px) { .ev-entete { flex-direction: column; } .ev-barre select { min-width: 130px; } }
	</style>`).appendTo(page.main);
	const $racine = $(`<div class="ev"></div>`).appendTo(page.main);

	function appeler(methode, args = {}, type = "GET") {
		return frappe.call({ method: `udshed.api.evenements_gestion.${methode}`, args, type }).then((r) => r.message);
	}

	function charger() {
		const args = {};
		if (etat.annee) args.annee = etat.annee;
		if (etat.type) args.type_evenement = etat.type;
		if (etat.statut) args.statut = etat.statut;
		if (etat.periode) args.periode = etat.periode;
		appeler("liste", args).then((d) => {
			if (etat.annee === null) etat.annee = d.annee_courante || "";
			etat.annees = d.annees || [];
			etat.peut_gerer = d.peut_gerer;
			etat.evenements = d.evenements || [];
			lister();
		});
	}

	function options(valeurs, courant) {
		return valeurs.map(([valeur, libelle]) =>
			`<option value="${esc(valeur)}"${String(valeur) === String(courant) ? " selected" : ""}>${esc(libelle)}</option>`).join("");
	}

	function lister() {
		page.set_title(__("Événements"));
		page.clear_primary_action();
		const annees = [["", __("Toutes les années")]].concat(etat.annees.map((a) => [a, a]));
		const types = [["", __("Tous les types")], ["Conférence", __("Conférence")], ["Sortie scolaire", __("Sortie scolaire")],
			["Jour férié", __("Jour férié")], ["Autre", __("Autre")]];
		const statuts = [["", __("Tous les statuts")], ["Planifié", __("Planifié")], ["Annulé", __("Annulé")]];
		const periodes = [["", __("Toutes les dates")], ["avenir", __("À venir")], ["passes", __("Passés")]];
		const bouton = etat.peut_gerer
			? `<button class="btn btn-primary btn-sm ev-nouveau">${__("Nouvel événement")}</button>` : "";
		$racine.html(`<div class="ev-barre">
			<select class="form-control input-sm ev-annee">${options(annees, etat.annee)}</select>
			<select class="form-control input-sm ev-type">${options(types, etat.type)}</select>
			<select class="form-control input-sm ev-statut">${options(statuts, etat.statut)}</select>
			<select class="form-control input-sm ev-periode">${options(periodes, etat.periode)}</select>
			${bouton}
		</div><div class="ev-liste"></div>`);
		$racine.find(".ev-annee").on("change", function () { etat.annee = $(this).val(); charger(); });
		$racine.find(".ev-type").on("change", function () { etat.type = $(this).val(); charger(); });
		$racine.find(".ev-statut").on("change", function () { etat.statut = $(this).val(); charger(); });
		$racine.find(".ev-periode").on("change", function () { etat.periode = $(this).val(); charger(); });
		$racine.find(".ev-nouveau").on("click", () => frappe.set_route("Form", "Evenement", "new"));

		const $liste = $racine.find(".ev-liste");
		if (!etat.evenements.length) {
			$liste.html(`<div class="ev-vide">${__("Aucun événement pour ces filtres.")}</div>`);
			return;
		}
		etat.evenements.forEach((ev) => {
			const couleur = COULEURS[ev.type_evenement] || "gray";
			const stats = [
				ev.inscription_requise ? `${__("{0} inscrit(s)", [ev.inscrits])}${ev.capacite ? " / " + ev.capacite : ""}` : "",
				occupation(ev),
			].filter(Boolean).join(" · ");
			const $carte = $(`<div class="ev-carte${ev.statut === "Annulé" ? " ev-annule" : ""}">
				<div class="ev-entete">
					<div>
						<div><span class="indicator-pill ${couleur}">${esc(__(ev.type_evenement))}</span>
							<span class="ev-titre">${esc(ev.titre)}</span></div>
						<div class="ev-quand">${esc(resume(ev))}</div>
						${intervenants(ev)}
					</div>
					<div class="ev-stats">${esc(stats)}${ev.statut === "Annulé" ? " · " + __("Annulé") : ""}</div>
				</div></div>`).appendTo($liste);
			$carte.on("click", () => ouvrir(ev.name));
		});
	}

	// « 14/12/2026 → 15/12/2026 · 08:00 – 10:00 · Génie logiciel Licence 1 · Salle A1 »
	function resume(ev) {
		const dates = [ev.date_debut, ev.date_fin && ev.date_fin !== ev.date_debut ? ev.date_fin : ""].filter(Boolean)
			.map((d) => frappe.datetime.str_to_user(d)).join(" → ");
		return [dates, ev.horaire, ev.public, ev.lieu_complet].filter(Boolean).join(" · ");
	}

	function intervenants(ev) {
		const noms = ev.noms_intervenants || [];
		return noms.length ? `<div class="small">${esc(__(ev.titre_intervenants))} : ${esc(noms.join(", "))}</div>` : "";
	}

	function occupation(ev) {
		if (ev.statut === "Annulé") return "";
		return ev.bloque ? __("Bloque le planning") : ((ev.salles || []).length ? __("Réserve des salles") : __("Cours maintenus"));
	}

	function ouvrir(nom) {
		appeler("detail", { evenement: nom }).then((d) => {
			etat.presences = d.participants.map((p) => ({ student: p.student, statut: p.statut }));
			afficher(d);
		});
	}

	function afficher(d) {
		const ev = d.evenement;
		page.set_title(ev.titre);
		page.clear_primary_action();
		const couleur = COULEURS[ev.type_evenement] || "gray";
		const gerer = d.peut_gerer;
		const boutons = [
			`<button class="btn btn-default btn-sm ev-retour">${__("← Liste")}</button>`,
			`<button class="btn btn-default btn-sm ev-fiche">${__("Ouvrir la fiche")}</button>`,
		];
		if (d.participants.length) boutons.push(`<button class="btn btn-default btn-sm ev-export">${__("Exporter (CSV)")}</button>`);
		if (gerer && ev.inscription_requise && ev.statut === "Planifié")
			boutons.push(`<button class="btn btn-default btn-sm ev-inscrire">${__("Inscrire une classe")}</button>`);
		if (gerer) boutons.push(`<button class="btn btn-default btn-sm ev-annuler">${ev.statut === "Annulé" ? __("Réactiver") : __("Annuler l'événement")}</button>`);

		const statut_cellule = (p, i) => gerer
			? `<select class="form-control input-xs ev-statut-ligne" data-i="${i}">${STATUTS.map((s) =>
				`<option value="${esc(s)}"${p.statut === s ? " selected" : ""}>${esc(__(s))}</option>`).join("")}</select>`
			: `<span class="indicator-pill ${p.statut === "Présent" ? "green" : p.statut === "Absent" ? "red" : "gray"}">${esc(__(p.statut))}</span>`;
		const lignes = d.participants.map((p, i) => `<tr data-i="${i}">
			<td>${esc(p.matricule)}</td><td>${esc(p.nom_complet)}</td>
			<td>${statut_cellule(p, i)}</td>
			<td class="text-muted">${p.date_inscription ? esc(frappe.datetime.str_to_user(p.date_inscription)) : ""}</td>
		</tr>`).join("");
		const outils_presence = gerer
			? `<div class="ev-outils">
					<button class="btn btn-default btn-xs ev-tous">${__("Tous présents")}</button>
					<button class="btn btn-primary btn-xs ev-enregistrer">${__("Enregistrer les présences")}</button>
				</div>` : "";

		$racine.html(`<div class="ev-entete">
				<div>
					<div><span class="indicator-pill ${couleur}">${esc(__(ev.type_evenement))}</span>
						<span class="ev-titre">${esc(ev.titre)}</span></div>
					<div class="text-muted">${esc(resume(ev))}</div>
					${intervenants(ev)}
					${ev.description ? `<div class="text-muted" style="margin-top:6px">${esc(ev.description)}</div>` : ""}
				</div>
				<div class="ev-stats">
					${ev.inscription_requise
						? `<div>${__("{0} inscrit(s)", [ev.inscrits])}${ev.capacite ? " / " + ev.capacite : ""}</div>
						   <div>${__("{0} présent(s)", [ev.presents])} · ${__("{0} absent(s)", [ev.absents])}</div>`
						: ""}
					${occupation(ev) ? `<div>${esc(occupation(ev))}</div>` : ""}
					${ev.statut === "Annulé" ? `<div class="indicator-pill red">${__("Annulé")}</div>` : ""}
				</div>
			</div>
			<div class="ev-actions">${boutons.join("")}</div>
			${ev.inscription_requise
				? `${outils_presence}<table class="ev-table"><thead><tr><th>${__("Matricule")}</th><th>${__("Étudiant")}</th>
						<th>${__("Statut")}</th><th>${__("Inscrit le")}</th></tr></thead><tbody>${lignes}</tbody></table>`
				: `<div class="text-muted">${__("Cet événement ne prend pas d'inscription.")}</div>`}
			${!d.participants.length && ev.inscription_requise
				? `<div class="ev-vide" style="margin-top:12px">${__("Aucun participant pour le moment.")}</div>` : ""}`);

		$racine.find(".ev-retour").on("click", charger);
		$racine.find(".ev-fiche").on("click", () => frappe.set_route("Form", "Evenement", ev.name));
		$racine.find(".ev-export").on("click", () =>
			window.open(`/api/method/udshed.api.evenements_gestion.exporter?evenement=${encodeURIComponent(ev.name)}`, "_blank"));
		$racine.find(".ev-inscrire").on("click", () => inscrire_classe(ev));
		$racine.find(".ev-annuler").on("click", () => annuler(ev));
		$racine.find(".ev-tous").on("click", () => {
			$racine.find(".ev-statut-ligne").each(function () {
				const i = $(this).data("i");
				if (etat.presences[i].statut !== "Désisté") {
					etat.presences[i].statut = "Présent";
					$(this).val("Présent");
				}
			});
		});
		$racine.find(".ev-statut-ligne").on("change", function () {
			etat.presences[$(this).data("i")].statut = $(this).val();
		});
		$racine.find(".ev-enregistrer").on("click", () => enregistrer(ev));
	}

	function inscrire_classe(ev) {
		// Événement réservé à certaines filières ou classes : proposer celles-là.
		const publics = (ev.portee === "Classes choisies" && ev.publics) || [];
		const filieres = publics.every((p) => p.filiere) ? [...new Set(publics.map((p) => p.filiere))] : [];
		const seul = publics.length === 1 ? publics[0] : {};
		frappe.prompt([
			{ fieldname: "filiere", fieldtype: "Link", options: "Field of study", label: __("Filière"), reqd: 1,
			  default: seul.filiere || "", get_query: () => (filieres.length ? { filters: { name: ["in", filieres] } } : {}) },
			{ fieldname: "niveau", fieldtype: "Link", options: "Field of study Level", label: __("Niveau"), reqd: 1,
			  default: seul.niveau || "",
			  get_query: () => ({ filters: { parent: cur_dialog.get_value("filiere") } }) },
		], (v) => {
			appeler("inscrire_classe", { evenement: ev.name, filiere: v.filiere, niveau: v.niveau }, "POST").then((r) => {
				frappe.show_alert({ message: __("{0} étudiant(s) inscrit(s).", [r.inscrits]), indicator: "green" });
				ouvrir(ev.name);
			});
		}, __("Inscrire une classe"), __("Inscrire"));
	}

	function annuler(ev) {
		const basculer = (noms) => appeler("basculer_annulation",
			{ evenement: ev.name, seances_confirmees: JSON.stringify(noms || []) }, "POST").then((r) => {
			frappe.show_alert({ message: __("Statut : {0}", [__(r.statut)]), indicator: "green" });
			ouvrir(ev.name);
		});
		if (ev.statut !== "Annulé") {
			frappe.confirm(__("Annuler cet événement ? Les inscriptions en cours et l'espace occupé seront libérés."), () => basculer());
			return;
		}
		// Réactivation : des cours ont pu être programmés entre-temps sur cette plage.
		frappe.confirm(__("Réactiver cet événement ?"), () =>
			Udshed.Evenements.confirmer({ ...ev, doctype: "Evenement", statut: "Planifié" }).then((noms) => {
				if (noms !== null) basculer(noms);
			}));
	}

	function enregistrer(ev) {
		appeler("marquer_presences", { evenement: ev.name, statuts: JSON.stringify(etat.presences) }, "POST").then(() => {
			frappe.show_alert({ message: __("Présences enregistrées."), indicator: "green" });
			ouvrir(ev.name);
		});
	}

	// Arrivée depuis la fiche d'un événement : ses participants directement.
	frappe.pages["evenements"].on_page_show = () => {
		const cible = (frappe.route_options || {}).evenement;
		if (!cible) return;
		frappe.route_options = null;
		ouvrir(cible);
	};

	if (!(frappe.route_options || {}).evenement) charger();
};
