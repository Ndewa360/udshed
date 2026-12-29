frappe.require('/assets/udshed/css/course_management.css');

var page = null;


// =========================
// Rafraîchissement principal
// =========================
function refresh($cards_container,$empty_state,filters) {
	$cards_container.empty();

	if (!filters.academic_year || !filters.niveau) {
		$empty_state.show();
		return;
	}

	$empty_state.hide();
	load_teaching_units($cards_container,filters);
}



// =========================
// Chargement backend
// =========================
function load_teaching_units($cards_container,filters) {
	Udshed.Loading.call({
		method: 'udshed.api.course.get_teaching_units',
		args: filters,
		loading_message: __("Chargement des unités d'enseignement..."),
		callback: (r) => {
			const data = r.message || [];
			if (!data.length) {
				show_no_data($cards_container);
				return;
			}

			render_cards(data,$cards_container);
		}
	});
}

// =========================
// Aucun résultat
// =========================
function show_no_data($cards_container) {
	$cards_container.html(`
		<div class="col-12 text-center text-muted" style="padding: 40px;">
			Aucun cours trouvé pour ce contexte.
		</div>
	`);
}

// =========================
// Rendu des cartes
// =========================
function render_cards(teaching_units, $cards_container) {
	$cards_container.empty();

	teaching_units.forEach(tu => {
		const $card = $(`
			<div class="col-md-4">
				<div class="card" style="margin-bottom: 20px;">
					<div class="card-body">
						<h5 class="card-title">
							${tu.course_title}
						</h5>
						<p class="text-muted">${tu.course_code || ''}</p>

						<hr>

						<strong>${__("Classes")}</strong>
						<ul class="small">
							${tu.classes.map(c => `<li>${c}</li>`).join('')}
						</ul>

						<strong>${__("Enseignants")}</strong>
						<ul class="small">
							${tu.sections.map(s =>
								`<li>${s.type} : ${s.teacher}</li>`
							).join('')}
						</ul>

						<div class="mt-3">
							<button class="btn btn-sm btn-default btn-edit">
								${tu.modifiable ? __("Modifier") : __("Consulter")}
							</button>
							<button class="btn btn-sm btn-primary btn-planning">
								Voir planning
							</button>
						</div>
					</div>
				</div>
			</div>
		`);

		$card.find('.btn-edit').on('click', () => {
			frappe.set_route('Form', 'Teaching Unit', tu.name);
		});

		$card.find('.btn-planning').on('click', () => {
			frappe.set_route('planning', {
				teaching_unit: tu.name
			});
		});

		$cards_container.append($card);
	});
}

// =========================
// Création Teaching Unit
// =========================
function open_create_teaching_unit_dialog(filters) {
	frappe.new_doc('Teaching Unit', {
		academic_year: filters.academic_year,
		faculty: filters.faculty
	});
}


frappe.pages['course-management'].on_page_load = function(wrapper) {
	frappe.require('/assets/udshed/js/udshed/filtre_classe.js').then(() => course_management_page(wrapper));
};

function course_management_page(wrapper) {
	page = frappe.ui.make_app_page({
		parent: wrapper,
		title: 'Cours',
		single_column: true
	});

	// Filtres : Classe (commune au planning, à la grille et à la saisie des notes) et Semestre facultatif.
	// Année : celle du menu du profil (changer d'année recharge la page).
	let filters = {
		academic_year: Udshed.FiltreClasse.annee() || frappe.defaults.get_user_default("academic_year") || null,
		faculty: null,
		filiere: null,
		niveau: null,
		semestre: null
	};

	const $content = $('<div class="course-management-content"></div>').appendTo(page.body);

	const $empty_state = $(`
		<div class="text-muted text-center" style="padding: 60px;">
			<h4>${__("Gestion des cours")}</h4>
			<p>${__("Sélectionnez une classe pour afficher ses cours.")}</p>
		</div>
	`).appendTo($content);

	const $cards_container = $('<div class="row"></div>').appendTo($content);

	page.set_primary_action(__('Nouveau cours'), () => {
		open_create_teaching_unit_dialog(filters);
	});

	const choisirClasse = (c) => Object.assign(filters, {
		niveau: c ? c.value : null, filiere: c ? c.filiere : null, faculty: c ? c.faculty : null,
	});
	Udshed.FiltreClasse.creer(page, {
		usage: 'cours',
		change(c) {
			choisirClasse(c);
			refresh($cards_container, $empty_state, filters);
		},
		pret(ctrl) {
			choisirClasse(ctrl.courante);
			refresh($cards_container, $empty_state, filters);
		},
	});
	page.add_field({
		label: __('Semestre'),
		fieldtype: 'Select',
		fieldname: 'semestre',
		options: [{ value: '', label: __('Les deux semestres') }, 'Semestre 1', 'Semestre 2'],
		change() {
			filters.semestre = this.get_value() || null;
			refresh($cards_container, $empty_state, filters);
		}
	});
}
