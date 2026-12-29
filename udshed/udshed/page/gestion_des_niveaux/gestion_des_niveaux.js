// Styles : public/css/udshed_desk.bundle.css (app_include_css, limité à cette route).
frappe.pages["gestion-des-niveaux"].on_page_load = function (wrapper) {
	let page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Gestion des Niveaux"),
		single_column: false,
	});

	let all_data = [];
	let filtered_data = [];
	let selected_filiere = null;
	let selected_level = null;
	let search_term = "";
	let active_cycle_filters = [];
	let expanded_cycle = null;
	let selected_cycle_level = null;
	let collapsed_main_cycles = {};
	let cycle_levels_map = {};
	let cycle_map = {};
	let cycle_options = [];
	// Séances hors du planning horaire de leur niveau : { niveau: {a_venir, passees, calendrier} }.
	let hors_planning = {};

	page.body.html(`
		<div class="gn-layout">
			<div class="gn-mobile-overlay" id="gn-mobile-overlay"></div>
			<div class="gn-topbar" id="gn-topbar"></div>
			<div class="gn-content">
				<div class="gn-sidebar" id="gn-sidebar"></div>
				<div class="gn-main" id="gn-main"></div>
				<div class="gn-actions-panel" id="gn-actions-panel"></div>
			</div>
		</div>
	`);

	setup_top_bar();
	load_data();

	// Hauteur réelle disponible : du haut de la mise en page au bas de la fenêtre (barre Frappe et titre de
	// hauteur variable). Les trois colonnes défilent ensuite chacune séparément.
	function ajuster_hauteur() {
		const el = wrapper.querySelector(".gn-layout");
		if (!el || !el.offsetParent) return;
		const haut = el.getBoundingClientRect().top + window.scrollY;
		el.style.setProperty("--gn-hauteur", `${Math.max(420, Math.floor(window.innerHeight - haut))}px`);
	}
	ajuster_hauteur();
	requestAnimationFrame(ajuster_hauteur);
	$(window).off("resize.gn").on("resize.gn", frappe.utils.debounce(ajuster_hauteur, 100));
	wrapper.gn_ajuster_hauteur = ajuster_hauteur;

	$(document).click(function () {
		$(".gn-cycle-dropdown").removeClass("gn-cycle-open");
		expanded_cycle = null;
	});

	// ── Mobile overlay ──
	$("#gn-mobile-overlay").click(function () {
		close_sidebar();
		close_panel();
	});

	function close_sidebar() {
		$(".gn-sidebar").removeClass("gn-sidebar-open");
		$("#gn-mobile-overlay").removeClass("active");
	}

	function close_panel() {
		$(".gn-actions-panel").removeClass("gn-panel-open");
		$("#gn-mobile-overlay").removeClass("active");
	}

	function open_panel() {
		$(".gn-actions-panel").addClass("gn-panel-open");
		if ($(window).width() <= 992) {
			$("#gn-mobile-overlay").addClass("active");
		}
	}

	// ── Top bar ──
	function setup_top_bar() {
		let $bar = $(`
			<div class="gn-topbar-inner">
				<button class="gn-mobile-toggle" id="gn-sb-toggle" title="${__("Afficher l'arborescence")}">
					<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
						<path d="M3 12h18M3 6h18M3 18h18"/>
					</svg>
				</button>
				<div class="gn-search-wrapper">
					<svg class="gn-search-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
						<circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/>
					</svg>
					<input type="text" class="gn-search-input" placeholder="${__("Rechercher une faculté, filière ou niveau…")}" />
				</div>
				<div class="gn-cycle-filters" id="gn-cycle-filters"></div>
				<button class="gn-mobile-toggle" id="gn-ap-toggle" title="${__("Actions rapides")}">
					<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
						<path d="M12 5v14M5 12h14"/>
					</svg>
				</button>
			</div>
		`);
		$("#gn-topbar").html($bar);

		// Mobile sidebar toggle
		$("#gn-sb-toggle").click(function (e) {
			e.stopPropagation();
			let $sb = $(".gn-sidebar");
			if ($sb.hasClass("gn-sidebar-open")) {
				close_sidebar();
			} else {
				close_panel();
				$sb.addClass("gn-sidebar-open");
				$("#gn-mobile-overlay").addClass("active");
			}
		});

		// Mobile panel toggle
		$("#gn-ap-toggle").click(function (e) {
			e.stopPropagation();
			let $ap = $(".gn-actions-panel");
			if ($ap.hasClass("gn-panel-open")) {
				close_panel();
			} else {
				close_sidebar();
				open_panel();
			}
		});

		$bar.find(".gn-search-input").on("input", function () {
			search_term = $(this).val().toLowerCase().trim();
			selected_cycle_level = null;
			apply_filters();
		});

		render_cycle_filters();

		// Cycle options are empty when the top bar is first built (before data loads),
		// so re-render the filters whenever the data mapping is recomputed.
		$(document).on("gn:cycle-maps-updated", function () {
			render_cycle_filters();
		});

		let $cf = $bar.find("#gn-cycle-filters");
		$cf.on("click", ".gn-cycle-tag", function (e) {
			e.stopPropagation();
			let c = $(this).data("cycle");
			let $dd = $(this).closest(".gn-cycle-dropdown");
			if (expanded_cycle === c) {
				$dd.removeClass("gn-cycle-open");
				expanded_cycle = null;
			} else {
				$(".gn-cycle-dropdown").removeClass("gn-cycle-open");
				$dd.addClass("gn-cycle-open");
				expanded_cycle = c;
			}
		});

		$cf.on("click", ".gn-cycle-level-item", function (e) {
			e.stopPropagation();
			let level = $(this).data("level");
			let cycle = $(this).closest(".gn-cycle-dropdown").data("cycle");
			let was_active = $(this).hasClass("gn-level-active");
			$(".gn-cycle-level-item").removeClass("gn-level-active");
			if (was_active) {
				// Cliquer sur un niveau déjà sélectionné le désélectionne.
				selected_cycle_level = null;
				active_cycle_filters = [];
				$(".gn-cycle-tag").removeClass("active");
				apply_filters();
				return;
			}
			$(this).addClass("gn-level-active");
			selected_cycle_level = level;
			active_cycle_filters = [cycle];
			$(".gn-cycle-tag").removeClass("active");
			$(".gn-cycle-tag[data-cycle='" + cycle + "']").addClass("active");
			apply_filters();
		});
	}

	function render_cycle_filters() {
		let $cf = $("#gn-cycle-filters");
		if (!$cf.length) return;
		let html = "";
		cycle_options.forEach((c) => {
			let levels = cycle_levels_map[c] || [];
			let levels_html = levels.map(l =>
				`<div class="gn-cycle-level-item" data-level="${esc(l)}">${__(short_label(l))}</div>`
			).join("");
			html += `
				<div class="gn-cycle-dropdown" data-cycle="${c}">
					<div class="gn-cycle-tag" data-cycle="${c}">
						<span class="gn-cycle-dot gn-c-${cycle_css(c)}"></span>${__(c)}
						<svg class="gn-cycle-chevron" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m6 9 6 6 6-6"/></svg>
					</div>
					<div class="gn-cycle-levels">${levels_html}</div>
				</div>
			`;
		});
		$cf.html(html);
	}

	// ── Load ──
	function load_data() {
		Udshed.Loading.call({
			method: "udshed.api.reregistration.get_all_levels",
			loading_message: __("Chargement des niveaux..."),
			args: { faculty: null, filiere: null },
			callback(r) {
				if (!r.message) {
					frappe.show_alert({ message: __("Erreur lors du chargement des données"), indicator: "red" });
					return;
				}
				all_data = r.message.filieres || [];
				cycle_map = r.message.cycles || {};
				build_cycle_maps(all_data);
				$(document).trigger("gn:cycle-maps-updated");
				apply_filters();
				charger_hors_planning();
			},
			error(err) {
				console.error("Erreur get_all_levels:", err);
				frappe.show_alert({ message: __("Erreur lors du chargement des données"), indicator: "red" });
			}
		});
	}

	function build_cycle_maps(data) {
		cycle_levels_map = {};
		let cycle_order = ["BTS", "Licence", "Master", "Doctorat"];

		// La reference des niveaux de chaque cycle provient de cycle_map (backend).
		let ref = cycle_map && Object.keys(cycle_map).length ? cycle_map : {};
		Object.entries(ref).forEach(([cycle, levels]) => {
			cycle_levels_map[cycle] = cycle_levels_map[cycle] || [];
			levels.forEach((lv) => { if (!cycle_levels_map[cycle].includes(lv)) cycle_levels_map[cycle].push(lv); });
		});

		// Completer avec les cycles trouves dans les filieres non referencer par la carte.
		let seen = new Set();
		data.forEach(fos => {
			(fos.levels || []).forEach(l => {
				let cycle = l.cycle || "Autre";
				if (!cycle_levels_map[cycle]) cycle_levels_map[cycle] = [];
				if (!seen.has(l.level)) { cycle_levels_map[cycle].push(l.level); seen.add(l.level); }
			});
		});

		// Dedoublonner et garder un ordre stable (croissant par le libelle).
		Object.keys(cycle_levels_map).forEach((c) => {
			cycle_levels_map[c] = cycle_levels_map[c].filter((v, i, arr) => arr.indexOf(v) === i);
		});

		cycle_options = Object.keys(cycle_levels_map).sort((a, b) => {
			let ia = cycle_order.indexOf(a);
			let ib = cycle_order.indexOf(b);
			if (ia !== -1 && ib !== -1) return ia - ib;
			if (ia !== -1) return -1;
			if (ib !== -1) return 1;
			return a.localeCompare(b);
		});
	}

	// ── Filters ──
	function apply_filters() {
		filtered_data = all_data.map((fos) => {
			if (!fos.filiere_name) return { ...fos, levels: [] };
			let levels = (fos.levels || []).filter((l) => {
				if (selected_cycle_level && l.level !== selected_cycle_level) return false;
				if (active_cycle_filters.length && !active_cycle_filters.includes(l.cycle)) return false;
				if (search_term) {
					let hay = [fos.filiere_label, fos.filiere_name, fos.faculte, l.level, l.cycle, l.coordonateur]
						.join(" ").toLowerCase();
					if (!hay.includes(search_term)) return false;
				}
				return true;
			});
			return { ...fos, levels };
		}).filter((fos) => {
			if (!fos.filiere_name) {
				return search_term ? (fos.faculte || "").toLowerCase().includes(search_term) : true;
			}
			if (search_term) {
				let hay = [fos.filiere_label, fos.filiere_name, fos.faculte].join(" ").toLowerCase();
				return fos.levels.length > 0 || hay.includes(search_term);
			}
			return fos.levels.length > 0;
		});

		render_sidebar();
		render_main();
		render_actions_panel();
	}

	// ── Sidebar ──
	function render_sidebar() {
		let $sb = $("#gn-sidebar");
		let faculties = build_tree();
		let html = `<div class="gn-sb-header">${__("Arborescence")}</div>`;

		for (let fac of faculties) {
			let fac_active = fac.name === (selected_filiere ? get_faculty(selected_filiere) : "") ? " gn-sb-fac-active" : "";
			let total_levels = fac.filieres.reduce((s, f) => s + f.total_levels, 0);
			html += `
				<div class="gn-sb-faculty${fac_active}" data-faculty="${esc(fac.name)}">
					<div class="gn-sb-fac-row">
						<svg class="gn-sb-chevron" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m9 18 6-6-6-6"/></svg>
						<strong>${esc(fac.label)}</strong>
						<span class="gn-sb-count">${total_levels || "0"}</span>
					</div>
					<div class="gn-sb-filieres">`;

			if (fac.filieres.length === 0) {
				html += `<div class="gn-sb-empty">${__("Aucune filière")}</div>`;
			}

			for (let fil of fac.filieres) {
				let fil_active = fil.name === selected_filiere ? " gn-sb-fil-active" : "";
				let cycle_groups = {};
				fil.levels.forEach((l) => {
					let c = l.cycle || __("Autre");
					if (!cycle_groups[c]) cycle_groups[c] = [];
					cycle_groups[c].push(l);
				});

				let tags = Object.keys(cycle_groups)
					.map((c) => `<span class="gn-tag gn-c-${cycle_css(c)}">${esc(__(c))}</span>`).join("");
				html += `
					<div class="gn-sb-filiere${fil_active}" data-filiere="${esc(fil.name)}">
						<div class="gn-sb-fil-row" title="${esc(fil.label)}">
							<svg class="gn-sb-chevron-sm" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m9 18 6-6-6-6"/></svg>
							<span class="gn-sb-fil-nom">${esc(fil.label)}</span>
							<span class="gn-sb-count-sm">${fil.total_levels}</span>
							${tags ? `<span class="gn-sb-tags">${tags}</span>` : ""}
						</div>
						<div class="gn-sb-cycles">`;

				for (let [cycle, lvls] of Object.entries(cycle_groups)) {
					html += `
						<div class="gn-sb-cycle">
							<div class="gn-sb-cycle-label" data-cycle="${esc(cycle)}">${cycle_badge(cycle)} ${__(cycle)}</div>`;
					for (let l of lvls) {
						let lvl_active = String(l.name) === String(selected_level) ? " gn-sb-lvl-active" : "";
						html += `<div class="gn-sb-level${lvl_active}" data-level-name="${esc(l.name)}" data-filiere="${esc(fil.name)}">${esc(short_label(l.level))}</div>`;
					}
					html += `</div>`;
				}

				html += `</div></div>`;
			}
			html += `</div></div>`;
		}

		$sb.html(html);
		bind_sidebar_events();
	}

	function build_tree() {
		let map = {};
		filtered_data.forEach((fos) => {
			let fac = fos.faculte || __("Non assigné");
			if (!map[fac]) map[fac] = { name: fac, label: fos.faculte_label || fac, filieres: [] };
			if (!fos.filiere_name) return;
			map[fac].filieres.push({
				name: fos.filiere_name,
				label: fos.filiere_label,
				levels: fos.levels || [],
				total_levels: (fos.levels || []).length,
			});
		});
		return Object.values(map).sort((a, b) => a.label.localeCompare(b.label));
	}

	function get_faculty(filiere_name) {
		for (let fos of all_data) {
			if (fos.filiere_name === filiere_name) return fos.faculte || "";
		}
		return "";
	}

	function bind_sidebar_events() {
		$(".gn-sb-fac-row").click(function () {
			$(this).closest(".gn-sb-faculty").toggleClass("gn-sb-open");
		});
		$(".gn-sb-fil-row").click(function () {
			$(this).closest(".gn-sb-filiere").toggleClass("gn-sb-open");
		});
		$(".gn-sb-filiere").click(function (e) {
			if ($(e.target).closest(".gn-sb-level, .gn-sb-cycle-label").length) return;
			let f = $(this).data("filiere");
			select_filiere(f);
			close_sidebar();
		});
		$(".gn-sb-cycle-label").click(function (e) {
			e.stopPropagation();
			let cycle = $(this).data("cycle");
			let filiere = $(this).closest(".gn-sb-filiere").data("filiere");
			if (!filiere) return;
			select_filiere(filiere);
			selected_cycle_level = null;
			active_cycle_filters = [cycle];
			$(".gn-cycle-tag").removeClass("active");
			$(".gn-cycle-tag[data-cycle='" + cycle + "']").addClass("active");
			$(".gn-cycle-level-item").removeClass("gn-level-active");
			apply_filters();
			close_sidebar();
		});
		$(".gn-sb-level").click(function (e) {
			e.stopPropagation();
			let f = $(this).data("filiere");
			let n = $(this).data("level-name");
			select_level(f, n);
			close_sidebar();
		});
		$(".gn-sb-faculty").addClass("gn-sb-open");
	}

	// ── Main ──
	function render_main() {
		let $mn = $("#gn-main");

		if (!selected_filiere) {
			let total_levels = filtered_data.reduce((s, f) => s + (f.levels || []).length, 0);
			let total_filieres = filtered_data.filter(f => f.filiere_name !== null).length;
			$mn.html(`
				<div class="gn-empty-state">
					<div class="gn-empty-icon">
						<svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
							<path d="M12 2L2 7l10 5 10-5-10-5zM2 17l10 5 10-5M2 12l10 5 10-5"/>
						</svg>
					</div>
					<h3>${__("Gestion des Niveaux")}</h3>
					<p>${__("Sélectionnez une filière dans l'arborescence pour gérer ses niveaux.")}</p>
					<div class="gn-empty-stats">
						<div class="gn-stat-card">
							<div class="gn-stat-num">${total_filieres}</div>
							<div class="gn-stat-label">${__("Filières")}</div>
						</div>
						<div class="gn-stat-card">
							<div class="gn-stat-num">${total_levels}</div>
							<div class="gn-stat-label">${__("Niveaux")}</div>
						</div>
						<div class="gn-stat-card">
							<div class="gn-stat-num">${all_data.length ? new Set(all_data.map(f => f.faculte)).size : 0}</div>
							<div class="gn-stat-label">${__("Facultés")}</div>
						</div>
					</div>
				</div>`);
			return;
		}

		let fos = all_data.find((f) => f.filiere_name === selected_filiere);

		if (!fos || !fos.levels || !fos.levels.length) {
			$mn.html(`
				<div class="gn-main-header">
					<button class="btn btn-xs btn-default gn-back-btn" id="gn-back">
						<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m15 18-6-6 6-6"/></svg>
						${__("Retour")}
					</button>
					<h4 class="gn-main-title">${esc(fos ? fos.filiere_label : "")}</h4>
					<span class="text-muted ml-2" style="font-size:12px;">${fos ? fos.filiere_name : ""}</span>
				</div>
				<div class="gn-empty-state">
					<p style="margin:8px 0;">${__("Aucun niveau dans cette filière.")}</p>
					<button class="btn btn-primary gn-btn-add" data-filiere="${esc(fos ? fos.filiere_name : "")}">${__("Ajouter un niveau")}</button>
				</div>`);
			bind_main_events();
			return;
		}

		let html = `
			<div class="gn-main-header">
				<button class="btn btn-xs btn-default gn-back-btn" id="gn-back">
					<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m15 18-6-6 6-6"/></svg>
					${__("Retour")}
				</button>
				<h4 class="gn-main-title">${esc(fos.filiere_label)}</h4>
				<span class="text-muted ml-2" style="font-size:12px;">${esc(fos.filiere_name)}</span>
			</div>`;

		// Group by cycle, preserving the existing order of the child rows.
		let cycle_groups = {};
		(fos.levels || []).forEach((l) => {
			let c = l.cycle || __("Autre");
			if (!cycle_groups[c]) cycle_groups[c] = [];
			cycle_groups[c].push(l);
		});

		let cycle_order_ui = ["BTS", "Licence", "Master", "Doctorat"];
		let cycles_to_show = Object.keys(cycle_groups).sort((a, b) => {
			let ia = cycle_order_ui.indexOf(a), ib = cycle_order_ui.indexOf(b);
			if (ia !== -1 && ib !== -1) return ia - ib;
			if (ia !== -1) return -1;
			if (ib !== -1) return 1;
			return a.localeCompare(b);
		});

		cycles_to_show.forEach((cycle) => {
			let lvls = cycle_groups[cycle] || [];
			let collapsed = collapsed_main_cycles[cycle] || false;
			let chevron_style = collapsed ? "transform:rotate(-90deg);" : "";
			// Niveaux de référence du cycle absents de la filière (Doctorat : parcours ouvert)
			let manquants = cycle === "Doctorat" ? [] : (cycle_levels_map[cycle] || [])
				.filter((lv) => !(fos.levels || []).some((l) => l.level === lv));

			html += `
				<div class="gn-cycle-section" data-cycle="${esc(cycle)}">
					<div class="gn-cycle-header gn-cycle-toggle" data-cycle="${esc(cycle)}">
						<svg class="gn-cycle-toggle-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="${chevron_style}"><path d="m6 9 6 6 6-6"/></svg>
						${cycle_badge(cycle)}
						<strong>${__(cycle)}</strong>
						<span class="gn-cycle-count">${__("{0} niveau(x)", [lvls.length])}</span>
						${manquants.length ? `<span class="gn-manquant">${__("manquant : {0}", [manquants.map(esc).join(", ")])}</span>` : ""}
					</div>`;

			if (!collapsed) {
				html += `
					<div class="gn-table-wrap">
					<table class="gn-table">
						<thead>
							<tr>
								<th class="gn-col-handle"></th>
								<th class="gn-col-num">#</th>
								<th>${__("Niveau")}</th>
								<th>${__("Coordonnateur")}</th>
								<th>${__("Calendrier")}</th>
								<th>${__("Gest. planning")}</th>
								<th class="gn-col-actions">${__("Actions")}</th>
							</tr>
						</thead>
						<tbody>`;

				lvls.forEach((l, idx) => {
					let sel = String(l.name) === String(selected_level) ? " gn-row-selected" : "";
					let row_class = "gn-level-row gn-present" + sel;
					html += `
						<tr class="${row_class}" data-level-name="${esc(l.name)}" data-filiere="${esc(fos.filiere_name)}" data-order="${l.order || idx + 1}">
							<td class="gn-drag-handle text-center" title="${__("Glisser pour réordonner")}">
								<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><circle cx="9" cy="5" r="1.5"/><circle cx="15" cy="5" r="1.5"/><circle cx="9" cy="12" r="1.5"/><circle cx="15" cy="12" r="1.5"/><circle cx="9" cy="19" r="1.5"/><circle cx="15" cy="19" r="1.5"/></svg>
							</td>
							<td class="gn-col-num">${idx + 1}</td>
							<td><strong>${esc(short_label(l.level))}</strong></td>
							<td>${l.coordonateur ? esc(l.coordonateur) : `<span class="gn-a-designer">${__("À désigner")}</span>`}</td>
							<td>${esc(l.calendrier || "—")}${badge_hors_planning(l.name)}</td>
							<td>${esc(l.gestionnaire_de_planning || "—")}</td>
							<td class="gn-col-actions">
								${(hors_planning[l.name] || {}).a_venir ? `<button class="gn-op gn-btn-realigner" data-level-name="${esc(l.name)}" style="color:#b45309;border-color:#f59e0b" title="${__("Donner aux séances à venir les créneaux du planning actuel")}">${__("Réaligner")}</button>` : ""}
								<button class="gn-op gn-btn-edit" data-level-name="${esc(l.name)}" data-filiere="${esc(fos.filiere_name)}" title="${__("Modifier ce niveau")}">${__("Modifier")}</button>
								<button class="gn-op gn-op-danger gn-btn-delete" data-level-name="${esc(l.name)}" data-level-label="${esc(short_label(l.level))}" data-filiere="${esc(fos.filiere_name)}" title="${__("Supprimer ce niveau")}">${__("Supprimer")}</button>
							</td>
						</tr>`;
				});

				html += `</tbody></table></div>`;
			}

			html += `</div>`;
		});

		$mn.html(html);
		bind_main_events();
	}

	function bind_main_events() {
		$("#gn-back").click(function () {
			selected_filiere = null;
			selected_level = null;
			apply_filters();
		});

		$(".gn-level-row").click(function (e) {
			if ($(e.target).closest(".gn-btn-edit, .gn-btn-delete, .gn-btn-add, .gn-drag-handle").length) return;
			let f = $(this).data("filiere");
			let n = $(this).data("level-name");
			if (!n) return; // ligne non ajoutée : seule la sélection des niveaux présents est un toggle
			select_level(f, n);
		});

		$(".gn-btn-add").click(function (e) {
			e.stopPropagation();
			show_add_level_dialog($(this).data("filiere"), {
				level: $(this).data("level"),
				cycle: $(this).data("cycle"),
			});
		});

		$(".gn-btn-edit").click(function (e) {
			e.stopPropagation();
			show_edit_dialog($(this).data("filiere"), $(this).data("level-name"));
		});

		$(".gn-btn-realigner").click(function (e) {
			e.stopPropagation();
			show_realign_dialog($(this).data("level-name"));
		});

		$(".gn-btn-delete").click(function (e) {
			e.stopPropagation();
			let f = $(this).data("filiere");
			let n = $(this).data("level-name");
			let label = $(this).data("level-label");
			show_delete_confirm(f, n, label);
		});

		$(".gn-cycle-toggle").click(function () {
			let cycle = $(this).data("cycle");
			collapsed_main_cycles[cycle] = !collapsed_main_cycles[cycle];
			render_main();
		});

		bind_drag_drop();
	}

	// ── Actions Panel ──
	function render_actions_panel() {
		let $ap = $("#gn-actions-panel");
		let html = `<div class="gn-ap-header">${__("Actions rapides")}</div>`;

		html += `
			<div class="gn-ap-section">
				<button class="btn btn-primary btn-block gn-ap-btn" id="gn-ap-add-level">
					<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 5v14M5 12h14"/></svg>
					${__("Ajouter un niveau")}
				</button>
				<button class="btn btn-default btn-block gn-ap-btn" id="gn-ap-add-filiere">
					<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 5v14M5 12h14"/></svg>
					${__("Ajouter une filière")}
				</button>
				<button class="btn btn-default btn-block gn-ap-btn" id="gn-ap-add-faculty">
					<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 5v14M5 12h14"/></svg>
					${__("Ajouter une faculté")}
				</button>
			</div>`;

		html += `<div class="gn-ap-section gn-ap-info">`;

		// Ligne libellé / valeur (valeur déjà échappée ou HTML de badge)
		let row = (label, value) => `<div class="gn-ap-info-row"><span>${label}</span><strong>${value}</strong></div>`;

		if (selected_level) {
			let info = get_level_info(selected_level);
			if (info) {
				html += `<div class="gn-ap-info-title">${__("Niveau sélectionné")}</div>`
					+ row(__("Niveau"), esc(short_label(info.level)))
					+ row(__("Cycle"), cycle_badge(info.cycle))
					+ row(__("Filière"), esc(info.filiere_label || ""))
					+ row(__("Coordonnateur"), esc(info.coordonateur || "—"))
					+ row(__("Calendrier"), esc(info.calendrier || "—"))
					+ row(__("Gest. planning"), esc(info.gestionnaire_de_planning || "—"));
				const hp = hors_planning[selected_level];
				if (hp && (hp.a_venir || hp.passees)) {
					html += row(__("Séances hors planning"), `${hp.a_venir} ${__("à venir")} · ${hp.passees} ${__("passée(s)")}`);
				}
			}
		} else if (selected_filiere) {
			let fos = all_data.find((f) => f.filiere_name === selected_filiere);
			if (fos) {
				let cycles = {};
				(fos.levels || []).forEach((l) => {
					let c = l.cycle || __("Autre");
					if (!cycles[c]) cycles[c] = 0;
					cycles[c]++;
				});
				html += `<div class="gn-ap-info-title">${__("Filière sélectionnée")}</div>`
					+ row(__("Code"), esc(fos.filiere_name))
					+ row(__("Faculté"), esc(fos.faculte || "—"))
					+ row(__("Total niveaux"), (fos.levels || []).length);
				for (let [c, count] of Object.entries(cycles)) {
					html += row(cycle_badge(c), count);
				}
			}
		} else {
			let total_levels = all_data.reduce((s, f) => s + (f.levels || []).length, 0);
			let total_fac = new Set(all_data.map(f => f.faculte)).size;
			html += `<div class="gn-ap-info-title">${__("Vue d'ensemble")}</div>`
				+ row(__("Facultés"), total_fac)
				+ row(__("Filières"), all_data.filter(f => f.filiere_name !== null).length)
				+ row(__("Niveaux"), total_levels);
		}

		html += `</div>`;
		$ap.html(html);
		bind_actions_events();
	}

	function get_level_info(level_name) {
		for (let fos of all_data) {
			for (let l of fos.levels || []) {
				if (String(l.name) === String(level_name)) {
					return { ...l, filiere_label: fos.filiere_label, faculte: fos.faculte };
				}
			}
		}
		return null;
	}

	function bind_actions_events() {
		$("#gn-ap-add-level").click(function () {
			if (!selected_filiere) {
				frappe.show_alert({ message: __("Sélectionnez d'abord une filière dans l'arborescence."), indicator: "orange" });
				return;
			}
			show_add_level_dialog(selected_filiere);
			close_panel();
		});
		$("#gn-ap-add-filiere").click(function () {
			show_add_filiere_dialog();
			close_panel();
		});
		$("#gn-ap-add-faculty").click(function () {
			show_add_faculty_dialog();
			close_panel();
		});
	}

	// ── Selection ──
	function select_filiere(f) { selected_filiere = f; selected_level = null; apply_filters(); }
	function select_level(f, n) {
		selected_filiere = f;
		// Toggle : re-cliquer sur le niveau déjà sélectionné le désélectionne.
		selected_level = (selected_level === n) ? null : n;
		apply_filters();
	}

	// ── Dialogs ──
	function show_add_faculty_dialog() {
		let d = new frappe.ui.Dialog({
			title: __("Ajouter une faculté"),
			fields: [
				{ fieldtype: "Section Break", label: __("Informations générales") },
				{ fieldtype: "Data", fieldname: "faculty_name", label: __("Nom de la faculté"), reqd: 1, description: __("Nom complet de la faculté") },
				{ fieldtype: "Data", fieldname: "faculty_code", label: __("Code"), reqd: 1, description: __("Code court (ex: FLSH)") },
				{ fieldtype: "Section Break", label: __("Description") },
				{ fieldtype: "Small Text", fieldname: "description", label: __("Description"), placeholder: __("Description optionnelle de la faculté…") },
			],
			primary_action_label: __("Créer la faculté"),
			primary_action(values) {
				frappe.call({
					method: "frappe.client.insert",
					args: { doc: { doctype: "Faculty", faculty_name: values.faculty_name, faculty_code: values.faculty_code, description: values.description || "" } },
					freeze: true,
					freeze_message: __("Création de la faculté…"),
					callback(r) {
						d.hide();
						if (r.message) {
							frappe.show_alert({ message: __("Faculté « {0} » créée avec succès", [values.faculty_name]), indicator: "green" });
							load_data();
						}
					},
					error(err) {
						console.error("Erreur création faculté:", err);
						frappe.show_alert({ message: __("Erreur lors de la création de la faculté"), indicator: "red" });
					}
				});
			},
		});
		d.show();
	}

	function show_add_filiere_dialog() {
		let d = new frappe.ui.Dialog({
			title: __("Ajouter une filière"),
			fields: [
				{ fieldtype: "Section Break", label: __("Informations générales") },
				{ fieldtype: "Data", fieldname: "name_of_field", label: __("Intitulé"), reqd: 1, description: __("Intitulé complet de la filière") },
				{ fieldtype: "Data", fieldname: "field_of_study_code", label: __("Code"), reqd: 1, description: __("Code court (ex: GL)") },
				{
					fieldtype: "Link", fieldname: "faculte", label: __("Faculté"), options: "Faculty", reqd: 1,
					default: selected_filiere ? get_faculty(selected_filiere) : "",
				},
				{ fieldtype: "Section Break", label: __("Description") },
				{ fieldtype: "Small Text", fieldname: "description", label: __("Description"), placeholder: __("Description optionnelle de la filière…") },
			],
			primary_action_label: __("Créer la filière"),
			primary_action(values) {
				frappe.call({
					method: "frappe.client.insert",
					args: { doc: { doctype: "Field of study", name_of_field: values.name_of_field, field_of_study_code: values.field_of_study_code, faculte: values.faculte, description: values.description || "" } },
					freeze: true,
					freeze_message: __("Création de la filière…"),
					callback(r) {
						d.hide();
						if (r.message) {
							frappe.show_alert({ message: __("Filière « {0} » créée avec succès", [values.name_of_field]), indicator: "green" });
							load_data();
						}
					},
					error(err) {
						console.error("Erreur création filière:", err);
						frappe.show_alert({ message: __("Erreur lors de la création de la filière"), indicator: "red" });
					}
				});
			},
		});
		d.show();
	}

	function show_add_level_dialog(filiere, prefill) {
		prefill = prefill || {};

		// Niveaux déjà présents dans la filière.
		let fos = all_data.find((f) => f.filiere_name === filiere);
		let existing = (fos && fos.levels ? fos.levels : []).map((l) => l.level);

		// Tous les niveaux possibles (référence par cycle, fournie par le backend).
		let all_possible = [];
		Object.values(cycle_levels_map).forEach((lvls) => {
			lvls.forEach((lv) => { if (!all_possible.includes(lv)) all_possible.push(lv); });
		});

		let available = all_possible.filter((o) => !existing.includes(o));
		if (prefill.level && !available.includes(prefill.level)) {
			available.push(prefill.level);
		}

		let d = new frappe.ui.Dialog({
			title: __("Ajouter un niveau à {0}", [filiere]),
			fields: [
				{ fieldtype: "Section Break", label: __("Niveau à ajouter") },
				{ fieldtype: "Select", fieldname: "level", label: __("Niveau"), options: available.length ? ["", ...available] : [""], reqd: 1, default: prefill.level || "",
				  description: available.length ? __("Sélectionnez le niveau à ajouter") : __("Tous les niveaux disponibles existent déjà dans cette filière") },
				{ fieldtype: "Select", fieldname: "cycle", label: __("Cycle"), options: [...cycle_options, "Autre"], default: prefill.cycle || "",
				  description: __("Déduit automatiquement du niveau.") },
				{ fieldtype: "Section Break", label: __("Affectations") },
				{ fieldtype: "Link", fieldname: "coordonateur", label: __("Coordonnateur"), options: "Teacher", reqd: 1, description: __("Enseignant responsable du niveau") },
				{ fieldtype: "Link", fieldname: "calendrier", label: __("Calendrier"), options: "Calendar Planing", reqd: 1 },
				{ fieldtype: "Link", fieldname: "gestionnaire_de_planning", label: __("Gestionnaire de planning"), options: "Teacher", description: __("Optionnel") },
			],
			primary_action_label: __("Ajouter le niveau"),
			primary_action(values) {
				if (!values.level) return;
				frappe.call({
					method: "udshed.api.reregistration.add_level",
					args: { filiere, level: values.level, cycle: values.cycle || "", coordonateur: values.coordonateur, calendrier: values.calendrier || "Defaut", gestionnaire_de_planning: values.gestionnaire_de_planning || "" },
					freeze: true, freeze_message: __("Ajout du niveau…"),
					callback(r2) {
						d.hide();
						if (r2.message && r2.message.status) {
							selected_filiere = filiere;
							frappe.show_alert({ message: r2.message.message, indicator: "green" });
							load_data();
						}
					},
					error(err) {
						console.error("Erreur ajout niveau:", err);
						frappe.show_alert({ message: __("Erreur lors de l'ajout du niveau"), indicator: "red" });
					}
				});
			},
		});
		d.show();
	}

	function show_edit_dialog(filiere, level_row_name) {
		let info = get_level_info(level_row_name);
		if (!info) return;

		let d = new frappe.ui.Dialog({
			title: __("Modifier « {0} »", [short_label(info.level)]),
			fields: [
				{ fieldtype: "Section Break", label: __("Paramètres du niveau") },
				{ fieldtype: "Select", fieldname: "cycle", label: __("Cycle"), options: [...cycle_options, "Autre"], default: info.cycle },
				{ fieldtype: "Section Break", label: __("Affectations") },
				{ fieldtype: "Link", fieldname: "coordonateur", label: __("Coordonnateur"), options: "Teacher", default: info.coordonateur, description: __("Enseignant responsable du niveau") },
				{ fieldtype: "Link", fieldname: "calendrier", label: __("Calendrier"), options: "Calendar Planing", default: info.calendrier },
				{ fieldtype: "Link", fieldname: "gestionnaire_de_planning", label: __("Gestionnaire de planning"), options: "Teacher", default: info.gestionnaire_de_planning },
			],
			primary_action_label: __("Enregistrer"),
			primary_action(values) {
				frappe.call({
					method: "udshed.api.reregistration.update_level",
					args: { filiere, level_row_name, cycle: values.cycle, coordonateur: values.coordonateur, calendrier: values.calendrier, gestionnaire_de_planning: values.gestionnaire_de_planning || "" },
					freeze: true, freeze_message: __("Enregistrement…"),
					callback(r2) {
						d.hide();
						if (r2.message && r2.message.status) {
							selected_filiere = filiere;
							selected_level = level_row_name;
							frappe.show_alert({ message: r2.message.message, indicator: "green" });
							load_data();
							// Planning horaire changé : les séances déjà planifiées gardent les anciens créneaux.
							if (r2.message.a_realigner) {
								show_realign_dialog(level_row_name, true);
							} else if (r2.message.hors_planning_passees) {
								frappe.show_alert({ message: __("Les séances passées gardent les horaires de l'ancien planning."), indicator: "blue" }, 7);
							}
						}
					},
					error(err) {
						console.error("Erreur update niveau:", err);
						frappe.show_alert({ message: __("Erreur lors de la modification du niveau"), indicator: "red" });
					}
				});
			},
		});
		d.show();
	}

	// ── Séances hors planning ──
	function charger_hors_planning() {
		frappe.call({ method: "udshed.api.planning_realignement.diagnostic", type: "GET" }).then((r) => {
			hors_planning = {};
			(r.message || []).forEach((l) => { hors_planning[l.niveau] = l; });
			render_main();
			render_actions_panel();
		}).catch(() => { /* sans droit sur le planning : rien à signaler */ });
	}

	function badge_hors_planning(niveau) {
		const hp = hors_planning[niveau];
		if (!hp || !hp.a_venir) return "";
		return ` <span class="gn-hors-planning" style="display:inline-block;margin-left:6px;padding:0 7px;border-radius:9px;background:#fef3c7;color:#b45309;font-size:11px;font-weight:600;cursor:help" title="${esc(__("{0} séance(s) à venir utilisent les créneaux d'un autre planning horaire : elles n'apparaissent pas aux horaires du planning actuel.", [hp.a_venir]))}">⚠ ${hp.a_venir}</span>`;
	}

	function show_realign_dialog(niveau, apres_changement = false) {
		frappe.call({ method: "udshed.api.planning_realignement.analyser", args: { niveau }, freeze: true,
			freeze_message: __("Recherche des séances…") }).then((r) => {
			const a = r.message || {};
			if (!a.a_venir) {
				frappe.msgprint({ title: __("Réalignement"), indicator: "green",
					message: a.passees
						? __("Aucune séance à venir à réaligner. {0} séance(s) passée(s) gardent les horaires de l'ancien planning (historique, pointage, heures faites).", [a.passees])
						: __("Toutes les séances de {0} sont sur le planning « {1} ».", [esc(a.classe), esc(a.calendrier)]) });
				return;
			}
			const options = (selection) => [`<option value="">${__("— laisser tel quel —")}</option>`]
				.concat((a.creneaux || []).map((c) => `<option value="${esc(c.name)}"${c.name === selection ? " selected" : ""}>${esc(c.heures)}${c.libelle ? " — " + esc(c.libelle) : ""}</option>`))
				.join("");
			const lignes = (a.groupes || []).map((g) => `
				<tr>
					<td><strong>${esc(g.heures)}</strong>${g.libelle ? `<div class="small text-muted">${esc(g.libelle)}</div>` : ""}
						<div class="small text-muted">${g.introuvable ? __("créneau supprimé") : __("planning « {0} »", [esc(g.calendrier)])}</div></td>
					<td class="text-center">${g.a_venir}${g.communes ? `<div class="small text-muted">${__("dont {0} commune(s)", [g.communes])}</div>` : ""}</td>
					<td class="text-center text-muted">${g.passees}</td>
					<td>${g.a_venir ? `<select class="form-control input-sm gn-correspondance" data-ancien="${esc(g.period)}">${options(g.propose)}</select>
						${g.propose ? "" : `<div class="small" style="color:#b45309">${__("Aucun créneau équivalent : choisissez-en un, ou laissez tel quel.")}</div>`}` : `<span class="text-muted small">${__("rien à venir")}</span>`}</td>
				</tr>`).join("");
			const d = new frappe.ui.Dialog({
				title: __("Réaligner les séances — {0}", [a.classe]),
				size: "large",
				fields: [{ fieldtype: "HTML", fieldname: "contenu" }],
				primary_action_label: __("Réaligner les séances à venir"),
				primary_action() {
					const correspondance = {};
					d.$wrapper.find(".gn-correspondance").each(function () {
						if ($(this).val()) correspondance[$(this).data("ancien")] = $(this).val();
					});
					if (!Object.keys(correspondance).length) {
						frappe.msgprint(__("Choisissez au moins un nouveau créneau."));
						return;
					}
					frappe.call({ method: "udshed.api.planning_realignement.appliquer",
						args: { niveau, correspondance: JSON.stringify(correspondance) }, freeze: true,
						freeze_message: __("Réalignement…") }).then((r2) => {
						d.hide();
						afficher_bilan(r2.message || {});
						charger_hors_planning();
					});
				},
			});
			d.fields_dict.contenu.$wrapper.html(`
				<p>${apres_changement
					? __("Le planning horaire de {0} est maintenant « {1} ». Ces séances utilisent encore les créneaux de l'ancien planning et n'apparaissent pas aux bons horaires.", [`<strong>${esc(a.classe)}</strong>`, esc(a.calendrier)])
					: __("Ces séances de {0} utilisent des créneaux qui ne font pas partie du planning « {1} ».", [`<strong>${esc(a.classe)}</strong>`, esc(a.calendrier)])}</p>
				<p class="small text-muted">${__("Seules les séances à venir (non pointées « Fait ») changent de créneau ; les séances passées gardent leurs heures réelles. Les conflits (classe, enseignant, salle, événements) sont contrôlés séance par séance. Une séance commune à plusieurs classes change pour toutes.")}</p>
				<table class="table table-bordered table-sm small">
					<thead><tr><th>${__("Ancien créneau")}</th><th class="text-center">${__("À venir")}</th><th class="text-center">${__("Passées")}</th><th>${__("Nouveau créneau")}</th></tr></thead>
					<tbody>${lignes}</tbody>
				</table>`);
			d.show();
		});
	}

	function afficher_bilan(b) {
		const echecs = (b.echecs || []).map((e) => `<tr><td>${esc(frappe.datetime.str_to_user(e.date))}</td><td>${esc(e.cours)}</td><td>${esc(e.motif)}</td></tr>`).join("");
		frappe.msgprint({
			title: __("Réalignement terminé"),
			indicator: (b.echecs || []).length ? "orange" : "green",
			wide: true,
			message: `<p>${__("{0} séance(s) réalignée(s).", [b.realignees || 0])}
				${b.ignorees ? " " + __("{0} laissée(s) telle(s) quelle(s).", [b.ignorees]) : ""}</p>
				${echecs ? `<p>${__("Séances non déplacées (à reprogrammer à la main dans le planning) :")}</p>
				<table class="table table-bordered table-sm small"><thead><tr><th>${__("Date")}</th><th>${__("Cours")}</th><th>${__("Motif")}</th></tr></thead><tbody>${echecs}</tbody></table>` : ""}
				${b.restantes ? `<p class="small text-muted">${__("Encore {0} séance(s) à venir hors planning : elles restent visibles dans le planning, sur une ligne « Autre planning ».", [b.restantes])}</p>` : ""}`,
		});
	}

	function show_delete_confirm(filiere, level_name, label) {
		let d = new frappe.ui.Dialog({
			title: __("Supprimer le niveau « {0} » ?", [label]),
			fields: [
				{
					fieldtype: "HTML",
					value: `
						<div style="padding: 8px 0; color: #718096; font-size: 13px; line-height: 1.6;">
							<p style="margin: 0 0 8px;">${__("Vous êtes sur le point de supprimer le niveau <strong>{0}</strong> de cette filière.", [esc(label)])}</p>
							<p style="margin: 0; color: #e53e3e; font-weight: 500;">${__("Cette action est irréversible.")}</p>
						</div>`
				}
			],
			primary_action_label: __("Supprimer"),
			primary_action() {
				d.hide();
				delete_level(filiere, level_name);
			},
			secondary_action_label: __("Annuler"),
			secondary_action() {
				d.hide();
			}
		});
		d.show();
		d.get_primary_btn().addClass("btn-danger");
	}

	// ── Delete ──
	function delete_level(filiere, level_name) {
		frappe.call({
			method: "udshed.api.reregistration.delete_level",
			args: { filiere, level_name },
			freeze: true, freeze_message: __("Suppression du niveau…"),
			callback(r) {
				if (r.message && r.message.status) {
					selected_level = null;
					frappe.show_alert({ message: r.message.message, indicator: "green" });
					load_data();
				}
			},
			error(err) {
				console.error("Erreur suppression niveau:", err);
				frappe.show_alert({ message: __("Erreur lors de la suppression du niveau"), indicator: "red" });
			}
		});
	}

	// ── Drag & Drop ──
	function bind_drag_drop() {
		if (typeof Sortable === "undefined") return;
		$(".gn-table tbody").each(function () {
			let tbody = this;
			if (tbody._sortable) return;
			tbody._sortable = new Sortable(tbody, {
				handle: ".gn-drag-handle",
				draggable: "tr",
				animation: 200,
				ghostClass: "gn-dnd-ghost",
				chosenClass: "gn-dnd-ghost",
				dragClass: "gn-dnd-drag",
				onEnd() {
					let f = $(tbody).closest(".gn-cycle-section").find(".gn-level-row:first").data("filiere");
					let row_names = [];
					$(tbody).find("tr[data-level-name]").each(function () {
						row_names.push($(this).data("level-name"));
					});
					if (f && row_names.length) save_order(f, row_names);
				},
			});
		});
	}

	function save_order(filiere, row_names) {
		frappe.call({
			method: "udshed.api.reregistration.reorder_levels",
			args: { filiere, level_names: row_names },
			callback() { load_data(); },
			error(err) {
				console.error("Erreur réordonnancement:", err);
				frappe.show_alert({ message: __("Erreur lors de la réorganisation des niveaux"), indicator: "red" });
			}
		});
	}

	// ── Helpers ──
	function short_label(level) {
		if (!level) return level;
		let m = level.match(/^Doctorat\s+(\d+)$/);
		return m ? "D" + m[1] : level;
	}

	// Classe de couleur d'un cycle (BTS orange, Licence bleu, Master vert, Doctorat violet)
	function cycle_css(cycle) {
		return { BTS: "bts", Licence: "licence", Master: "master", Doctorat: "doctorat" }[cycle] || "autre";
	}

	function cycle_badge(cycle) {
		return `<span class="gn-tag gn-c-${cycle_css(cycle)}">${esc(__(cycle || "Autre"))}</span>`;
	}

	function esc(s) {
		return frappe.utils.escape_html(String(s || ""));
	}
};

frappe.pages["gestion-des-niveaux"].on_page_show = function (wrapper) {
	if (wrapper.gn_ajuster_hauteur) setTimeout(wrapper.gn_ajuster_hauteur, 0);
};
