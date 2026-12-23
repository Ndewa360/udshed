// Dialogue « Changer de classe » (public/js/udshed/changer_classe.js, dans udshed.bundle.js) : chargé à la demande
// si le bundle du navigateur est antérieur (cache, bench build pas encore relancé).
// Scripts de formulaire exécutés dans la portée globale : définitions partagées via window (pas de const).
window.udshed_changer_classe = window.udshed_changer_classe || function (args) {
	const pret = window.Udshed && Udshed.changerClasse ? Promise.resolve()
		: frappe.require("/assets/udshed/js/udshed/changer_classe.js");
	return Promise.resolve(pret).then(() => Udshed.changerClasse(args));
};
window.UDSHED_ROLES_CLASSE = window.UDSHED_ROLES_CLASSE || ["System Manager", "Registration Manager", "Agent de scolarité"];

// Liste des inscriptions de l'année : tous les étudiants actifs avec l'état de leur inscription annuelle
// (nouvel inscrit, réinscrit, à compléter, non inscrit) et les nouvelles inscriptions en attente de matricule.
// L'étudiant est permanent ; il s'inscrit une fois par année académique (réinscription).
frappe.pages["liste-des-inscriptions"].on_page_load = function (wrapper) {
	let page = frappe.ui.make_app_page({
		parent: wrapper,
		title: "Liste des inscriptions",
		single_column: true,
	});

	const API = "udshed.api.inscription_import_export";
	const API_ANNUEL = "udshed.utils.inscriptions_annuelles";
	const ETAT = {
		NOUVEAU: "Inscrit (nouveau)", REINSCRIT: "Réinscrit", A_COMPLETER: "À compléter",
		ATTENTE: "En attente de matricule", NON_INSCRIT: "Non inscrit",
	};
	const COULEUR_ETAT = {
		[ETAT.NOUVEAU]: "green", [ETAT.REINSCRIT]: "blue", [ETAT.A_COMPLETER]: "orange",
		[ETAT.ATTENTE]: "yellow", [ETAT.NON_INSCRIT]: "gray",
	};
	let filters = { filiere: null, annee_academique: null, cycle: null, niveau: null, statut: null };
	const annee_session = window.Udshed && Udshed.Session && Udshed.Session.annee();
	// Niveaux par cycle (même référence que udshed/utils/niveaux.py)
	const NIVEAUX_PAR_CYCLE = {
		"Licence": ["Licence 1", "Licence 2", "Licence 3"],
		"BTS": ["BTS 1", "BTS 2"],
		"Master": ["Master 1", "Master 2"],
		"Doctorat": ["Doctorat 1", "Doctorat 2", "Doctorat 3", "Doctorat 4", "Doctorat 5", "Doctorat 6", "Doctorat 7"],
	};
	let current_query = "";
	let report_data = null;
	let actions_ready = false;
	let etudiant_demande = frappe.utils.get_url_arg ? frappe.utils.get_url_arg("student") : null;
	const coches = new Set(); // étudiants cochés (Student.name)
	const SEARCH_KEYS = [
		"matricule", "nom_complet", "email", "phone",
		"filiere_label", "niveau", "etat", "father_name", "mother_name", "sponsor_name"
	];

	function esc(s) {
		return s == null ? "" : String(s).replace(/[&<>"']/g, c => ({
			"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
		}[c]));
	}

	function annee() {
		return filters.annee_academique || (report_data && report_data.annee) || annee_session;
	}

	// Barre de filtres titrée (construite une fois) au-dessus du contenu redessiné à chaque chargement.
	const $filtres = $(`<section class="li-filtres" aria-label="${__("Filtres")}"></section>`).appendTo(page.main);
	const $contenu = $(`<div></div>`).appendTo(page.main);
	const champs = {};
	const TOUS_NIVEAUX = [].concat(...Object.values(NIVEAUX_PAR_CYCLE));

	function champ_filtre(df, apres_changement) {
		const $wrap = $(`<div class="li-filtre"></div>`).appendTo($filtres);
		const ctrl = frappe.ui.form.make_control({
			parent: $wrap,
			df: {
				...df,
				onchange() {
					const valeur = ctrl.get_value() || null;
					if (valeur === filters[df.fieldname]) return;
					filters[df.fieldname] = valeur;
					if (apres_changement) apres_changement(valeur);
					load_data();
				},
			},
			render_input: true,
		});
		ctrl.refresh();
		champs[df.fieldname] = ctrl;
		return ctrl;
	}

	function setup_filters() {
		champ_filtre({ fieldtype: "Link", fieldname: "annee_academique", label: __("Année académique"), options: "Academic Year" });
		// Année de la session : appliquée d'office et non modifiable (elle se change depuis le menu de l'avatar).
		if (annee_session) {
			filters.annee_academique = annee_session;
			champs.annee_academique.set_input(annee_session);
			if (champs.annee_academique.$input) champs.annee_academique.$input.prop("disabled", true);
		}
		champ_filtre({ fieldtype: "Link", fieldname: "filiere", label: __("Filière"), options: "Field of study" });
		champ_filtre(
			{ fieldtype: "Select", fieldname: "cycle", label: __("Cycle"), options: ["", ...Object.keys(NIVEAUX_PAR_CYCLE)] },
			(cycle) => {
				const niveaux = cycle ? NIVEAUX_PAR_CYCLE[cycle] : TOUS_NIVEAUX;
				champs.niveau.df.options = ["", ...niveaux];
				champs.niveau.refresh();
				if (filters.niveau && !niveaux.includes(filters.niveau)) {
					filters.niveau = null;
					champs.niveau.set_value("");
				}
			}
		);
		champ_filtre({ fieldtype: "Select", fieldname: "niveau", label: __("Niveau"), options: ["", ...TOUS_NIVEAUX] });
		champ_filtre({
			fieldtype: "Select", fieldname: "statut", label: __("État de l'inscription"),
			options: ["", ...Object.values(ETAT)],
		});
		$(`<button type="button" class="btn btn-link btn-sm li-reinit">${__("Réinitialiser")}</button>`)
			.appendTo($filtres)
			.on("click", reinitialiser_filtres);
	}

	function setup_actions() {
		if (actions_ready || !report_data) return;
		actions_ready = true;

		if (report_data.peut_exporter) {
			page.add_inner_button(__("Excel (.xlsx)"), () => export_list("xlsx"), __("Exporter"));
			page.add_inner_button(__("CSV (.csv)"), () => export_list("csv"), __("Exporter"));
		}
		if (report_data.peut_gerer) {
			page.add_inner_button(__("Importer la liste des inscrits"), open_import_dialog, __("Importer"));
			page.add_inner_button(__("Télécharger le modèle (.xlsx)"), () => download_template("xlsx"), __("Importer"));
			page.add_inner_button(__("Télécharger le modèle (.csv)"), () => download_template("csv"), __("Importer"));
			// Nouvel étudiant uniquement : un étudiant déjà connu se réinscrit depuis cette liste.
			page.set_primary_action(__("Nouvel étudiant"), () => {
				const valeurs = {};
				if (filters.annee_academique) valeurs.annee_academique = filters.annee_academique;
				if (filters.filiere) valeurs.filiere = filters.filiere;
				if (filters.niveau) valeurs.classe = filters.niveau;
				frappe.new_doc("Inscription Academique", valeurs);
			}, "add");
			// Grille saisie après les inscriptions : rattacher aux UE les étudiants qui n'en ont pas.
			page.add_inner_button(__("Inscrire aux UE les étudiants sans UE"), () => {
				frappe.confirm(__("Inscrire aux UE de leur classe les étudiants de {0} qui n'en ont pas encore ?", [annee()]), () =>
					frappe.call({ method: `${API}.inscrire_sans_ue`,
								  args: { annee_academique: annee() }, freeze: true }).then((r) => {
						const m = r.message || {};
						frappe.msgprint({
							title: __("Inscription aux UE"),
							indicator: "green",
							message: __("{0} étudiant(s) inscrit(s) aux UE.", [m.inscrits || 0])
								+ ((m.sans_grille || []).length ? "<br>" + __("Toujours sans grille : {0}", [frappe.utils.escape_html(m.sans_grille.join(", "))]) : ""),
						});
					}));
			}, __("Importer"));
		}
	}

	let reinitialisation = false;
	function reinitialiser_filtres() {
		reinitialisation = true;
		Promise.all(Object.keys(filters).map(cle => {
			if (cle === "annee_academique" && annee_session) return null;  // l'année de la session reste
			filters[cle] = null;
			return champs[cle] ? champs[cle].set_value("") : null;
		})).then(() => {
			champs.niveau.df.options = ["", ...TOUS_NIVEAUX];
			champs.niveau.refresh();
			reinitialisation = false;
			current_query = "";
			load_data();
		});
	}

	function load_data() {
		if (reinitialisation) return; // un seul rechargement après remise à zéro
		Udshed.Loading.call({
			method: "udshed.api.inscription.get_liste_inscriptions",
			loading_message: __("Chargement des inscriptions..."),
			args: filters,
			callback(r) {
				if (!r.message) return;
				report_data = r.message;
				const presents = new Set((report_data.rows || []).map(x => x.student).filter(Boolean));
				[...coches].forEach(s => { if (!presents.has(s)) coches.delete(s); });
				setup_actions();
				render();
				ouvrir_etudiant_demande();
			}
		});
	}

	// Lien « le réinscrire » (refus d'une inscription pour un étudiant déjà connu) : ?student=…
	function ouvrir_etudiant_demande() {
		if (!etudiant_demande) return;
		const r = (report_data.rows || []).find(x => x.student === etudiant_demande);
		etudiant_demande = null;
		if (!r) return;
		selection = r.name;
		rafraichir();
		if (report_data.peut_gerer && r.etat === ETAT.NON_INSCRIT) dialogue_reinscrire(r);
	}

	// ------------------------------------------------------------------ //
	//  Affichage : indicateurs, tableau paginé et panneau de détail
	// ------------------------------------------------------------------ //
	const PAR_PAGE = 20;
	const COLONNES = [
		{ cle: "matricule", label: "Matricule" },
		{ cle: "nom_complet", label: "Étudiant" },
		{ cle: "filiere_label", label: "Filière" },
		{ cle: "niveau", label: "Niveau" },
		{ cle: "etat", label: "État" },
	];
	let page_courante = 1;
	let tri = { cle: "nom_complet", sens: 1 };
	let selection = null; // row.name de la ligne affichée dans le panneau
	let $vue = null;

	// Utilisé par le bilan d'importation
	function stat_card(label, value, icon) {
		return `<div class="bureau-stat-card">
			<div class="bureau-stat-icon">${frappe.utils.icon(icon || "list", "md")}</div>
			<div>
				<div class="bureau-stat-value">${value || 0}</div>
				<div class="bureau-stat-label">${esc(label)}</div>
			</div>
		</div>`;
	}

	function matches_search(row, q) {
		if (!q) return true;
		q = q.toLowerCase();
		return SEARCH_KEYS.some(k => String(row[k] || "").toLowerCase().includes(q));
	}

	function lignes_visibles() {
		let rows = (report_data.rows || []).filter(r => matches_search(r, current_query));
		return rows.sort((a, b) => tri.sens * String(a[tri.cle] || "").localeCompare(
			String(b[tri.cle] || ""), "fr", { numeric: true, sensitivity: "base" }
		));
	}

	function initiales(nom) {
		return (nom || "?").trim().split(/\s+/).slice(0, 2).map(x => x[0]).join("").toUpperCase();
	}

	function pill_etat(etat) {
		return `<span class="indicator-pill ${COULEUR_ETAT[etat] || "gray"}">${esc(etat)}</span>`;
	}

	function pct(a, b) {
		return b ? Math.round((a / b) * 1000) / 10 : 0;
	}

	function render() {
		$contenu.empty();
		if (!report_data) return;
		$vue = $(`<div class="li-vue">
			<div class="li-sous-titre"></div>
			<div class="li-kpis"></div>
			<div class="li-filieres"></div>
			<div class="li-main">
				<section class="li-card">
					<div class="li-toolbar">
						<div class="li-search">
							<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
							<input type="search" class="li-search-input" placeholder="${__("Rechercher : matricule, nom, email, téléphone, parent…")}" aria-label="${__("Rechercher un étudiant")}">
						</div>
						<span class="li-count"></span>
					</div>
					<div class="li-selection"></div>
					<div class="li-table-wrap"><table class="li-table"><thead></thead><tbody></tbody></table></div>
					<div class="li-foot"><span class="li-pager-info"></span><span class="li-pager"></span></div>
				</section>
				<aside class="li-card li-detail" aria-live="polite"></aside>
			</div>
		</div>`).appendTo($contenu);

		$vue.find(".li-search-input").val(current_query).on("input", function () {
			current_query = this.value;
			page_courante = 1;
			rafraichir();
		});
		render_kpis();
		render_filieres();
		rafraichir();
	}

	function rafraichir() {
		const rows = lignes_visibles();
		const pages = Math.max(1, Math.ceil(rows.length / PAR_PAGE));
		page_courante = Math.min(page_courante, pages);
		if (!rows.some(r => r.name === selection)) selection = rows.length ? rows[0].name : null;

		$vue.find(".li-sous-titre").text(
			__("Année académique {0}", [annee()]) + " · "
			+ __("chaque étudiant s'inscrit une fois par année : nouvelle inscription ou réinscription")
		);
		render_tableau(rows, pages);
		render_selection();
		render_detail(rows.find(r => r.name === selection));
	}

	// Carte principale « Inscrits a / b » (b = étudiants actifs dans les filtres de classe) et répartition par état.
	function render_kpis() {
		const d = report_data, s = d.par_statut || {};
		const a = d.inscrits || 0, b = d.etudiants || 0, p = pct(a, b);
		const carte = (etat, label) => `
			<button type="button" class="li-kpi li-kpi-etat ${filters.statut === etat ? "li-kpi-actif" : ""} ${etat === ETAT.A_COMPLETER && s[etat] ? "li-kpi-alerte" : ""}" data-etat="${esc(etat)}">
				<span class="li-kpi-v">${s[etat] || 0}</span><span class="li-kpi-l">${esc(label)}</span>
			</button>`;
		$vue.find(".li-kpis").html(`
			<div class="li-kpi li-kpi-principal">
				<span class="li-kpi-l">${__("Inscrits en {0}", [esc(annee())])}</span>
				<span class="li-kpi-v">${a} <small>/ ${b}</small></span>
				<div class="li-bar" role="progressbar" aria-valuenow="${p}" aria-valuemin="0" aria-valuemax="100"
					title="${__("{0} inscrit(s) sur {1} étudiant(s)", [a, b])}">
					<span class="li-bar-debut" style="width:${p}%"></span>
				</div>
				<span class="li-kpi-l">${__("{0} % des étudiants", [p])}</span>
			</div>
			${carte(ETAT.NOUVEAU, __("Nouveaux inscrits"))}
			${carte(ETAT.REINSCRIT, __("Réinscrits"))}
			${carte(ETAT.A_COMPLETER, __("Inscrits à compléter"))}
			${carte(ETAT.ATTENTE, __("En attente de matricule"))}
			${carte(ETAT.NON_INSCRIT, __("Non encore inscrits"))}`);
		// Un clic sur une carte filtre la liste sur cet état (re-clic : tous).
		$vue.find(".li-kpi-etat").on("click", function () {
			const etat = $(this).attr("data-etat");
			champs.statut.set_value(filters.statut === etat ? "" : etat);
		});
	}

	function render_filieres() {
		const par = report_data.par_filiere || {};
		const noms = Object.keys(par).sort((x, y) => x.localeCompare(y, "fr"));
		if (noms.length < 2) {
			$vue.find(".li-filieres").empty();
			return;
		}
		$vue.find(".li-filieres").html(noms.map(n => {
			const v = par[n], p = pct(v.inscrits, v.total);
			return `<div class="li-filiere" title="${esc(n)}">
				<span class="li-filiere-nom">${esc(n)}</span>
				<span class="li-filiere-v">${v.inscrits} / ${v.total}</span>
				<div class="li-bar"><span class="li-bar-debut" style="width:${p}%"></span></div>
			</div>`;
		}).join(""));
	}

	function cochable(r) {
		return report_data.peut_gerer && r.student && r.etat === ETAT.NON_INSCRIT;
	}

	function render_tableau(rows, pages) {
		const debut = (page_courante - 1) * PAR_PAGE;
		const visibles = rows.slice(debut, debut + PAR_PAGE);
		const avec_cases = report_data.peut_gerer;
		const cochables = visibles.filter(cochable);
		const toutes = cochables.length && cochables.every(r => coches.has(r.student));

		$vue.find(".li-count").text(__("{0} étudiant(s)", [rows.length]));
		$vue.find(".li-table thead").html(`<tr>
			${avec_cases ? `<th class="li-case"><input type="checkbox" class="li-tout" ${toutes ? "checked" : ""} ${cochables.length ? "" : "disabled"}
				title="${__("Cocher les non-inscrits de la page")}" aria-label="${__("Cocher les non-inscrits de la page")}"></th>` : ""}
			${COLONNES.map(c => `
			<th data-cle="${c.cle}" class="${tri.cle === c.cle ? "li-trie" : ""}" tabindex="0">
				${esc(c.label)} <span class="li-tri">${tri.cle === c.cle ? (tri.sens > 0 ? "▲" : "▼") : "↕"}</span>
			</th>`).join("")}</tr>`);

		$vue.find(".li-table tbody").html(visibles.length ? visibles.map(r => `
			<tr data-name="${esc(r.name)}" tabindex="0" class="${r.name === selection ? "li-sel" : ""}">
				${avec_cases ? `<td class="li-case">${cochable(r) ? `<input type="checkbox" class="li-coche" data-student="${esc(r.student)}" ${coches.has(r.student) ? "checked" : ""} aria-label="${__("Sélectionner")}">` : ""}</td>` : ""}
				<td>${r.matricule ? `<span class="li-mat">${esc(r.matricule)}</span>` : `<span class="li-mat li-mat-vide">${__("à générer")}</span>`}</td>
				<td><div class="li-qui"><span class="li-av">${esc(initiales(r.nom_complet))}</span>
					<span>${esc(r.nom_complet)}<small>${esc(r.email)}</small></span></div></td>
				<td>${esc(r.filiere_label)}</td>
				<td>${esc(r.niveau)}</td>
				<td>${pill_etat(r.etat)}</td>
			</tr>`).join("")
			: `<tr><td colspan="${COLONNES.length + (avec_cases ? 1 : 0)}" class="li-vide">${__("Aucun étudiant ne correspond à ces filtres.")}</td></tr>`);

		$vue.find(".li-pager-info").text(rows.length
			? __("{0}–{1} sur {2}", [debut + 1, debut + visibles.length, rows.length]) : "");
		$vue.find(".li-pager").html(pages > 1 ? `
			<button class="btn btn-xs btn-default li-prec" ${page_courante === 1 ? "disabled" : ""}>‹</button>
			<span>${page_courante} / ${pages}</span>
			<button class="btn btn-xs btn-default li-suiv" ${page_courante === pages ? "disabled" : ""}>›</button>` : "");

		$vue.find(".li-table th[data-cle]").on("click keydown", function (e) {
			if (e.type === "keydown" && e.key !== "Enter") return;
			const cle = $(this).attr("data-cle");
			tri = { cle, sens: tri.cle === cle ? -tri.sens : 1 };
			rafraichir();
		});
		$vue.find(".li-table tbody tr[data-name]").on("click keydown", function (e) {
			if ($(e.target).is("input")) return;
			if (e.type === "keydown" && e.key !== "Enter") return;
			selection = $(this).attr("data-name");
			rafraichir();
		});
		$vue.find(".li-coche").on("change", function () {
			const s = $(this).attr("data-student");
			this.checked ? coches.add(s) : coches.delete(s);
			rafraichir();
		});
		$vue.find(".li-tout").on("change", function () {
			cochables.forEach(r => this.checked ? coches.add(r.student) : coches.delete(r.student));
			rafraichir();
		});
		$vue.find(".li-prec").on("click", () => { page_courante -= 1; rafraichir(); });
		$vue.find(".li-suiv").on("click", () => { page_courante += 1; rafraichir(); });
	}

	// Barre d'action de la sélection : réinscription en masse dans la classe proposée par les résultats.
	function render_selection() {
		const $s = $vue.find(".li-selection");
		if (!report_data.peut_gerer) return $s.empty();
		const non_inscrits = (report_data.rows || []).filter(cochable);
		$s.html(`
			<span>${coches.size ? __("{0} étudiant(s) sélectionné(s)", [coches.size]) : __("Cochez les étudiants non encore inscrits pour les réinscrire.")}</span>
			<span class="li-selection-actions">
				${non_inscrits.length && coches.size < non_inscrits.length ? `<button class="btn btn-xs btn-default li-tous-non-inscrits">${__("Sélectionner les {0} non inscrits", [non_inscrits.length])}</button>` : ""}
				${coches.size ? `<button class="btn btn-xs btn-default li-vider">${__("Vider")}</button>
				<button class="btn btn-xs btn-primary li-reinscrire-sel">${__("Réinscrire la sélection")}</button>` : ""}
			</span>`);
		$s.find(".li-tous-non-inscrits").on("click", () => { non_inscrits.forEach(r => coches.add(r.student)); rafraichir(); });
		$s.find(".li-vider").on("click", () => { coches.clear(); rafraichir(); });
		$s.find(".li-reinscrire-sel").on("click", reinscrire_selection);
	}

	function reinscrire_selection() {
		const students = [...coches];
		frappe.confirm(
			__("Réinscrire {0} étudiant(s) pour {1} ?", [students.length, annee()]) + "<br><small class='text-muted'>"
			+ __("Chacun est placé dans la classe proposée par ses résultats de l'année précédente (passage, redoublement). Sans résultats, il reste dans sa dernière classe et l'inscription est marquée « À compléter ».")
			+ "</small>",
			() => frappe.call({
				method: `${API_ANNUEL}.reinscrire_selection`,
				args: { students, academic_year: annee() },
				freeze: true,
				freeze_message: __("Réinscription en cours…"),
			}).then((r) => {
				const m = r.message || {};
				coches.clear();
				frappe.msgprint({
					title: __("Réinscription"),
					indicator: (m.erreurs || []).length ? "orange" : "green",
					message: __("{0} réinscrit(s), dont {1} à compléter.", [m.reinscrits || 0, m.a_completer || 0])
						+ (m.inchanges ? "<br>" + __("{0} déjà inscrit(s) dans cette classe.", [m.inchanges]) : "")
						+ ((m.erreurs || []).length ? "<br><br><b>" + __("Erreurs") + "</b><br>" + m.erreurs.map(esc).join("<br>") : ""),
				});
				load_data();
			})
		);
	}

	function dialogue_reinscrire(r) {
		frappe.call({
			method: `${API_ANNUEL}.proposition_reinscription`,
			args: { student: r.student, academic_year: annee() },
		}).then((res) => {
			const p = res.message || {};
			const SOURCES = {
				progression: __("Classe proposée d'après ses résultats ({0}).", [p.motif || ""]),
				annee_precedente: __("Pas de résultats : classe de sa dernière inscription. L'inscription sera « À compléter » tant que les résultats manquent."),
				fiche: __("Aucune inscription précédente : classe de la fiche étudiant, à vérifier."),
			};
			const d = new frappe.ui.Dialog({
				title: __("Réinscrire {0} pour {1}", [r.nom_complet, annee()]),
				fields: [
					{ fieldtype: "HTML", fieldname: "info", options: `<p class="text-muted">${esc(SOURCES[p.source] || "")}</p>` },
					{
						fieldtype: "Link", fieldname: "filiere", label: __("Filière"), options: "Field of study",
						reqd: 1, default: p.filiere,
						onchange() {
							const f = d.get_value("filiere");
							if (!f) return;
							frappe.call({ method: `${API_ANNUEL}.niveaux_filiere`, args: { filiere: f } }).then((n) => {
								const niveaux = n.message || [];
								d.fields_dict.niveau.df.options = niveaux;
								d.fields_dict.niveau.refresh();
								if (!niveaux.includes(d.get_value("niveau"))) d.set_value("niveau", niveaux[0] || "");
							});
						},
					},
					{ fieldtype: "Select", fieldname: "niveau", label: __("Niveau"), reqd: 1, options: p.niveaux || [], default: p.niveau },
					{ fieldtype: "HTML", fieldname: "note", options: `<p class="small text-muted">${__("Une classe différente de la proposition est acceptée mais l'inscription est marquée « À compléter » (à confirmer ensuite).")}</p>` },
				],
				primary_action_label: __("Réinscrire"),
				primary_action(v) {
					frappe.call({
						method: `${API_ANNUEL}.reinscrire`,
						args: { student: r.student, academic_year: annee(), filiere: v.filiere, niveau: v.niveau },
						freeze: true,
					}).then((x) => {
						const m = x.message || {};
						d.hide();
						frappe.show_alert({
							message: (m.a_completer || []).length
								? __("Réinscrit — à compléter : {0}", [m.a_completer.join(" ; ")])
								: __("Réinscrit en {0} {1}", [v.niveau, v.filiere]),
							indicator: (m.a_completer || []).length ? "orange" : "green",
						}, 8);
						load_data();
					});
				},
			});
			d.show();
		});
	}

	function ligne_dl(label, value) {
		return value ? `<dt>${esc(label)}</dt><dd>${esc(value)}</dd>` : "";
	}

	function render_detail(r) {
		const $d = $vue.find(".li-detail");
		if (!r) {
			$d.html(`<p class="li-vide">${__("Sélectionnez un étudiant pour voir sa fiche.")}</p>`);
			return;
		}
		const parents = [
			["Père", r.father_name, r.father_phone, r.father_profession],
			["Mère", r.mother_name, r.mother_phone, r.mother_profession],
			["Sponsor", r.sponsor_name, r.sponsor_phone, r.sponsor_profession],
		].filter(p => p[1]).map(p => ligne_dl(p[0], [p[1], p[2], p[3]].filter(Boolean).join(" · "))).join("");
		const gerer = report_data.peut_gerer;
		const manques = (r.elements_a_completer || "").split("\n").filter(Boolean);

		const actions = [];
		if (gerer && r.etat === ETAT.NON_INSCRIT && r.student)
			actions.push(`<button class="btn btn-primary btn-sm li-reinscrire">${__("Réinscrire pour {0}", [esc(annee())])}</button>`);
		if (gerer && r.etat === ETAT.A_COMPLETER) {
			actions.push(`<button class="btn btn-default btn-sm li-reverifier">${__("Revérifier les informations")}</button>`);
			actions.push(`<button class="btn btn-default btn-sm li-complete">${__("Confirmer l'inscription (marquer complète)")}</button>`);
		}
		if (gerer && r.reinscription)
			actions.push(`<button class="btn btn-default btn-sm li-changer">${__("Changer de classe")}</button>`);
		if (r.reinscription)
			actions.push(`<button class="btn btn-default btn-sm li-ouvrir-reinscription">${__("Ouvrir l'inscription de l'année")}</button>`);
		if (r.inscription) {
			if (r.matricule && r.student) {
				actions.push(`<button class="btn btn-default btn-sm li-fiche">${__("Télécharger la fiche d'inscription")}</button>`);
			} else if (!r.matricule && !r.dossier_origine && gerer) {
				actions.push(`<button class="btn btn-primary btn-sm li-generer">${__("Générer le matricule et la fiche")}</button>`);
			}
			actions.push(`<button class="btn btn-default btn-sm li-inscription">${__("Ouvrir le dossier d'entrée")}</button>`);
		}
		if (r.student) actions.push(`<button class="btn btn-default btn-sm li-etudiant">${__("Ouvrir la fiche étudiant")}</button>`);
		if (r.dossier_origine && frappe.model.can_read("Session Inscription Candidate"))
			actions.push(`<button class="btn btn-default btn-sm li-dossier">${__("Ouvrir le dossier candidat")}</button>`);

		$d.html(`
			<div class="li-qui li-detail-tete">
				<span class="li-av li-av-grand">${esc(initiales(r.nom_complet))}</span>
				<div><h4>${esc(r.nom_complet)}</h4>
					<div class="li-meta">${r.matricule ? esc(r.matricule) : __("Matricule à générer")} · ${pill_etat(r.etat)}</div></div>
			</div>
			<h6>${r.etat === ETAT.NON_INSCRIT ? __("Dernière classe connue") : __("Inscription {0}", [esc(annee())])}</h6>
			<dl class="li-dl">
				${ligne_dl(__("Filière"), r.filiere_label)}
				${ligne_dl(__("Niveau"), r.niveau)}
				${ligne_dl(__("Origine"), r.origine)}
				${ligne_dl(__("N° dossier"), r.dossier_origine)}
			</dl>
			${manques.length ? `<div class="li-manques"><b>${__("À compléter")}</b><ul>${manques.map(m => `<li>${esc(m)}</li>`).join("")}</ul></div>` : ""}
			<h6>${__("Contact")}</h6>
			<dl class="li-dl">
				${ligne_dl(__("Email"), r.email)}
				${ligne_dl(__("Téléphone"), r.phone)}
				${ligne_dl(__("Sexe"), r.sexe)}
				${ligne_dl(__("Naissance"), [r.date_naissance, r.lieu_naissance].filter(Boolean).join(" · "))}
			</dl>
			${parents ? `<h6>${__("Parents / tuteur")}</h6><dl class="li-dl">${parents}</dl>` : ""}
			<div class="li-actions">${actions.join("")}</div>`);

		$d.find(".li-reinscrire").on("click", () => dialogue_reinscrire(r));
		$d.find(".li-changer").on("click", () => window.udshed_changer_classe({ reinscription: r.reinscription, onDone: () => load_data() }));
		$d.find(".li-reverifier").on("click", () => frappe.call({
			method: `${API_ANNUEL}.reverifier`, args: { reinscription: r.reinscription }, freeze: true,
		}).then((x) => {
			const reste = x.message || [];
			frappe.show_alert({
				message: reste.length ? __("Toujours à compléter : {0}", [reste.join(" ; ")]) : __("Inscription complète."),
				indicator: reste.length ? "orange" : "green",
			}, 8);
			load_data();
		}));
		$d.find(".li-complete").on("click", () => frappe.confirm(
			__("Confirmer l'inscription de {0} malgré les informations manquantes ? La décision est tracée.", [esc(r.nom_complet)]),
			() => frappe.call({
				method: `${API_ANNUEL}.marquer_complete`, args: { reinscription: r.reinscription }, freeze: true,
			}).then(() => load_data())
		));
		$d.find(".li-ouvrir-reinscription").on("click", () => frappe.set_route("Form", "Academic Reregistration", r.reinscription));
		$d.find(".li-etudiant").on("click", () => frappe.set_route("Form", "Student", r.student));
		$d.find(".li-dossier").on("click", () => frappe.set_route("Form", "Session Inscription Candidate", r.dossier_origine));
		$d.find(".li-inscription").on("click", () => frappe.set_route("Form", "Inscription Academique", r.inscription));
		$d.find(".li-fiche").on("click", () => window.open(fiche_url(r.inscription), "_blank"));
		$d.find(".li-generer").on("click", () => {
			frappe.call({
				method: `${API}.generer_matricule_et_fiche`,
				args: { inscription: r.inscription },
				freeze: true,
				freeze_message: __("Génération du matricule…"),
				callback(res) {
					if (!res.message) return;
					frappe.show_alert({
						message: __("Matricule attribué : {0}", [res.message.matricule]),
						indicator: "green",
					});
					window.open(res.message.pdf_url, "_blank");
					load_data();
				},
			});
		});
	}

	function fiche_url(inscription) {
		return "/api/method/udshed.api.inscription.telecharger_fiche_inscription?nom="
			+ encodeURIComponent(inscription);
	}

	// ------------------------------------------------------------------ //
	//  Export / modèle / import
	// ------------------------------------------------------------------ //
	function download(method, args) {
		let params = Object.entries(args)
			.filter(([, v]) => v != null && v !== "")
			.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`)
			.join("&");
		window.open(`/api/method/${API}.${method}?${params}`, "_blank");
	}

	function export_list(format) {
		download("exporter_inscriptions", { format, ...filters, annee_academique: annee(), recherche: current_query });
	}

	function download_template(format) {
		download("telecharger_modele_import", { format });
	}

	const STATUT_INDICATOR = {
		"Importée": "green",
		"À importer": "blue",
		"Réinscrite": "green",
		"À réinscrire": "blue",
		"Déplacée": "green",
		"À déplacer": "purple",
		"Ignorée": "orange",
		"Rejetée": "red",
	};

	function render_bilan(bilan) {
		let titre = bilan.valide ? __("Bilan de l'importation") : __("Vérification du fichier (rien n'a encore été enregistré)");
		let ignorees = (bilan.colonnes_ignorees || []).length
			? `<p class="text-muted small">${__("Colonnes non reconnues (ignorées)")} : ${esc(bilan.colonnes_ignorees.join(", "))}</p>`
			: "";
		let lignes = (bilan.lignes || []).map(l => `
			<tr>
				<td>${l.ligne}</td>
				<td><span class="indicator-pill ${STATUT_INDICATOR[l.statut] || "gray"}">${esc(l.statut)}</span>
					${l.a_completer ? `<span class="indicator-pill orange">${__("À compléter")}</span>` : ""}</td>
				<td>${esc(l.matricule)}</td>
				<td>${esc(l.nom)}</td>
				<td>${esc(l.motif)}</td>
			</tr>`).join("");
		const v = bilan.valide;
		return `
			<h6 class="mt-3">${esc(titre)}</h6>
			<div class="bureau-stats-row">
				${stat_card(v ? __("Nouveaux étudiants") : __("Nouveaux à créer"), bilan.nouveaux, "add")}
				${stat_card(v ? __("Réinscrits") : __("À réinscrire"), bilan.reinscrits, "refresh")}
				${stat_card(v ? __("Changés de classe") : __("À changer de classe"), bilan.deplaces, "change")}
				${stat_card(__("Dont à compléter"), bilan.a_completer, "edit")}
				${stat_card(__("Ignorées"), bilan.ignorees, "skip")}
				${stat_card(__("Rejetées"), bilan.rejetees, "close")}
			</div>
			${ignorees}
			<div style="max-height: 360px; overflow: auto;">
				<table class="table table-bordered table-sm">
					<thead><tr>
						<th>${__("Ligne")}</th><th>${__("Statut")}</th><th>${__("Matricule")}</th>
						<th>${__("Étudiant")}</th><th>${__("Motif")}</th>
					</tr></thead>
					<tbody>${lignes}</tbody>
				</table>
			</div>`;
	}

	function open_import_dialog() {
		let etape = "verifier";
		let bilan = null;

		// Déclaré avant construction : les onchange peuvent se déclencher pendant
		// l'initialisation des valeurs par défaut.
		let d = null;
		d = new frappe.ui.Dialog({
			title: __("Importer la liste des inscrits de l'année"),
			size: "extra-large",
			fields: [
				{
					fieldtype: "HTML",
					fieldname: "aide",
					options: `<div class="text-muted">
						<p>${__("Importez chaque année la liste de tous les inscrits (modèle d'importation, menu Importer). Le fichier est d'abord vérifié sans rien enregistrer ; vous confirmez ensuite.")}</p>
						<ul>
							<li>${__("Étudiant inconnu : il est créé (nouvelle inscription, matricule attribué).")}</li>
							<li>${__("Étudiant déjà connu (matricule, e-mail ou nom + date de naissance) : il est réinscrit dans la classe du fichier, sans nouveau matricule. S'il était déjà inscrit cette année dans une autre classe, il en est retiré et placé dans la nouvelle.")}</li>
							<li>${__("Si les résultats ou la classe de l'année précédente manquent, ou ne correspondent pas, l'inscription est marquée « À compléter ».")}</li>
						</ul></div>`,
				},
				{
					fieldtype: "Attach",
					fieldname: "fichier",
					label: __("Fichier Excel (.xlsx) ou CSV (.csv)"),
					reqd: 1,
					onchange() { reset(); },
				},
				{
					fieldtype: "Link",
					fieldname: "annee_academique",
					label: __("Année académique (si absente du fichier)"),
					options: "Academic Year",
					default: annee() || report_data.annee_courante,
					onchange() { reset(); },
				},
				{
					fieldtype: "Check",
					fieldname: "envoyer_email",
					label: __("Envoyer l'e-mail du matricule aux nouveaux étudiants"),
					default: 1,
				},
				{ fieldtype: "HTML", fieldname: "bilan" },
			],
			primary_action_label: __("Vérifier le fichier"),
			primary_action: on_primary,
			secondary_action_label: __("Télécharger le bilan (CSV)"),
			secondary_action() {
				if (!bilan) {
					frappe.msgprint(__("Vérifiez d'abord le fichier."));
					return;
				}
				frappe.tools.downloadify(
					[[__("Ligne"), __("Statut"), __("À compléter"), __("Matricule"), __("Étudiant"), __("Motif")]].concat(
						bilan.lignes.map(l => [l.ligne, l.statut, l.a_completer ? __("Oui") : "", l.matricule, l.nom, l.motif])
					),
					null,
					"bilan_import_inscriptions"
				);
			},
		});

		function on_primary(values) {
			if (etape === "termine") {
				d.hide();
				return;
			}
			frappe.call({
				method: `${API}.importer_inscriptions`,
				args: {
					file_url: values.fichier,
					annee_academique: values.annee_academique,
					valider: etape === "valider" ? 1 : 0,
					envoyer_email: values.envoyer_email ? 1 : 0,
				},
				freeze: true,
				freeze_message: etape === "valider" ? __("Importation en cours…") : __("Vérification du fichier…"),
				callback(r) {
					if (!r.message) return;
					bilan = r.message;
					d.fields_dict.bilan.$wrapper.html(render_bilan(bilan));
					if (bilan.valide) {
						etape = "termine";
						d.set_primary_action(__("Fermer"), on_primary);
						load_data();
					} else if (bilan.importees) {
						etape = "valider";
						d.set_primary_action(
							__("Confirmer l'importation ({0} lignes)", [bilan.importees]),
							on_primary
						);
					}
				},
			});
		}

		function reset() {
			if (etape === "termine" || !d) return;
			etape = "verifier";
			bilan = null;
			d.fields_dict.bilan.$wrapper.empty();
			d.set_primary_action(__("Vérifier le fichier"), on_primary);
		}

		d.show();
	}

	// Retour sur la page (déjà chargée) par un lien ?student=… : on sélectionne cet étudiant.
	let dernier_lien = etudiant_demande;
	wrapper.demander_etudiant = (s) => {
		if (!s || s === dernier_lien) return;
		dernier_lien = etudiant_demande = s;
		if (report_data) load_data();
	};

	setup_filters();
	load_data();
};

frappe.pages["liste-des-inscriptions"].on_page_show = function (wrapper) {
	if (wrapper.demander_etudiant) wrapper.demander_etudiant(frappe.utils.get_url_arg("student"));
};
