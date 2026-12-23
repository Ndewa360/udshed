frappe.pages["note-udshed"].on_page_load = function (wrapper) {
	const API = "udshed.api.saisie_notes.";
	const API_ANON = "udshed.api.examen_anonymat.";
	const TYPE_EXAMEN = "Examen";
	const TYPE_RATTRAPAGE = "Rattrapage";
	const TYPE_CC_EVAL = "Contrôle continu (CC)";
	const TYPE_EXAMEN_EVAL = "Examen normal";
	const TYPE_RATTRAPAGE_EVAL = "Rattrapage";
	const TYPES_EVALUATION = [TYPE_CC_EVAL, TYPE_EXAMEN_EVAL, TYPE_RATTRAPAGE_EVAL];

	// Colonnes d'évaluations : fournies par le serveur d'après la formule de la matière
	// (data.colonnes.cc = CC1, CC2…, CCTP, TP ; data.colonnes.examen = EXAM, EXAMTP, Rapport…).
	function toutes_colonnes() {
		const c = (state.data && state.data.colonnes) || {};
		return (c.cc || []).concat(c.examen || []);
	}

	const COMPOSANTE_COURT = {
		"Controle Continu(CC)": "CC",
		"Controle Continu Travaux Pratiques(CCTP)": "CCTP",
		"Examen": "EXAM",
		"Examen Travaux Pratiques(EXAMTP)": "EXAMTP",
		"Travaux Pratique (TP)": "TP",
		"Rapport": "Rapport",
		"Competence": "Compétence",
	};

	const state = {
		filters: {
			academic_year: null,
			faculty: null,
			filiere: null,
			niveau: null,
			semestre: "Semestre 1",
			cours: null,
			session: "Examen normal",
			session_examen: null,
		},
		ctx: null,
		enseignant: null,
		data: null,
		cur: {},
		snap: {},
		rt_cur: {},
		rt_snap: {},
		busy: false,
		preview: {},
		ues_seq: 0,
		anonyme: false,
	};

	// ------------------------------------------------------------------
	// helpers
	// ------------------------------------------------------------------
	function to_num(v) {
		if (v === null || v === undefined) return null;
		if (typeof v === "string") {
			v = v.trim().replace(",", ".");
			if (v === "") return null;
		}
		const n = Number(v);
		return Number.isFinite(n) ? n : null;
	}

	// Valeur saisie normalisée : null (vide), "ABS" (absent, compte 0) ou nombre ; undefined si invalide.
	function to_val(v) {
		if (v === null || v === undefined) return null;
		const s = String(v).trim();
		if (s === "") return null;
		if (/^abs(ent)?$/i.test(s)) return "ABS";
		const n = to_num(s);
		return n === null ? undefined : n;
	}

	function val_invalide(v) {
		const x = to_val(v);
		return x === undefined || (typeof x === "number" && (x < 0 || x > 20));
	}

	function esc(s) {
		return String(s === null || s === undefined ? "" : s).replace(
			/[&<>"']/g,
			(c) =>
				({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
		);
	}

	function toast(message, indicator) {
		frappe.show_alert({ message, indicator: indicator || "green" }, 4);
	}

	function msg_error(message) {
		frappe.msgprint({ title: __("Erreur"), message, indicator: "red" });
	}

	function error_message(err) {
		if (!err) return __("Une erreur est survenue.");
		if (typeof err === "string") return err;
		if (err.message) return err.message;
		if (err._server_messages) {
			try {
				const msgs = JSON.parse(err._server_messages);
				if (msgs && msgs.length) return msgs.join("<br>");
			} catch (e) {
				/* ignore */
			}
		}
		return __("Une erreur est survenue.");
	}

	function qs(params) {
		const p = new URLSearchParams();
		for (const [k, v] of Object.entries(params || {})) {
			if (v === null || v === undefined || v === "") continue;
			if (Array.isArray(v) || typeof v === "object") p.append(k, JSON.stringify(v));
			else p.append(k, v);
		}
		return p.toString();
	}

	function api_download(method, params) {
		const a = document.createElement("a");
		a.href = "/api/method/" + method + "?" + qs(params);
		a.style.display = "none";
		document.body.appendChild(a);
		a.click();
		a.remove();
	}

	function is_rattrapage_view() {
		return selected_mode() === "rattrapage";
	}

	function is_cc_view() {
		return selected_mode() === "cc";
	}

	function selected_mode() {
		const t = state.filters.session || TYPE_EXAMEN_EVAL;
		if (t === TYPE_CC_EVAL) return "cc";
		if (t === TYPE_RATTRAPAGE_EVAL) return "rattrapage";
		return "examen";
	}

	function active_type() {
		const mode = selected_mode();
		if (mode === "cc") return "CC";
		if (mode === "rattrapage") return TYPE_RATTRAPAGE;
		return TYPE_EXAMEN;
	}

	function mode_fields(mode) {
		// Colonnes de l'évaluation affichée, d'après la formule de la matière.
		const c = (state.data && state.data.colonnes) || {};
		return (mode === "cc" ? c.cc : c.examen) || [];
	}

	// ------------------------------------------------------------------
	// aperçu automatique des calculs (moteur backend, debouncé)
	// ------------------------------------------------------------------
	let preview_timer = null;
	let preview_dirty = {};
	let autosave_timer = null;
	let autosave_running = false;
	// Enregistrement automatique 2 s après la dernière frappe (et à la sortie d'une case).
	const AUTOSAVE_DELAY = 2000;

	function preview_val(student, key, fallback) {
		const pv = state.preview[student];
		if (pv && pv[key] !== undefined && pv[key] !== null && pv[key] !== "") return pv[key];
		return fallback;
	}

	function schedule_preview(student) {
		preview_dirty[student] = true;
		clearTimeout(preview_timer);
		preview_timer = setTimeout(() => {
			const dirty = Object.keys(preview_dirty);
			preview_dirty = {};
			dirty.forEach((s) => fire_preview(s));
		}, 450);
	}

	function fire_preview(student) {
		if (!state.data || !state.filters.cours || state.busy) return;
		const ctx = state.data_ctx || {};
		let args = { student, teaching_unit: ctx.teaching_unit, academic_year: ctx.academic_year, semestre: ctx.semestre };
		if (is_rattrapage_view()) {
			const rt = to_val(state.rt_cur[student]);
			if (rt == null || rt === undefined) {
				delete state.preview[student];
				update_preview_cells(student);
				return;
			}
			// Même calcul que l'enregistrement : les autres composantes viennent de la session normale.
			args.mode = "rattrapage";
			args.valeurs = JSON.stringify({ rattrapage: rt });
		} else {
			const row = state.cur[student] || {};
			const valeurs = {};
			let une = false, invalide = false;
			toutes_colonnes().forEach((c) => {
				const v = to_val(row[c.field]);
				if (v === undefined) invalide = true;
				else if (v !== null) une = true;
				valeurs[c.field] = v === undefined ? null : v;
			});
			if (!une || invalide) {
				delete state.preview[student];
				update_preview_cells(student);
				return;
			}
			args.valeurs = JSON.stringify(valeurs);
		}
		frappe.call({
			method: API + "calculer_apercu",
			args,
			callback: (r) => {
				state.preview[student] = r.message || {};
				update_preview_cells(student);
				if (r.message && r.message.formule && !is_rattrapage_view()) {
					update_formule_banner(r.message.formule);
				}
			},
			error: () => {
				/* l'aperçu est facultatif : on garde les valeurs enregistrées */
			},
		});
	}

	function update_preview_cells(student) {
		tableWrap.find('[data-pv-student="' + student + '"]').each(function () {
			const key = $(this).data("pv");
			const saved = $(this).attr("data-pv-saved");
			const pv = state.preview[student];
			const resultat = ["note_pct", "note_finale", "grade", "point", "mention"].includes(key);
			if (pv && resultat && !pv.complete) {
				// Note incomplète : en attente (aucun résultat partiel).
				if (key === "note_pct") $(this).html(attente_html(pv.manquantes));
				else $(this).text("—");
			} else if (pv && pv[key] !== undefined && pv[key] !== null && pv[key] !== "") {
				const val = pv[key];
				if (key === "note_pct") $(this).text(fmt_pct(val));
				else if (key === "grade" || key === "mention" || key === "type_resultat") $(this).text(val);
				else $(this).text(fmt_num(val));
			} else if (saved !== undefined) {
				$(this).html(saved === "" ? "—" : saved);
			}
		});
	}

	function attente_html(manquantes) {
		const m = (manquantes || []).join(", ");
		return '<span class="sn-attente" title="' + esc(m ? __("Manque : {0}", [m]) : "") + '">' +
			esc(__("En attente")) + (m ? '<small> — ' + esc(m) + "</small>" : "") + "</span>";
	}

	// ------------------------------------------------------------------
	// page shell
	// ------------------------------------------------------------------
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Saisie des notes"),
		single_column: true,
	});
	page.set_title(__("Saisie des notes"));
	page.set_indicator(__("Prêt"), "green");

	$("<style>")
		.text(STYLES)
		.appendTo("head");

	const content = $('<div class="sn-page"></div>').appendTo(page.body);
	const banner = $('<div class="sn-banner"></div>').css("display", "none").appendTo(content);
	const classesBar = $('<div class="sn-classes"></div>').css("display", "none").appendTo(content);
	const infoBar = $('<div class="sn-info"></div>').css("display", "none").appendTo(content);
	const formuleBar = $('<div class="sn-ue-formule sn-formule-bar"></div>').css("display", "none").appendTo(content);
	const toolbar = $('<div class="sn-toolbar"></div>').css("display", "none").appendTo(content);
	// Période de saisie (bandeau) : avant la barre d'outils.
	const saisieBar = $('<div class="sn-saisie"></div>').css("display", "none").insertBefore(toolbar);
	$(`<style>
		.sn-saisie { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap;
			padding: 10px 14px; margin-bottom: 10px; border: 1px solid var(--border-color); border-radius: 8px; background: var(--card-bg); }
		.sn-saisie .sn-saisie-msg { font-size: 14px; }
		.sn-saisie .sn-saisie-msg.ferme b { color: var(--red-600, #b42318); }
		.sn-saisie .sn-saisie-actions { display: flex; gap: 8px; align-items: center; }
	</style>`).appendTo(content);
	$(`<style>
		.sn-classes { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 8px 12px; margin-bottom: 10px;
			border: 1px solid var(--border-color); border-radius: 8px; background: var(--card-bg); }
		.sn-classes .sn-classes-titre { font-size: 12px; color: var(--text-muted); margin-right: 4px; }
		.sn-classes .sn-classe { border: 1px solid var(--border-color); background: var(--control-bg); border-radius: 16px;
			padding: 3px 10px; font-size: 12px; cursor: pointer; display: inline-flex; gap: 6px; align-items: center; }
		.sn-classes .sn-classe:hover { border-color: var(--primary); }
		.sn-classes .sn-classe.active { border-color: var(--primary); background: var(--primary); color: #fff; }
		.sn-classes .sn-classe .sn-av { font-weight: 600; padding: 0 6px; border-radius: 10px; background: var(--gray-200, #eee); color: var(--gray-800, #333); }
		.sn-classes .sn-classe .sn-av.complet { background: var(--green-100, #dcfce7); color: var(--green-800, #166534); }
		.sn-classes .sn-classe .sn-av.partiel { background: var(--orange-100, #ffedd5); color: var(--orange-800, #9a3412); }
	</style>`).appendTo(content);
	const anonBar = $('<div class="sn-anonbar"></div>').css("display", "none").appendTo(content);
	const tableWrap = $('<div class="sn-table-wrap"></div>').css("display", "none").appendTo(content);
	const emptyEl = $('<div class="sn-empty"></div>').css("display", "none").appendTo(content);

	// ------------------------------------------------------------------
	// filters
	// ------------------------------------------------------------------
	const fld = {};
	fld.academic_year = page.add_field({
		fieldname: "academic_year",
		label: __("Année académique"),
		fieldtype: "Link",
		options: "Academic Year",
		reqd: 1,
		change: () => {
			reset_downstream("academic_year");
			charger_portee();
			charger_matieres();
		},
	});
	// Saisie par matière : on choisit la matière (tronc commun et cours liés = une entrée), puis on passe d'une
	// classe à l'autre par la barre des classes. Par classe : filière, niveau puis matière (comme avant).
	fld.mode_saisie = page.add_field({
		fieldname: "mode_saisie",
		label: __("Saisie"),
		fieldtype: "Select",
		options: [{ value: "matiere", label: __("Par matière") }, { value: "classe", label: __("Par classe") }],
		change: () => {
			const mode = fld.mode_saisie.get_value() || "classe";
			try { localStorage.setItem(CLE_MODE_SAISIE, mode); } catch (e) { /* ignore */ }
			appliquer_mode();
			if (mode === "matiere") charger_matieres();
		},
	});
	fld.matiere = page.add_field({
		fieldname: "matiere",
		label: __("Matière"),
		fieldtype: "Select",
		options: [""],
		change: () => choisir_matiere(),
	});
	fld.faculty = page.add_field({
		fieldname: "faculty",
		label: __("Faculté"),
		fieldtype: "Link",
		options: "Faculty",
		change: () => {
			reset_downstream("faculty");
			update_filiere_query();
		},
	});
	fld.filiere = page.add_field({
		fieldname: "filiere",
		label: __("Filière"),
		fieldtype: "Link",
		options: "Field of study",
		reqd: 1,
		change: () => {
			reset_downstream("filiere");
			load_levels();
		},
	});
	fld.niveau = page.add_field({
		fieldname: "niveau",
		label: __("Niveau"),
		fieldtype: "Select",
		options: [""],
		reqd: 1,
		change: () => {
			reset_downstream("niveau");
			maybe_load_cours();
		},
	});
	fld.semestre = page.add_field({
		fieldname: "semestre",
		label: __("Semestre"),
		fieldtype: "Select",
		options: ["Semestre 1", "Semestre 2"],
		reqd: 1,
		change: () => {
			reset_downstream("semestre");
			if (mode_saisie() === "matiere") charger_matieres();
			else maybe_load_cours();
		},
	});
	fld.cours = page.add_field({
		fieldname: "cours",
		label: __("Cours"),
		fieldtype: "Select",
		options: [""],
		reqd: 1,
		change: () => {
			flush_autosave();
			read_filters();
			if (state.filters.cours) {
				load_data();
			} else {
				clear_data();
			}
		},
	});
	fld.session = page.add_field({
		fieldname: "session",
		label: __("Type d'évaluation"),
		fieldtype: "Select",
		options: TYPES_EVALUATION,
		change: () => {
			// Chaque évaluation a ses colonnes, sa session et (au rattrapage) ses étudiants admissibles.
			flush_autosave();
			read_filters();
			if (state.filters.cours) load_data();
		},
	});

	fld.semestre.set_input("Semestre 1");
	fld.session.set_input(TYPE_EXAMEN_EVAL);
	appliquer_mode();  // avant le contexte utilisateur : filtres « par classe », champ Matière masqué

	// Sélecteur de session d'examen. Une UE peut avoir plusieurs sessions
	// (rattrapages successifs, sessions crées à des dates différentes) : sans
	// ce sélecteur, la page n'affichait que la dernière session résolue
	// automatiquement et les notes des autres devenaient inaccessibles.
	fld.session_cible = page.add_field({
		fieldname: "session_cible",
		label: __("Session d'examen"),
		fieldtype: "Select",
		options: [""],
		reqd: 0,
		depends_on: "eval:doc.cours",
		change: () => {
			flush_autosave();
			read_filters();
			load_data();
		},
	});

	function read_filters() {
		const vals = page.get_form_values();
		state.filters.academic_year = vals.academic_year || null;
		state.filters.faculty = vals.faculty || null;
		state.filters.filiere = vals.filiere || null;
		state.filters.niveau = vals.niveau || null;
		state.filters.semestre = vals.semestre || null;
		state.filters.cours = vals.cours || null;
		state.filters.session = vals.session || TYPE_EXAMEN_EVAL;
		state.filters.session_examen = vals.session_cible || null;
	}

	const FIELD_ORDER = ["academic_year", "faculty", "filiere", "niveau", "semestre", "cours"];

	function update_filiere_query() {
		read_filters();
		const ctx = state.ctx;
		let filters = {};
		if (state.filters.faculty) filters.faculte = state.filters.faculty;
		const portee = state.portee;
		if (portee && !portee.libre) filters.name = ["in", portee.filieres.length ? portee.filieres : [""]];
		else if (ctx && !ctx.is_admin && ctx.filieres.length) filters.name = ["in", ctx.filieres];
		fld.filiere.df.get_query = () => ({ filters });
		fld.filiere.refresh();
	}

	function reset_downstream(field) {
		read_filters();
		const idx = FIELD_ORDER.indexOf(field);
		const downstream = idx >= 0 ? FIELD_ORDER.slice(idx + 1) : ["cours"];
		downstream.forEach((f) => {
			if (f === "filiere") {
				fld.filiere.set_input("");
				state.filters.filiere = null;
			} else if (f === "niveau") {
				fld.niveau.set_input("");
				fld.niveau.df.options = [""];
				fld.niveau.refresh();
				state.filters.niveau = null;
			} else if (f === "semestre") {
				fld.semestre.set_input("Semestre 1");
				state.filters.semestre = "Semestre 1";
			} else if (f === "cours") {
				fld.cours.set_input("");
				fld.cours.df.options = [""];
				fld.cours.refresh();
				state.filters.cours = null;
			}
		});
		clear_data();
	}

	function clear_data() {
		flush_autosave();
		classesBar.hide();
		state.data = null;
		state.data_ctx = null;
		state.cur = {};
		state.snap = {};
		state.rt_cur = {};
		state.rt_snap = {};
		// Le sélecteur dépend de la classe et du cours affichés : il doit
		// repartir vide pour ne pas proposer une session hors contexte.
		if (fld.session_cible) {
			fld.session_cible.set_input("");
			fld.session_cible.refresh();
			$(fld.session_cible.$wrapper[0]).toggle(false);
		}
		state.filters.session_examen = null;
		state.preview = {};
		preview_dirty = {};
		clearTimeout(preview_timer);
		clearTimeout(autosave_timer);
		render();
	}

	function show_banner(message) {
		banner.html('<span class="sn-banner-msg">' + esc(message) + "</span>").show();
	}

	function hide_banner() {
		banner.hide();
	}

	// ------------------------------------------------------------------
	// user context & teacher
	// ------------------------------------------------------------------
	function normalize_context(raw) {
		const roles = [];
		const faculties = [];
		const filieres = [];
		const niveaux = [];
		let default_academic_year = null;
		let academic_year_list = [];
		(raw || []).forEach((c) => {
			if (c.role) roles.push(c.role);
			if (c.default_academic_year) default_academic_year = c.default_academic_year;
			if (Array.isArray(c.academic_year_list)) academic_year_list = c.academic_year_list;
			(c.faculty || []).forEach((f) => {
				if (f.name) faculties.push(f.name);
			});
			(c.filiere || []).forEach((f) => {
				if (f.name) filieres.push(f.name);
			});
			(c.niveau || []).forEach((n) => {
				if (n.name) niveaux.push(n.name);
			});
		});
		return {
			roles: Array.from(new Set(roles)),
			faculties: Array.from(new Set(faculties)),
			filieres: Array.from(new Set(filieres)),
			niveaux: Array.from(new Set(niveaux)),
			default_academic_year,
			academic_year_list,
			is_admin: roles.includes("Administrator") || roles.includes("System Manager"),
			is_coordinator: roles.includes("Planning Manager") || roles.includes("Coordonateur"),
			is_teacher: roles.includes("Teacher"),
		};
	}

	function apply_context() {
		const ctx = state.ctx;
		if (!ctx) return;
		const is_restricted = !ctx.is_admin && (ctx.filieres.length || ctx.faculties.length || ctx.niveaux.length);

		if (ctx.academic_year_list && ctx.academic_year_list.length) {
			const names = ctx.academic_year_list.map((a) => a.name);
			fld.academic_year.df.get_query = () => ({ filters: { name: ["in", names] } });
			fld.academic_year.refresh();
		}
		if (is_restricted && ctx.faculties.length) {
			fld.faculty.df.get_query = () => ({ filters: { name: ["in", ctx.faculties] } });
			fld.faculty.refresh();
			if (ctx.faculties.length === 1) fld.faculty.set_input(ctx.faculties[0]);
		}
		if (is_restricted && ctx.filieres.length) {
			if (ctx.filieres.length === 1) fld.filiere.set_input(ctx.filieres[0]);
		}
		if (ctx.default_academic_year) {
			fld.academic_year.set_input(ctx.default_academic_year);
		}
		update_filiere_query();
		read_filters();
		if (ctx.filieres.length === 1) load_levels();
		charger_portee();
		if (!state.mode_initialise) {
			state.mode_initialise = true;
			fld.mode_saisie.set_input(mode_par_defaut());
		}
		appliquer_mode();
		charger_matieres();
		// Année de la session, filtres à valeur unique choisis et verrouillés.
		if (Udshed.Filtres && !state.filtres_verrouilles) {
			state.filtres_verrouilles = true;
			Udshed.Filtres.verrouiller(page).then(() => read_filters());
		}
	}

	// Filtres limités aux matières assignées à l'utilisateur pour l'année (udshed.api.saisie_notes.portee_saisie) :
	// facultés, filières et niveaux sans matière à lui ne sont pas proposés ; une seule valeur possible est choisie.
	function charger_portee() {
		read_filters();
		const annee = state.filters.academic_year;
		if (!annee) return;
		const seq = (state.portee_seq = (state.portee_seq || 0) + 1);
		frappe.xcall(API + "portee_saisie", { academic_year: annee }).then((portee) => {
			if (seq !== state.portee_seq) return;
			state.portee = portee || { libre: true };
			if (state.portee.libre) {
				update_filiere_query();
				return;
			}
			const p = state.portee;
			fld.faculty.df.get_query = () => ({ filters: { name: ["in", p.facultes.length ? p.facultes : [""]] } });
			fld.faculty.refresh();
			update_filiere_query();
			if (!p.filieres.length) {
				show_banner(__("Aucune matière ne vous est assignée pour l'année {0}.", [annee]));
				return;
			}
			read_filters();
			if (state.filters.faculty && !p.facultes.includes(state.filters.faculty)) fld.faculty.set_input("");
			if (state.filters.filiere && !p.filieres.includes(state.filters.filiere)) {
				fld.filiere.set_input("");
				reset_downstream("filiere");
			}
			if (p.facultes.length === 1 && !state.filters.faculty) fld.faculty.set_input(p.facultes[0]);
			if (p.filieres.length === 1 && !state.filters.filiere) fld.filiere.set_input(p.filieres[0]);
			read_filters();
			update_filiere_query();
			if (state.filters.filiere) load_levels();
		});
	}

	// ------------------------------------------------------------------
	// saisie par matière & raccourci entre classes (udshed.api.saisie_notes.matieres_de_saisie)
	// ------------------------------------------------------------------
	const CLE_MODE_SAISIE = "udshed_saisie_notes_mode";

	function mode_saisie() {
		return fld.mode_saisie.get_value() || "classe";
	}

	function appliquer_mode() {
		const par_matiere = mode_saisie() === "matiere";
		["faculty", "filiere", "niveau", "cours"].forEach((f) => $(fld[f].$wrapper).toggle(!par_matiere));
		$(fld.matiere.$wrapper).toggle(par_matiere);
	}

	function mode_par_defaut() {
		let mode = null;
		try { mode = localStorage.getItem(CLE_MODE_SAISIE); } catch (e) { /* ignore */ }
		if (mode === "matiere" || mode === "classe") return mode;
		const ctx = state.ctx;
		// L'enseignant pense « ma matière » ; la scolarité et le coordonnateur, « une classe ».
		return ctx && ctx.is_teacher && !ctx.is_admin && !ctx.is_coordinator ? "matiere" : "classe";
	}

	function libelle_classe(c, groupe) {
		const plusieurs = groupe && new Set(groupe.classes.map((x) => x.intitule)).size > 1;
		return c.filiere_label + " — " + c.niveau_label + (plusieurs ? " · " + c.intitule : "");
	}

	function charger_matieres() {
		if (mode_saisie() !== "matiere") return;
		read_filters();
		if (!state.filters.academic_year) return;
		const seq = (state.matieres_seq = (state.matieres_seq || 0) + 1);
		frappe.xcall(API + "matieres_de_saisie", {
			academic_year: state.filters.academic_year, semestre: state.filters.semestre,
		}).then((groupes) => {
			if (seq !== state.matieres_seq) return;
			state.matieres = groupes || [];
			const avant = fld.matiere.get_value();
			fld.matiere.df.options = [""].concat(state.matieres.map((g) => ({
				value: g.cle,
				label: g.libelle + (g.classes.length > 1 ? " — " + __("{0} classes", [g.classes.length]) : " — " + libelle_classe(g.classes[0])),
			})));
			fld.matiere.refresh();
			const garde = avant && state.matieres.some((g) => g.cle === avant);
			fld.matiere.set_input(garde ? avant : "");
			if (!state.matieres.length) {
				clear_data();
				classesBar.hide();
				show_banner(__("Aucune matière à saisir pour {0} ({1}).", [state.filters.academic_year, state.filters.semestre]));
				return;
			}
			hide_banner();
			if (state.matieres.length === 1 && !garde) fld.matiere.set_input(state.matieres[0].cle);
			if (!garde) choisir_matiere();
		});
	}

	function choisir_matiere() {
		const g = (state.matieres || []).find((x) => x.cle === fld.matiere.get_value());
		if (!g) {
			flush_autosave();
			fld.cours.set_input("");
			read_filters();
			clear_data();
			classesBar.hide();
			return;
		}
		read_filters();
		// La classe affichée fait partie de la matière : on la garde, sinon la première classe.
		const actuelle = g.classes.find((c) => c.teaching_unit === state.filters.cours && c.filiere === state.filters.filiere
			&& c.niveau_label === state.filters.niveau);
		aller_a_classe(actuelle || g.classes[0]);
	}

	function ajouter_option(champ, option) {
		const valeur = typeof option === "string" ? option : option.value;
		const options = (champ.df.options || []).slice();
		if (!options.some((o) => (typeof o === "string" ? o : o.value) === valeur)) {
			options.push(option);
			champ.df.options = options;
			champ.refresh();
		}
	}

	function aller_a_classe(c) {
		flush_autosave();  // les notes en cours partent dans la classe affichée (contexte figé au chargement)
		if (c.faculte) fld.faculty.set_input(c.faculte);
		fld.filiere.set_input(c.filiere);
		ajouter_option(fld.niveau, c.niveau_label);
		fld.niveau.set_input(c.niveau_label);
		ajouter_option(fld.cours, { value: c.teaching_unit, label: c.intitule });
		fld.cours.set_input(c.teaching_unit);
		if (c.semestre && c.semestre !== fld.semestre.get_value()) fld.semestre.set_input(c.semestre);
		fld.session_cible.set_input("");
		update_filiere_query();
		read_filters();
		state.filters.session_examen = null;
		load_data();
	}

	let classes_timer = null;
	function rafraichir_classes_bientot() {
		clearTimeout(classes_timer);
		classes_timer = setTimeout(rafraichir_classes, 1500);
	}

	function rafraichir_classes() {
		read_filters();
		const f = state.filters;
		if (!f.cours || !f.academic_year) {
			classesBar.hide();
			return;
		}
		const seq = (state.classes_seq = (state.classes_seq || 0) + 1);
		frappe.xcall(API + "matieres_de_saisie", {
			academic_year: f.academic_year, semestre: f.semestre, type_dexamen: f.session, teaching_unit: f.cours,
		}).then((groupes) => {
			if (seq !== state.classes_seq) return;
			const g = (groupes || [])[0];
			// En mode par classe, la barre n'apparaît que si la matière est suivie par plusieurs classes.
			if (!g || (g.classes.length < 2 && mode_saisie() !== "matiere")) {
				classesBar.hide();
				return;
			}
			if (mode_saisie() === "matiere" && fld.matiere.get_value() !== g.cle) {
				ajouter_option(fld.matiere, { value: g.cle, label: g.libelle });
				fld.matiere.set_input(g.cle);
			}
			const cur = state.filters;
			const total = g.classes.reduce((a, c) => a + (c.effectif || 0), 0);
			const faites = g.classes.reduce((a, c) => a + (c.saisies || 0), 0);
			const html = g.classes.map((c, i) => {
				const active = c.teaching_unit === cur.cours && c.filiere === cur.filiere && c.niveau_label === cur.niveau;
				const etat = c.effectif && c.saisies >= c.effectif ? "complet" : (c.saisies ? "partiel" : "");
				return `<button type="button" class="sn-classe${active ? " active" : ""}" data-i="${i}"
					title="${esc(__("{0} note(s) saisie(s) sur {1} étudiant(s)", [c.saisies || 0, c.effectif || 0]))}">
					${esc(libelle_classe(c, g))}<span class="sn-av ${etat}">${c.saisies || 0}/${c.effectif || 0}</span></button>`;
			}).join("");
			classesBar.html(`<span class="sn-classes-titre">${esc(g.classes.length > 1
				? __("Classes de « {0} » ({1}/{2} saisies) :", [g.libelle, faites, total])
				: __("Classe de « {0} » :", [g.libelle]))}</span>${html}`).show();
			classesBar.find(".sn-classe").on("click", function () {
				const c = g.classes[Number($(this).data("i"))];
				if (!$(this).hasClass("active")) aller_a_classe(c);
			});
		}).catch(() => classesBar.hide());
	}

	function load_context() {
		Udshed.Loading.call({
			method: "udshed.api.user_data.get_user_context",
			loading_message: __("Chargement du contexte utilisateur..."),
			callback: (r) => {
				state.ctx = normalize_context(r.message);
				apply_context();
			},
		});
		Udshed.Loading.call({
			method: API + "get_enseignant_courant",
			loading_message: __("Chargement de l'enseignant..."),
			callback: (r) => {
				state.enseignant = r.message || null;
				if (state.ctx) apply_context();
			},
		});
	}

	// ------------------------------------------------------------------
	// dependent selects
	// ------------------------------------------------------------------
	function load_levels() {
		read_filters();
		fld.niveau.df.options = [""];
		fld.niveau.refresh();
		if (!state.filters.filiere) return;
		Udshed.Loading.call({
			method: "udshed.api.course.get_levels_for_field",
			loading_message: __("Chargement des niveaux académiques..."),
			args: { field_of_study: state.filters.filiere },
			callback: (r) => {
				const levels = r.message || [];
				const ctx = state.ctx;
				let allowed = levels;
				const portee = state.portee;
				if (portee && !portee.libre) {
					const miens = (portee.niveaux[state.filters.filiere] || []).map((n) => String(n.name));
					allowed = levels.filter((l) => miens.includes(String(l.name)));
				} else if (ctx && !ctx.is_admin && ctx.niveaux.length) {
					allowed = levels.filter((l) => ctx.niveaux.includes(l.name));
				}
				fld.niveau.df.options = [""].concat(allowed.map((l) => l.level));
				fld.niveau.refresh();
				if (allowed.length === 1) {
					fld.niveau.set_input(allowed[0].level);
					maybe_load_cours();
				}
			},
		});
	}

	function maybe_load_cours() {
		read_filters();
		const previous = state.filters.cours;
		if (!previous) {
			fld.cours.df.options = [""];
			fld.cours.refresh();
		}
		if (!state.filters.academic_year || !state.filters.filiere || !state.filters.niveau) return;
		const ctx = state.ctx;
		let teacher = null;
		if (ctx && ctx.is_teacher && !ctx.is_admin && !ctx.is_coordinator) {
			teacher = state.enseignant ? state.enseignant.name : null;
		}
		const seq = ++state.ues_seq;
		Udshed.Loading.call({
			method: API + "get_ues",
			loading_message: __("Chargement des cours..."),
			args: {
				academic_year: state.filters.academic_year,
				filiere: state.filters.filiere,
				niveau: state.filters.niveau,
				semestre: state.filters.semestre,
				teacher: teacher || null,
			},
			callback: (r) => {
				if (seq !== state.ues_seq) return;
				const ues = r.message || [];
				const opts = ues.map((u) => ({
					value: u.name,
					label: u.intitule + (u.code ? " (" + u.code + ")" : "") + (u.credits ? " — " + u.credits + " cr" : ""),
				}));
				const keep = previous && ues.some((u) => u.name === previous);
				fld.cours.df.options = [""].concat(opts);
				fld.cours.refresh();
				if (previous && !keep) {
					fld.cours.set_input("");
					fld.cours.refresh();
					read_filters();
					clear_data();
				}
				if (!ues.length) {
					show_banner(__("Aucun cours trouvé pour ces filtres."));
				} else {
					hide_banner();
					if (ues.length === 1 && !state.filters.cours) {
						fld.cours.set_input(ues[0].name);
						read_filters();
						load_data();
					}
				}
			},
		});
	}

	// ------------------------------------------------------------------
	// data loading
	// ------------------------------------------------------------------
	function load_data() {
		flush_autosave();
		read_filters();
		if (!state.filters.cours) return;
		show_banner(__("Chargement des notes..."));
		Udshed.Loading.call({
			method: API + "charger_data",
			loading_message: __("Chargement des notes..."),
			args: {
				academic_year: state.filters.academic_year,
				filiere: state.filters.filiere,
				niveau: state.filters.niveau,
				semestre: state.filters.semestre,
				teaching_unit: state.filters.cours,
				type_dexamen: state.filters.session,
				session_examen: state.filters.session_examen || null,
			},
			freeze: true,
			freeze_message: __("Chargement des notes..."),
			callback: (r) => {
				state.data = r.message;
				// Contexte de saisie figé au chargement : l'enregistrement automatique l'utilise même si
				// les filtres changent entre-temps (les notes partent toujours dans la bonne classe).
				state.data_ctx = {
					academic_year: state.filters.academic_year,
					filiere: state.filters.filiere,
					niveau: state.filters.niveau,
					semestre: state.filters.semestre,
					teaching_unit: state.filters.cours,
					mode: selected_mode(),
				};
				hide_banner();
				load_state();
				state.preview = {};
				preview_dirty = {};
				remplir_selecteur_session();
				state.data_ctx.session_examen = session_cible();
				render();
				proposer_restauration();
				rafraichir_classes();
			},
			error: (e) => {
				console.error("[note-udshed] charger_data ERROR =", e);
				state.data = null;
				render();
				show_banner(error_message(e));
			},
		});
	}

	// Le sélecteur n'est utile qu'à partir de 2 sessions : masqué sinon, pour
	// ne pas encombrer l'écran dans le cas courant d'une session unique.
	function session_cle_courante() {
		// Le contrôle continu est porté par la session normale.
		return selected_mode() === "rattrapage" ? "rattrapage" : "normale";
	}

	function sessions_disponibles() {
		const cle = session_cle_courante();
		const data = state.data || {};
		if (data.sessions_liste && data.sessions_liste[cle]) return data.sessions_liste[cle];
		// Repli : reconstruire la liste depuis la session résolue par le backend.
		const s = (data.sessions || {})[cle];
		return s && s.name ? [{ name: s.name, statut: s.statut, nb_notes: null, nb_ues: null }] : [];
	}

	// Session à transmettre au backend : celle choisie si le sélecteur est
	// visible, sinon null pour laisser la résolution automatique historique.
	function session_cible() {
		const liste = sessions_disponibles();
		if (liste.length < 2) return null;
		return state.filters.session_examen || (liste[0] && liste[0].name) || null;
	}

	function libelle_session(s) {
		const bits = [s.name];
		if (s.statut) bits.push(s.statut);
		if (s.nb_notes != null) {
			bits.push(__("{0} note(s)", [s.nb_notes]));
		}
		if (s.nb_ues != null) bits.push(__("{0} UE", [s.nb_ues]));
		return bits.join(" — ");
	}

	function remplir_selecteur_session() {
		if (!fld.session_cible) return;
		const liste = sessions_disponibles();
		const options = [""].concat(liste.map((s) => ({ value: s.name, label: libelle_session(s) })));
		fld.session_cible.df.options = options;
		const active = (state.data && state.data.sessions || {})[session_cle_courante()];
		const courante = (active && active.name) || "";
		fld.session_cible.set_input(courante);
		fld.session_cible.refresh();
		fld.session_cible.df.depends_on = "eval:doc.cours";
		$(fld.session_cible.$wrapper[0]).toggle(liste.length > 1);
		state.filters.session_examen = liste.length > 1 ? courante : null;
	}

	function load_state() {
		state.cur = {};
		state.snap = {};
		state.rt_cur = {};
		state.rt_snap = {};
		const colonnes = toutes_colonnes();
		(state.data.lignes || []).forEach((ligne) => {
			const valeurs = ligne.valeurs || {};
			const map = {}, snap = {};
			colonnes.forEach((c) => {
				const v = valeurs[c.field];
				map[c.field] = v == null ? "" : String(v);
				snap[c.field] = v == null ? null : to_val(v);
			});
			state.cur[ligne.student] = map;
			state.snap[ligne.student] = snap;
			const rt = (ligne.rattrapage || {}).valeur;
			state.rt_cur[ligne.student] = rt == null ? "" : String(rt);
			state.rt_snap[ligne.student] = rt == null ? null : to_val(rt);
		});
	}

	// ------------------------------------------------------------------
	// copie de secours locale (navigateur) des notes non enregistrées
	// ------------------------------------------------------------------
	function cle_secours(ctx) {
		ctx = ctx || state.data_ctx;
		if (!ctx) return null;
		return "udshed-saisie:" + [ctx.academic_year, ctx.filiere, ctx.niveau, ctx.semestre, ctx.teaching_unit,
			ctx.mode, ctx.session_examen || ""].join("|");
	}

	function lire_secours(cle) {
		try {
			return JSON.parse(localStorage.getItem(cle) || "null");
		} catch (e) {
			return null;
		}
	}

	function ecrire_secours() {
		const cle = cle_secours();
		if (!cle) return;
		const contenu = {};
		(state.data.students || []).forEach((s) => {
			if (is_rattrapage_view()) {
				if (to_val(state.rt_cur[s.student]) !== state.rt_snap[s.student]) contenu[s.student] = { rattrapage: state.rt_cur[s.student] };
			} else if (row_changed(s.student)) {
				contenu[s.student] = Object.assign({}, state.cur[s.student]);
			}
		});
		try {
			if (Object.keys(contenu).length) localStorage.setItem(cle, JSON.stringify({ le: Date.now(), notes: contenu }));
			else localStorage.removeItem(cle);
		} catch (e) {
			/* stockage indisponible : la saisie continue sans copie de secours */
		}
	}

	function proposer_restauration() {
		const cle = cle_secours();
		const secours = cle && lire_secours(cle);
		if (!secours || !secours.notes) return;
		const differences = Object.keys(secours.notes).filter((student) => {
			if (!state.cur[student]) return false;
			const n = secours.notes[student];
			if (is_rattrapage_view()) return to_val(n.rattrapage) !== state.rt_snap[student];
			return Object.keys(n).some((f) => f in state.cur[student] && to_val(n[f]) !== to_val(state.cur[student][f]));
		});
		if (!differences.length) {
			try { localStorage.removeItem(cle); } catch (e) { /* ignore */ }
			return;
		}
		frappe.confirm(
			__("{0} note(s) saisie(s) sur ce poste n'ont pas été enregistrées (coupure, fermeture de la page…). Les restaurer et les enregistrer maintenant ?", [differences.length]),
			() => {
				differences.forEach((student) => {
					const n = secours.notes[student];
					if (is_rattrapage_view()) state.rt_cur[student] = n.rattrapage == null ? "" : String(n.rattrapage);
					else Object.keys(n).forEach((f) => { if (f in state.cur[student]) state.cur[student][f] = n[f]; });
				});
				render();
				flush_autosave();
			},
			() => {
				try { localStorage.removeItem(cle); } catch (e) { /* ignore */ }
			}
		);
	}

	function notes_en_attente() {
		if (!state.data) return false;
		return (state.data.students || []).some((s) =>
			row_changed(s.student) || to_val(state.rt_cur[s.student]) !== state.rt_snap[s.student]);
	}

	// Avant de quitter la page avec des notes non enregistrées : avertissement du navigateur.
	window.addEventListener("beforeunload", (e) => {
		if (!notes_en_attente()) return;
		flush_autosave();
		e.preventDefault();
		e.returnValue = "";
	});

	function ue_credits() {
		return state.data && state.data.ue_info && state.data.ue_info.credits != null ? state.data.ue_info.credits : "";
	}

	// ------------------------------------------------------------------
	// formule / aperçu
	// ------------------------------------------------------------------
	function formule_display(formule) {
		const f = formule || (state.data && state.data.formule);
		if (!f || !f.composantes || !f.composantes.length) {
			return (
				'<span class="sn-formule-warn">⚠ ' +
				__("Aucune formule active trouvée pour cette combinaison (vérifier Grade Formula).") +
				"</span>"
			);
		}
		const chips = f.composantes
			.map(
				(c) =>
					'<span class="sn-chip">' +
					esc(COMPOSANTE_COURT[c.composante] || c.composante) +
					" <strong>" +
					esc(c.pourcentage) +
					" %</strong></span>"
			)
			.join("");
		return '<span class="sn-formule-label">' + __("Formule appliquée :") + "</span> " + chips;
	}

	function update_formule_banner(formule) {
		formuleBar.html(formule_display(formule)).show();
	}

	function formule_complete_msg() {
		const f = state.data && state.data.formule;
		if (!f || !f.composantes || !f.composantes.length) {
			return __("Aucune formule active trouvée pour cette UE. Configurez une Grade Formula (Paramétrage des formules) pour générer le PDF.");
		}
		return null;
	}

	function row_changed(student) {
		const cur = state.cur[student] || {};
		const snap = state.snap[student] || {};
		return toutes_colonnes().some((c) => to_val(cur[c.field]) !== (snap[c.field] === undefined ? null : snap[c.field]));
	}

	// ------------------------------------------------------------------
	// rendering
	// ------------------------------------------------------------------
	function render() {
		read_filters();
		const has_data = !!state.data;
		toolbar.toggle(has_data);
		tableWrap.toggle(has_data);
		infoBar.toggle(has_data);
		formuleBar.toggle(has_data);
		anonBar.toggle(has_data);
		if (!has_data) {
			emptyEl.show().html(
				'<div class="sn-empty-icon">' +
					"&#128221;" +
					"</div>" +
					'<div class="sn-empty-title">' +
					__("Sélectionnez un cours") +
					"</div>" +
					'<div class="sn-empty-sub">' +
					__("Sélectionnez une faculté, une filière, un niveau, un semestre et un cours pour afficher les étudiants inscrits.") +
					"</div>"
			);
			return;
		}
		emptyEl.hide();
		render_info();
		render_toolbar();
		render_anonymat();
		if (selected_mode() === "rattrapage") render_rattrapage();
		else render_ev(selected_mode());
		render_saisie();
	}

	// ------------------------------------------------------------------
	// période de saisie : bandeau, confirmation, demande de réouverture
	// ------------------------------------------------------------------
	function etat_saisie() {
		const s = state.data && state.data.saisie;
		return s ? s[selected_mode()] || s.examen : null;
	}

	function args_saisie() {
		const types = { cc: "CC", examen: "Examen", rattrapage: "Rattrapage" };
		return {
			academic_year: state.filters.academic_year, filiere: state.filters.filiere, niveau: state.filters.niveau,
			semestre: state.filters.semestre, teaching_unit: state.filters.cours, type_dexamen: types[selected_mode()],
			session_examen: state.filters.session_examen || null,
		};
	}

	function render_saisie() {
		const e = etat_saisie();
		// Consultation seule : seul l'enseignant chargé de la matière saisit et modifie ses notes.
		const consultation = !!(state.data && state.data.modifiable === false);
		if (consultation) {
			saisieBar.show().html(`<div class="sn-saisie-msg ferme"><b>${esc(__("Consultation seule : seul l'enseignant chargé de cette matière saisit et modifie ses notes. Une note se corrige ensuite par une demande de correction."))}</b></div>`);
			tableWrap.find("input, select, textarea").prop("disabled", true);
			toolbar.find(".sn-btn-save").prop("disabled", true);
			return;
		}
		if (!e) {
			saisieBar.hide();
			return;
		}
		const ferme = !e.ouverte;
		let actions = "";
		if (e.soumis && e.ouverte)
			actions += `<button type="button" class="btn btn-default btn-sm sn-confirmer">${e.confirmation ? __("Confirmer à nouveau") : __("Confirmer ma saisie")}</button>`;
		if (e.soumis && e.fermee_apres_limite && !e.derogation)
			actions += e.demande
				? `<span class="text-muted">${__("Demande de réouverture en attente ({0})", [esc(e.demande)])}</span>`
				: `<button type="button" class="btn btn-default btn-sm sn-demander">${__("Demander une réouverture")}</button>`;
		const conf = e.confirmation
			? `<div class="text-muted small">${__("Saisie confirmée par {0} le {1}", [esc(e.confirmation.par), esc(frappe.datetime.str_to_user(e.confirmation.le))])}</div>`
			: "";
		saisieBar.show().html(`<div class="sn-saisie-msg ${ferme ? "ferme" : ""}"><b>${esc(e.message)}</b>${conf}</div>
			<div class="sn-saisie-actions">${actions}</div>`);
		// Saisie fermée : la grille passe en lecture seule.
		tableWrap.find("input, select, textarea").prop("disabled", ferme);
		toolbar.find(".sn-btn-save").prop("disabled", ferme);
		saisieBar.find(".sn-confirmer").on("click", confirmer_saisie);
		saisieBar.find(".sn-demander").on("click", demander_reouverture);
	}

	function confirmer_saisie() {
		frappe.confirm(__("Confirmer que la saisie de cette évaluation est terminée ? Vous pourrez encore la modifier jusqu'à la date limite."), () => {
			frappe.xcall("udshed.api.saisie_periode.confirmer_saisie", args_saisie()).then(() => {
				toast(__("Saisie confirmée"));
				load_data();
			});
		});
	}

	function demander_reouverture() {
		frappe.prompt(
			[{ fieldtype: "Small Text", fieldname: "motif", label: __("Motif de la demande"), reqd: 1 }],
			(v) => frappe.xcall("udshed.api.saisie_periode.demander_derogation", { ...args_saisie(), motif: v.motif }).then(() => {
				toast(__("Demande envoyée au doyen et au vice-doyen"));
				load_data();
			}),
			__("Demander une réouverture de la saisie"),
			__("Envoyer la demande")
		);
	}

	function render_info() {
		const ue = state.data.ue_info || {};
		const enseignant_names = (ue.enseignants || []).map((e) => e.full_name || e.name).filter(Boolean);
		const combinaison_labels = (((state.data.formule || {}).requises) || [])
			.map((c) => COMPOSANTE_COURT[c.trim()] || c.trim())
			.filter(Boolean);
		const initials = (name) =>
			name
				.trim()
				.split(/\s+/)
				.slice(0, 2)
				.map((w) => w.charAt(0).toUpperCase())
				.join("");
		const teacher_label = enseignant_names.length > 1 ? __("Enseignants") : __("Enseignant");
		const teacher_chips = enseignant_names
			.map(
				(n) =>
					'<span class="sn-teacher-chip">' +
					'<span class="sn-teacher-avatar">' +
					esc(initials(n)) +
					"</span>" +
					'<span class="sn-teacher-info">' +
					'<span class="sn-teacher-name">' +
					esc(n) +
					"</span>" +
					'<span class="sn-teacher-role">' +
					esc(teacher_label) +
					"</span>" +
					"</span>" +
					"</span>"
			)
			.join("");
		infoBar.html(
			'<div class="sn-info-left">' +
				'<div class="sn-ue-title">' +
				esc(ue.intitule || ue.name || "") +
				(ue.code ? ' <span class="sn-ue-code">' + esc(ue.code) + "</span>" : "") +
				'</div>' +
				'<div class="sn-ue-sub">' +
				(ue.semestre ? "Semestre " + esc(ue.semestre.replace("Semestre ", "")) + " · " : "") +
				(ue.credits ? '<span class="sn-credits">' + esc(ue.credits) + " crédits LMD</span> · " : "") +
				(combinaison_labels.length
					? '<span class="sn-chip">' +
						esc("Évaluations : " + combinaison_labels.join(" + ")) +
						"</span>"
					: "") +
				'</div>' +
				(enseignant_names.length
					? '<div class="sn-teachers"><span class="sn-teachers-label">' +
						esc(teacher_label) +
						"</span>" +
						teacher_chips +
						"</div>"
					: "") +
				'<div class="sn-ue-students">' +
				(state.data.students.length === 1 ? __("1 étudiant inscrit") : __("{0} étudiants inscrits", [state.data.students.length])) +
				"</div>" +
				"</div>"
		);
		update_formule_banner(state.data.formule);
	}

	function active_session_info() {
		if (!state.data || !state.data.sessions) return null;
		const mode = selected_mode();
		if (mode === "cc") return state.data.sessions.normale || null;
		if (mode === "rattrapage") return state.data.sessions.rattrapage || null;
		return state.data.sessions.normale || null;
	}

	function render_toolbar() {
		const mode = selected_mode();
		const is_rt = mode === "rattrapage";
		const is_cc = mode === "cc";
		const session = active_session_info();
		const modifiable = !(state.data && state.data.modifiable === false);
		const pdf_msg = is_rt ? null : formule_complete_msg();
		const pdf_disabled = is_rt ? false : !!pdf_msg;
		const planifie = !!session && session.planifie !== false;
		const non_planifie_attr = session && !planifie
			? ' disabled title="' + esc(__("L'examen n'est pas programmé dans le planning académique : la validation et la publication sont impossibles.")) + '"'
			: "";
		toolbar.html(
			'<button type="button" class="btn btn-primary btn-sm sn-btn sn-btn-save">' +
				(is_rt ? __("Enregistrer le rattrapage") : __("Enregistrer les évaluations")) +
				"</button>" +
				(!is_cc
					? '<button type="button" class="btn ' + (state.anonyme ? "btn-warning" : "btn-default") + ' btn-sm sn-btn sn-btn-anonyme">' +
						(state.anonyme ? "&#128065; " + __("Anonyme actif") : "&#128065; " + __("Mode anonyme")) +
						"</button>"
					: "") +
				(!is_cc
					? '<button type="button" class="btn btn-default btn-sm sn-btn sn-btn-feuille">' +
						"&#128196; " + __("Feuille de saisie") +
						"</button>"
					: "") +
				(is_cc && modifiable
					? '<button type="button" class="btn btn-default btn-sm sn-btn sn-btn-colonnes-cc">' + __("Colonnes CC") + "</button>"
					: "") +
				'<button type="button" class="btn btn-default btn-sm sn-btn sn-btn-modele">&#128229; ' + __("Modèle Excel") + "</button>" +
				(modifiable
					? '<button type="button" class="btn btn-default btn-sm sn-btn sn-btn-importer">&#128228; ' + __("Importer Excel") + "</button>"
					: "") +
				'<span class="sn-toolbar-sep"></span>' +
				'<button type="button" class="btn btn-default btn-sm sn-btn sn-btn-pdf" ' + (pdf_disabled ? "disabled title=\"" + esc(pdf_msg) + "\"" : "") + ">" +
					"&#128196; " + __("Télécharger PDF") +
					"</button>" +
				// Valider / Publier : réservé à qui peut modifier la Session Examen
				// (même règle que le contrôle serveur _verifier_droit_session).
				(!is_cc && frappe.model.can_write("Session Examen")
					? '<button type="button" class="btn btn-success btn-sm sn-btn sn-btn-valider"' + non_planifie_attr + ">" +
						__("Valider") +
						"</button>" +
						'<button type="button" class="btn btn-danger btn-sm sn-btn sn-btn-publier"' + non_planifie_attr + ">" +
						__("Publier") +
						"</button>"
					: '') +
				(pdf_disabled && pdf_msg ? '<span class="sn-pdf-msg">' + esc(pdf_msg) + "</span>" : "")
		);
	}

	// ------------------------------------------------------------------
	// anonymat des copies (fiches d'anonymat / de report)
	// ------------------------------------------------------------------
	function render_anonymat() {
		if (selected_mode() === "cc") {
			anonBar.toggle(false);
			return;
		}
		const session = active_session_info();
		anonBar.toggle(!!session && !!session.name);
		if (!session || !session.name) return;
		anonBar.html(
			'<div class="sn-anonbar-load">' + __("Chargement de l'état de l'anonymat...") + "</div>"
		);
		Udshed.Loading.call({
			method: API_ANON + "obtenir_etat_anonymat",
			loading_message: __("Chargement de l'état de l'anonymat..."),
			args: { session: session.name, teaching_unit: state.filters.cours || null },
			callback: (r) => render_anonymat_panel(r.message || {}),
			error: () => anonBar.toggle(false),
		});
	}

	function render_anonymat_panel(etat) {
		const copies = etat.copies || {};
		const ue = (state.data && state.data.ue_info) || {};
		const titre_ue = ue.intitule || state.filters.cours || "";
		const lock = etat.responsable
			? ""
			: '<span class="sn-anonbar-lock">&#128274; ' + __("Réservé au responsable des examens.") + "</span>";
		const actions = etat.responsable
			? '<span class="sn-anonbar-actions">' +
				'<button type="button" class="btn btn-default btn-sm sn-btn sn-anon-report">&#128196; ' + __("Fiche de report (PDF)") + "</button>" +
				"</span>"
			: '<a class="btn btn-default btn-sm sn-btn" href="/app/correction-copies">' + __("Corriger les copies") + "</a>";
		anonBar.html(
			'<div class="sn-anonbar-head">' +
				'<div class="sn-anonbar-left">' +
					'<span class="sn-anonbar-title">&#128451; ' + __("Anonymat des copies") + "</span>" +
					(titre_ue ? '<span class="sn-anonbar-sub">' + esc(titre_ue) + "</span>" : "") +
					lock +
				"</div>" +
				'<div class="sn-anonbar-stats">' +
					'<span class="sn-anonbar-stat sn-anonbar-stat-strong">' + __("Codes : {0}", [etat.codes != null ? etat.codes : 0]) + "</span>" +
				"</div>" +
				actions +
			"</div>"
		);
	}

	// ------------------------------------------------------------------
	// tableau évaluations : Contrôle continu (CC) ou Examen normal (EXAM)
	// ------------------------------------------------------------------
	function render_ev(mode) {
		const is_cc = mode === "cc";
		// Le CC reste toujours nominatif : le mode anonyme ne vaut que pour l'examen.
		const anon = !is_cc && state.anonyme;
		const fields = mode_fields(mode);
		const modifiable = !(state.data && state.data.modifiable === false);
		const plusieurs_cc = is_cc && fields.filter((e) => e.type === "cc").length > 1;
		const headers =
			"<th>" + __("N°") + "</th>" +
			"<th>" + __(anon ? "Code" : "Matricule") + "</th>" +
			"<th>" + __(anon ? "Étudiant (anonyme)" : "Nom et Prénoms") + "</th>" +
			fields.map((e) => '<th class="sn-ev-head" title="' + esc(e.coefficient != null ? __("Coefficient {0}", [e.coefficient]) : "") + '">' + esc(e.label) + "</th>").join("") +
			(plusieurs_cc ? "<th>" + __("Moy. CC") + "</th>" : "") +
			"<th>" + __("MOY (%)") + "</th><th>" + __("GRD") + "</th><th>" + __("PTS") + "</th>";

		const body = (state.data.lignes || [])
			.map((ligne, idx) => {
				const row = state.cur[ligne.student] || {};
				const inputs = fields
					.map((e) => {
						const verrou = ligne.verrouillee
							? __("Note validée : modification par demande de correction.")
							: e.field === "examen" && ligne.examen_leve
							? __("Note issue des copies anonymes : modification par demande de correction.")
							: "";
						const v = row[e.field] || "";
						return (
							'<td class="sn-num"><input type="text" inputmode="decimal" autocomplete="off" class="sn-note sn-ev-note' +
							(val_invalide(v) ? " sn-invalide" : "") + '" data-student="' + esc(ligne.student) +
							'" data-field="' + esc(e.field) + '" value="' + esc(v) + '" placeholder="—"' +
							(verrou ? ' disabled title="' + esc(verrou) + '"' : "") + (!modifiable ? " disabled" : "") + "></td>"
						);
					})
					.join("");
				const moy_cc = plusieurs_cc
					? '<td class="sn-num" data-pv-student="' + esc(ligne.student) + '" data-pv="note_cc_moyenne" data-pv-saved="' +
						esc(fmt_num(ligne.cc)) + '">' + fmt_num(preview_val(ligne.student, "note_cc_moyenne", ligne.cc)) + "</td>"
					: "";
				const resultat = ligne.complete ? fmt_pct(ligne.note_pct) : attente_html(ligne.manquantes);
				return (
					"<tr" + (ligne.verrouillee ? ' class="sn-verrou"' : "") + ">" +
					'<td class="sn-num">' + (idx + 1) + (ligne.verrouillee ? ' <span title="' + esc(__("Note validée")) + '">&#128274;</span>' : "") + "</td>" +
					'<td class="sn-mono">' + esc(anon ? ligne.code_anonyme : ligne.matricule) + "</td>" +
					"<td" + (anon ? ' class="sn-anon"' : "") + ">" + esc(anon ? "Anonyme" : lbl_nom(ligne)) + "</td>" +
					inputs + moy_cc +
					'<td class="sn-num sn-strong" data-pv-student="' + esc(ligne.student) + '" data-pv="note_pct" data-pv-saved="' +
					esc(resultat) + '">' + resultat + "</td>" +
					'<td data-pv-student="' + esc(ligne.student) + '" data-pv="grade" data-pv-saved="' + esc(ligne.grade || "") + '">' +
					esc(ligne.grade || "—") + "</td>" +
					'<td class="sn-num" data-pv-student="' + esc(ligne.student) + '" data-pv="point" data-pv-saved="' +
					esc(ligne.complete ? fmt_num(ligne.point) : "") + '">' + (ligne.complete ? fmt_num(ligne.point) : "—") + "</td>" +
					"</tr>"
				);
			})
			.join("");

		const nb_cols = (headers.match(/<th(?:\s|>)/g) || []).length;
		const aide = '<div class="sn-aide">' + esc(__("Saisissez une note sur 20, ou « ABS » pour un absent (compté 0). Une note reste « en attente » tant qu'une évaluation prévue manque.")) + "</div>";
		tableWrap.html(
			aide + '<table class="sn-table"><thead><tr>' +
				headers +
				"</tr></thead><tbody>" +
				(body || '<tr><td colspan="' + nb_cols + '" class="sn-norows">' + __("Aucun étudiant inscrit à ce cours dans ce contexte académique.") + "</td></tr>") +
				"</tbody></table>"
		);
		Object.keys(state.preview).forEach(update_preview_cells);
		bind_table_events();
	}

	// ------------------------------------------------------------------
	// tableau rattrapage : seuls les étudiants admissibles sont saisissables
	// ------------------------------------------------------------------
	function render_rattrapage() {
		const anon = state.anonyme;
		const modifiable = !(state.data && state.data.modifiable === false);
		const headers = [__(anon ? "Code" : "Matricule"), __(anon ? "Étudiant (anonyme)" : "Étudiant"), __("Moy. CC"), __("Session examen"), __("Session rattrapage"), __("Note retenue"), __("Note finale"), __("%"), __("Grade"), __("Points")];
		const headerHtml = headers.map((h) => "<th>" + esc(h) + "</th>").join("");
		const lignes = state.data.lignes || [];
		const nb_admissibles = lignes.filter((l) => (l.rattrapage || {}).eligible !== false).length;

		const body = lignes
			.map((ligne) => {
				const rt = ligne.rattrapage || {};
				const non_concerne = rt.eligible === false;
				const v = state.rt_cur[ligne.student] || "";
				const verrou = non_concerne
					? __("Non concerné : matière ou unité validée en session normale.")
					: rt.verrouillee
					? __("Note validée : modification par demande de correction.")
					: rt.leve
					? __("Note issue des copies anonymes : modification par demande de correction.")
					: "";
				const saisi = rt.valeur !== null && rt.valeur !== undefined;
				const resultat = rt.complete ? fmt_pct(rt.note_pct) : (non_concerne || !saisi ? "—" : attente_html(rt.manquantes));
				return (
					"<tr" + (non_concerne ? ' class="sn-non-concerne"' : "") + ">" +
					'<td class="sn-mono">' + esc(anon ? ligne.code_anonyme_rattrapage : ligne.matricule) + "</td>" +
					"<td" + (anon ? ' class="sn-anon"' : "") + ">" + esc(anon ? "Anonyme" : lbl_nom(ligne)) +
					(non_concerne ? ' <small class="text-muted">— ' + esc(__("non concerné")) + "</small>" : "") + "</td>" +
					'<td class="sn-num">' + fmt_num(rt.note_cc_moyenne != null ? rt.note_cc_moyenne : ligne.cc) + "</td>" +
					'<td class="sn-num">' + fmt_num(rt.note_examen != null ? rt.note_examen : ligne.examen) + "</td>" +
					'<td class="sn-num"><input type="text" inputmode="decimal" autocomplete="off" class="sn-note sn-rt-note' +
					(val_invalide(v) ? " sn-invalide" : "") + '" data-student="' + esc(ligne.student) + '" value="' + esc(v) + '" placeholder="—"' +
					(verrou ? ' disabled title="' + esc(verrou) + '"' : "") + (!modifiable ? " disabled" : "") + "></td>" +
					'<td class="sn-num sn-strong" data-pv-student="' + esc(ligne.student) + '" data-pv="note_examen_active" data-pv-saved="' +
					esc(fmt_num(rt.note_examen_active)) + '">' + fmt_num(preview_val(ligne.student, "note_examen_active", rt.note_examen_active)) + "</td>" +
					'<td class="sn-num sn-strong" data-pv-student="' + esc(ligne.student) + '" data-pv="note_finale" data-pv-saved="' +
					esc(fmt_num(rt.note_finale)) + '">' + fmt_num(rt.note_finale) + "</td>" +
					'<td class="sn-num sn-strong" data-pv-student="' + esc(ligne.student) + '" data-pv="note_pct" data-pv-saved="' +
					esc(resultat) + '">' + resultat + "</td>" +
					'<td data-pv-student="' + esc(ligne.student) + '" data-pv="grade" data-pv-saved="' + esc(rt.grade || "") + '">' + esc(rt.grade || "—") + "</td>" +
					'<td class="sn-num" data-pv-student="' + esc(ligne.student) + '" data-pv="point" data-pv-saved="' +
					esc(rt.complete ? fmt_num(rt.point) : "") + '">' + (rt.complete ? fmt_num(rt.point) : "—") + "</td>" +
					"</tr>"
				);
			})
			.join("");

		tableWrap.html(
			'<div class="sn-aide">' + esc(__("{0} étudiant(s) concerné(s) par le rattrapage (matière non validée dans une unité non validée). Saisissez la note sur 20 ou « ABS ».", [nb_admissibles])) + "</div>" +
			'<table class="sn-table"><thead><tr>' +
				headerHtml +
				"</tr></thead><tbody>" +
				(body || '<tr><td colspan="' + headers.length + '" class="sn-norows">' + __("Aucun étudiant inscrit à ce cours dans ce contexte académique.") + "</td></tr>") +
				"</tbody></table>"
		);
		Object.keys(state.preview).forEach(update_preview_cells);
		bind_table_events();
	}

	function fmt_num(v) {
		if (v === null || v === undefined || v === "") return "—";
		return String(Number(v));
	}

	function fmt_pct(v) {
		if (v === null || v === undefined || v === "") return "—";
		return String(Number(v)) + " %";
	}

	function lbl_nom(ligne) {
		return (ligne && ligne.nom && ligne.nom.trim() ? ligne.nom + " " : "") + (ligne ? ligne.prenom || "" : "");
	}

	function bind_table_events() {
		tableWrap.off("input", ".sn-note");
		tableWrap.on("input", ".sn-note", (e) => {
			const input = $(e.currentTarget);
			const student = input.data("student");
			const value = input.val();
			input.toggleClass("sn-invalide", val_invalide(value));
			if (input.hasClass("sn-ev-note")) {
				const field = input.data("field");
				if (!state.cur[student]) state.cur[student] = {};
				state.cur[student][field] = value;
			} else if (input.hasClass("sn-rt-note")) {
				state.rt_cur[student] = value;
			}
			ecrire_secours();
			schedule_preview(student);
			schedule_autosave();
		});
		tableWrap.off("blur", ".sn-note");
		tableWrap.on("blur", ".sn-note", () => {
			flush_autosave();
		});
		// Entrée : case suivante (saisie rapide au clavier).
		tableWrap.off("keydown", ".sn-note");
		tableWrap.on("keydown", ".sn-note", function (e) {
			if (e.key !== "Enter") return;
			e.preventDefault();
			const champs = tableWrap.find(".sn-note:not([disabled])");
			champs.eq(champs.index(this) + 1).focus().select();
		});
	}

	// ------------------------------------------------------------------
	// saving
	// ------------------------------------------------------------------
	// Lignes à envoyer : uniquement les étudiants modifiés, colonnes de l'évaluation affichée.
	function lignes_a_envoyer(is_rt, avec_invalides) {
		const students = (state.data && state.data.students) || [];
		const rows = [];
		const invalides = [];
		const lignes = {};
		(state.data.lignes || []).forEach((l) => (lignes[l.student] = l));
		if (is_rt) {
			students.forEach((s) => {
				const brut = state.rt_cur[s.student];
				const v = to_val(brut);
				if (v === state.rt_snap[s.student]) return;
				if (val_invalide(brut)) {
					invalides.push(esc(s.matricule) + " : " + esc(brut));
					return;
				}
				const ligne = lignes[s.student] || {};
				rows.push({ student: s.student, note_examen_rattrapage: v, code_anonyme: ligne.code_anonyme_rattrapage || "" });
			});
			return avec_invalides ? { rows, invalides } : rows;
		}
		const mode = (state.data_ctx && state.data_ctx.mode) || selected_mode();
		const fields = mode_fields(mode);
		students.forEach((s) => {
			if (!row_changed(s.student)) return;
			const row = state.cur[s.student] || {};
			const valeurs = {};
			let ok = true;
			fields.forEach((e) => {
				if (val_invalide(row[e.field])) {
					ok = false;
					invalides.push(esc(s.matricule) + " — " + esc(e.label) + " : " + esc(row[e.field]));
				}
				valeurs[e.field] = to_val(row[e.field]);
			});
			if (!ok) return;
			const entry = { student: s.student, valeurs };
			if (mode !== "cc") entry.code_anonyme = (lignes[s.student] || {}).code_anonyme || "";
			rows.push(entry);
		});
		return avec_invalides ? { rows, invalides } : rows;
	}

	function save_evaluations() {
		if (!state.data || state.busy) return;
		const { rows, invalides } = lignes_a_envoyer(false, true);
		if (invalides.length) {
			msg_error(__("Notes invalides (un nombre entre 0 et 20, ou ABS) :") + "<ul><li>" + invalides.slice(0, 10).join("</li><li>") + "</li></ul>");
			return;
		}
		if (!rows.length) {
			toast(__("Aucune évaluation à enregistrer."), "blue");
			return;
		}
		do_save("enregistrer_evaluations", rows, { type_dexamen: selected_mode() === "cc" ? "CC" : "Examen" });
	}

	function save_rattrapage() {
		if (!state.data || state.busy) return;
		const { rows, invalides } = lignes_a_envoyer(true, true);
		if (invalides.length) {
			msg_error(__("Notes de rattrapage invalides (un nombre entre 0 et 20, ou ABS) : ") + invalides.join(" ; "));
			return;
		}
		if (!rows.length) {
			toast(__("Aucune note de rattrapage à enregistrer."), "blue");
			return;
		}
		do_save("enregistrer_rattrapage", rows, {});
	}

	function schedule_autosave() {
		clearTimeout(autosave_timer);
		const periode = etat_saisie();
		if (periode && !periode.ouverte) return;  // saisie fermée : pas d'enregistrement automatique
		if (state.busy || autosave_running || !state.data || !state.data_ctx) return;
		autosave_timer = setTimeout(run_autosave, AUTOSAVE_DELAY);
	}

	function flush_autosave() {
		clearTimeout(autosave_timer);
		run_autosave();
	}

	function pending_autosave_rows(is_rt) {
		return state.data ? lignes_a_envoyer(is_rt, false) : [];
	}

	function args_contexte(rows, extra) {
		const ctx = state.data_ctx || {};
		return Object.assign({
			academic_year: ctx.academic_year,
			filiere: ctx.filiere,
			niveau: ctx.niveau,
			semestre: ctx.semestre,
			teaching_unit: ctx.teaching_unit,
			// La session affichée : l'enregistrement va exactement là où l'écran montre les notes.
			session_examen: ctx.session_examen || null,
			rows,
		}, extra || {});
	}

	function run_autosave() {
		if (state.busy || autosave_running || !state.data || !state.data_ctx) return;
		const periode = etat_saisie();
		if (periode && !periode.ouverte) return;
		if (state.data.modifiable === false) return;
		const is_rt = state.data_ctx.mode === "rattrapage";
		const rows = pending_autosave_rows(is_rt);
		if (!rows.length) return;
		autosave_running = true;
		const cle = cle_secours();
		const data = state.data;
		page.set_indicator(__("Enregistrement auto..."), "orange");
		const extra = is_rt ? {} : { type_dexamen: state.data_ctx.mode === "cc" ? "CC" : "Examen" };
		frappe.call({
			method: API + (is_rt ? "enregistrer_rattrapage" : "enregistrer_evaluations"),
			args: args_contexte(rows, extra),
			callback: () => {
				autosave_running = false;
				page.set_indicator(__("Enregistré"), "green");
				if (state.data !== data) return;  // contexte changé entre-temps : rien à mettre à jour
				rows.forEach((row) => {
					if (is_rt) {
						state.rt_snap[row.student] = row.note_examen_rattrapage;
					} else {
						Object.keys(row.valeurs).forEach((f) => (state.snap[row.student][f] = row.valeurs[f]));
					}
				});
				ecrire_secours();
				rafraichir_classes_bientot();
				if (pending_autosave_rows(is_rt).length) schedule_autosave();
			},
			error: (r) => {
				autosave_running = false;
				// Raison visible ; les notes restent à l'écran et dans la copie de secours du navigateur.
				const raison = frappe.utils.strip_html(error_message(r && r.responseJSON ? r.responseJSON : r) || "");
				page.set_indicator(__("Non enregistré : {0}", [raison.slice(0, 80)]), "red");
				if (cle) ecrire_secours();
			},
		});
	}

	function do_save(method, rows, extra) {
		state.busy = true;
		set_busy(true);
		frappe.call({
			method: API + method,
			args: args_contexte(rows, extra),
			freeze: true,
			freeze_message: __("Enregistrement des notes..."),
			callback: (r) => {
				state.busy = false;
				set_busy(false);
				const n = r.message && r.message.saved != null ? r.message.saved : rows.length;
				try { localStorage.removeItem(cle_secours()); } catch (e) { /* ignore */ }
				toast(__("{0} note(s) enregistrée(s).", [n]), "green");
				load_data();
			},
			error: (e) => {
				state.busy = false;
				set_busy(false);
				msg_error(error_message(e));
			},
		});
	}

	function set_busy(busy) {
		toolbar.find(".sn-btn").prop("disabled", busy);
	}

	// ------------------------------------------------------------------
	// export (Excel / PDF)
	// ------------------------------------------------------------------
	function export_feuille() {
		if (!state.filters.cours) return;
		api_download(API + "export_modele_pdf", {
			type_dexamen: active_type(),
			academic_year: state.filters.academic_year,
			filiere: state.filters.filiere,
			niveau: state.filters.niveau,
			semestre: state.filters.semestre,
			teaching_unit: state.filters.cours,
			session_examen: session_cible(),
			anonyme: state.anonyme ? 1 : 0,
		});
	}

	function export_cc() {
		if (!state.filters.cours) return;
		api_download(API + "export_notes", {
			type_dexamen: "CC",
			academic_year: state.filters.academic_year,
			filiere: state.filters.filiere,
			niveau: state.filters.niveau,
			semestre: state.filters.semestre,
			teaching_unit: state.filters.cours,
			session_examen: session_cible(),
			anonyme: state.anonyme ? 1 : 0,
		});
	}

	// Modèle Excel pré-rempli (étudiants de la classe, colonnes de l'évaluation, notes déjà saisies).
	function export_modele() {
		if (!state.data_ctx) return;
		api_download(API + "modele_saisie", Object.assign({}, state.data_ctx, { type_dexamen: active_type(), mode: undefined }));
	}

	function importer_excel() {
		if (!state.data_ctx) return;
		flush_autosave();
		new frappe.ui.FileUploader({
			allow_multiple: false,
			restrictions: { allowed_file_types: [".xlsx"] },
			on_success: (file) => {
				frappe.call({
					method: API + "importer_saisie",
					args: Object.assign({}, state.data_ctx, { mode: undefined, type_dexamen: active_type(), file_url: file.file_url }),
					freeze: true,
					freeze_message: __("Import des notes..."),
					callback: (r) => {
						const m = r.message || {};
						frappe.msgprint({
							title: __("Import des notes"),
							indicator: (m.ignores || []).length ? "orange" : "green",
							message: __("{0} ligne(s) enregistrée(s).", [m.saved || 0]) +
								((m.ignores || []).length ? "<br>" + __("Lignes ignorées :") + "<ul><li>" + m.ignores.slice(0, 15).map(esc).join("</li><li>") + "</li></ul>" : ""),
						});
						load_data();
					},
					error: (e) => msg_error(error_message(e)),
				});
			},
		});
	}

	// Colonnes de contrôle continu de la matière (CC1, CC2… et coefficients).
	function regler_colonnes_cc() {
		const actuelles = mode_fields("cc").filter((c) => c.type === "cc");
		const methode = (state.data.methode_cc || {}).methode || "";
		const d = new frappe.ui.Dialog({
			title: __("Colonnes de contrôle continu"),
			fields: [
				{
					fieldtype: "HTML",
					options: '<p class="text-muted small">' + esc(__("Méthode de calcul de la moyenne CC : {0} (Paramètres, ou formule du cycle si elle en fixe une). Le coefficient ne compte que pour la moyenne pondérée. Renommer une colonne garde ses notes.", [methode])) + "</p>",
				},
				{
					fieldname: "colonnes", fieldtype: "Table", label: __("Colonnes"), cannot_add_rows: false, in_place_edit: true,
					data: actuelles.map((c) => ({ libelle: c.label, coefficient: c.coefficient != null ? c.coefficient : 1, ancien_libelle: c.label })),
					fields: [
						{ fieldname: "libelle", fieldtype: "Data", label: __("Libellé"), in_list_view: 1, reqd: 1 },
						{ fieldname: "coefficient", fieldtype: "Float", label: __("Coefficient"), in_list_view: 1, default: 1 },
						{ fieldname: "ancien_libelle", fieldtype: "Data", label: __("Ancien libellé"), hidden: 1 },
					],
				},
			],
			primary_action_label: __("Enregistrer"),
			primary_action: (v) => {
				frappe.call({
					method: API + "definir_colonnes_cc",
					args: { teaching_unit: state.data_ctx.teaching_unit, colonnes: v.colonnes || [] },
					freeze: true,
					callback: () => {
						d.hide();
						toast(__("Colonnes CC enregistrées."));
						load_data();
					},
				});
			},
		});
		d.show();
	}

	// ------------------------------------------------------------------
	// toolbar events
	// ------------------------------------------------------------------
	toolbar.on("click", ".sn-btn-save", () => {
		if (is_rattrapage_view()) save_rattrapage();
		else save_evaluations();
	});
	toolbar.on("click", ".sn-btn-anonyme", () => {
		state.anonyme = !state.anonyme;
		render();
		toast(
			state.anonyme
				? __("Mode anonyme activé : les identités des étudiants sont masquées (uniquement pour la saisie et l'export).")
				: __("Mode nominatif réactivé."),
			state.anonyme ? "orange" : "green"
		);
	});
	toolbar.on("click", ".sn-btn-feuille", export_feuille);
	toolbar.on("click", ".sn-btn-modele", export_modele);
	toolbar.on("click", ".sn-btn-importer", importer_excel);
	toolbar.on("click", ".sn-btn-colonnes-cc", regler_colonnes_cc);
	toolbar.on("click", ".sn-btn-exportcc", export_cc);
	toolbar.on("click", ".sn-btn-pdf", () => {
		if (!state.filters.cours) return;
		const msg = formule_complete_msg();
		if (msg) {
			msg_error(msg);
			return;
		}
		const non_enregistre =
			(state.data.lignes || []).some((ligne) => row_changed(ligne.student)) ||
			(state.data.students || []).some(
				(s) => to_num(state.rt_cur[s.student]) !== state.rt_snap[s.student]
			);
		if (non_enregistre) {
			msg_error(
				__(
					"Des notes saisies ne sont pas encore enregistrées. Cliquez d'abord sur « Enregistrer les évaluations » ou « Enregistrer le rattrapage » avant de télécharger le PDF."
				)
			);
			return;
		}
		api_download(API + (selected_mode() === "cc" ? "generer_pdf_cc" : "generer_pdf"), {
			academic_year: state.filters.academic_year,
			filiere: state.filters.filiere,
			niveau: state.filters.niveau,
			semestre: state.filters.semestre,
			teaching_unit: state.filters.cours,
			session_examen: session_cible(),
		});
	});
	toolbar.on("click", ".sn-btn-valider", () => {
		const session = active_session_info();
		if (!session || !session.name) return;
		// Aperçu des notes non saisies, puis confirmation (Udshed.Notes, public/js/udshed/notes.js).
		const valider = () => Udshed.Notes.valider(session.name, () => load_data());
		if (window.Udshed && Udshed.Notes) valider();
		else frappe.require("/assets/udshed/js/udshed/notes.js", valider);
	});
	toolbar.on("click", ".sn-btn-publier", () => {
		const session = active_session_info();
		if (!session || !session.name) return;
		frappe.confirm(
			__("Publier les résultats de cette session ? Toutes les notes doivent être validées. Les notes resteront modifiables après publication en cas de requête ou de correction."),
			() => {
				frappe.call({
					method: API + "publier_session",
					args: { session: session.name },
					freeze: true,
					freeze_message: __("Publication des résultats..."),
					callback: (r) => {
						toast(__("Session publiée."), "green");
						load_data();
					},
					error: (e) => msg_error(error_message(e)),
				});
			}
		);
	});

	// ------------------------------------------------------------------
	// anonymat des copies : actions du panneau
	// ------------------------------------------------------------------
	anonBar.on("click", ".sn-anon-report", () => {
		if (!state.filters.cours) return;
		api_download(API + "download_fiche_report_pdf", {
			academic_year: state.filters.academic_year,
			filiere: state.filters.filiere,
			niveau: state.filters.niveau,
			semestre: state.filters.semestre,
			teaching_unit: state.filters.cours,
			type_dexamen: is_rattrapage_view() ? TYPE_RATTRAPAGE_EVAL : TYPE_EXAMEN_EVAL,
			session_examen: session_cible(),
		});
	});

	// ------------------------------------------------------------------
	// boot
	// ------------------------------------------------------------------
	render();
	load_context();
};

const STYLES =
	".sn-page{max-width:1200px;margin:0 auto;padding:0 4px 40px;}" +
	".sn-banner{background:#fef1ec;border:1px solid #ffc5ad;color:#b42318;border-radius:8px;padding:10px 14px;margin:12px 0;font-size:13px;}" +
	".sn-info{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap;background:#fff;border:1px solid #e2e6f0;border-radius:8px;padding:12px 16px;margin:12px 0 0;}" +
	".sn-ue-title{font-size:15px;font-weight:600;color:#1d273b;}" +
	".sn-ue-code{display:inline-block;background:#e8ecf5;color:#4858b4;border-radius:4px;padding:1px 7px;font-size:11px;font-weight:600;margin-left:6px;}" +
	".sn-ue-sub{font-size:12px;color:#687178;margin-top:3px;}" +
	".sn-ue-students{font-size:12px;font-weight:600;color:#4858b4;margin-top:6px;}" +
	".sn-info-right{display:flex;gap:14px;flex-wrap:wrap;}" +
	".sn-session{font-size:12px;color:#1d273b;background:#f7f9fc;border:1px solid #e2e6f0;border-radius:6px;padding:4px 9px;display:inline-flex;align-items:center;gap:6px;}" +
	".sn-dot{display:inline-block;width:8px;height:8px;border-radius:50%;}" +
	".sn-dot.gray{background:#a9b2c1;}.sn-dot.green{background:#4caf50;}.sn-dot.blue{background:#4858b4;}.sn-dot.orange{background:#f59e0b;}" +
	".sn-toolbar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:14px 0 10px;}" +
	".sn-btn{display:inline-flex;align-items:center;gap:5px;}" +
	".sn-toolbar-hint{font-size:12px;color:#8a93a3;margin-left:8px;}" +
	".sn-toolbar-sep{display:inline-block;width:1px;height:22px;background:#e2e6f0;margin:0 6px;}" +
	".sn-formule-bar{margin:10px 0 0;}" +
	".sn-table-wrap{overflow-x:auto;background:#fff;border:1px solid #e2e6f0;border-radius:8px;}" +
	".sn-table{width:100%;border-collapse:collapse;font-size:13px;min-width:820px;}" +
	".sn-table th{background:#f7f9fc;color:#475069;font-weight:600;font-size:12px;padding:9px 10px;border-bottom:1px solid #e2e6f0;text-align:left;white-space:nowrap;position:sticky;top:0;}" +
	".sn-table td{padding:6px 10px;border-bottom:1px solid #eef1f7;vertical-align:middle;}" +
	".sn-table tr:nth-child(even) td{background:#fafbfd;}" +
	".sn-table tr:hover td{background:#f2f6ff;}" +
	".sn-mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px;color:#687178;white-space:nowrap;}" +
	".sn-anonbar{margin:10px 0 0;background:#fff;border:1px solid #e2e6f0;border-radius:8px;padding:10px 14px;}" +
	".sn-anonbar-head{display:flex;align-items:center;gap:12px;flex-wrap:wrap;}" +
	".sn-anonbar-left{display:flex;align-items:center;gap:10px;flex-wrap:wrap;min-width:0;}" +
	".sn-anonbar-title{font-size:13px;font-weight:700;color:#1d273b;white-space:nowrap;}" +
	".sn-anonbar-sub{font-size:12px;color:#687178;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:340px;}" +
	".sn-anonbar-lock{font-size:11px;color:#8a93a3;}" +
	".sn-anonbar-stats{display:flex;align-items:center;gap:12px;flex-wrap:wrap;background:#f7f9fc;border:1px solid #eef1f7;border-radius:6px;padding:3px 10px;}" +
	".sn-anonbar-stat{font-size:11px;color:#687178;white-space:nowrap;}" +
	".sn-anonbar-stat-strong{font-weight:600;color:#3a478e;}" +
	".sn-anonbar-actions{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-left:auto;}" +
	".sn-anonbar-load{font-size:12px;color:#8a93a3;padding:4px 0;}" +
	".sn-anon{color:#8a93a3;font-style:italic;}" +
	".sn-toolbar .sn-btn-anonyme{white-space:nowrap;}" +
	".sn-num{text-align:right;}" +
	".sn-num input{text-align:right;}" +
	".sn-credits{color:#4858b4;font-weight:600;}" +
	".sn-strong{font-weight:600;color:#1d273b;}" +
	".sn-note{width:72px;height:30px;border:1px solid #d1d6e4;border-radius:6px;padding:2px 6px;font-size:13px;color:#1d273b;}" +
	".sn-note:focus{outline:none;border-color:#4858b4;box-shadow:0 0 0 2px rgba(72,88,180,0.15);}" +
	".sn-ev-head{min-width:84px;text-align:center !important;}" +
	".sn-ue-formule{font-size:12px;color:#475069;display:flex;align-items:center;gap:6px;flex-wrap:wrap;}" +
	".sn-formule-label{font-weight:600;color:#1d273b;}" +
	".sn-chip{display:inline-flex;align-items:center;gap:4px;background:#eef1f8;border:1px solid #dfe4f2;border-radius:10px;padding:1px 9px;color:#3a478e;}" +
	".sn-teachers{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-top:8px;padding-top:8px;border-top:1px dashed #e2e6f0;}" +
	".sn-teachers-label{font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.6px;color:#8a93a3;white-space:nowrap;}" +
	".sn-teacher-chip{display:inline-flex;align-items:center;gap:8px;background:#f7f9fc;border:1px solid #e2e6f0;border-radius:22px;padding:3px 14px 3px 4px;transition:border-color .15s ease,box-shadow .15s ease;}" +
	".sn-teacher-chip:hover{border-color:#c3cbec;box-shadow:0 1px 4px rgba(72,88,180,.12);}" +
	".sn-teacher-avatar{width:26px;height:26px;border-radius:50%;background:linear-gradient(135deg,#4858b4,#7386e8);color:#fff;font-size:10px;font-weight:700;letter-spacing:.5px;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;text-transform:uppercase;}" +
	".sn-teacher-info{display:inline-flex;flex-direction:column;line-height:1.25;}" +
	".sn-teacher-name{font-size:12px;font-weight:600;color:#1d273b;white-space:nowrap;}" +
	".sn-teacher-role{font-size:10px;color:#8a93a3;}" +
	".sn-formule-warn{color:#b42318;font-weight:600;}" +
	".sn-pdf-msg{font-size:11px;color:#8a93a3;}" +
	".sn-btn-pdf[disabled]{opacity:.55;cursor:not-allowed;}" +
	".sn-norows{padding:26px !important;text-align:center;color:#8a93a3;}" +
	".sn-empty{text-align:center;padding:70px 20px;color:#8a93a3;}" +
	".sn-empty-icon{font-size:34px;margin-bottom:10px;}" +
	".sn-empty-title{font-size:16px;font-weight:600;color:#475069;margin-bottom:6px;}" +
	".sn-empty-sub{font-size:13px;max-width:520px;margin:0 auto;line-height:1.5;}" +
	".sn-aide{font-size:12px;color:#687178;padding:8px 12px;border-bottom:1px solid #eef1f7;}" +
	".sn-attente{color:#b26b00;font-weight:500;white-space:nowrap;}.sn-attente small{color:#8a93a3;font-weight:400;}" +
	".sn-note.sn-invalide{border-color:#e03636;background:#fff5f5;}" +
	".sn-note[disabled]{background:#f4f5f7;color:#687178;cursor:not-allowed;}" +
	".sn-non-concerne td{color:#a0a6b1;}" +
	".sn-verrou td{background:#fbfbf6;}" +
	"";