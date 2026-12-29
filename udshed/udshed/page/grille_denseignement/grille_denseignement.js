frappe.pages['grille-denseignement'].on_page_load = function(wrapper) {
	frappe.require([
		'/assets/udshed/css/planning_academique.css',
		'/assets/udshed/js/utils/utils.js',
		'/assets/udshed/js/utils/utils_queries.js',
		'/assets/udshed/js/utils/permission.js',
		'/assets/udshed/js/teaching_grid/teaching_grid_utilui.js',
		'/assets/udshed/js/teaching_grid/teaching_grid_query.js',
		'/assets/udshed/js/teaching_grid/teaching_grid_dialog.js',
		'/assets/udshed/js/teaching_grid/teaching_grid.js',
		'/assets/udshed/js/teaching_grid/cours_communs.js',
		'/assets/udshed/js/teaching_grid/teaching_grid_organiser.js',
		'/assets/udshed/js/udshed/filtre_classe.js',
	]).then(async () => {
        const rawUserContext = await Udshed.UtilsQueries.get_data_of_user();
        const userContext = Udshed.Perms.normalizeUserContext(rawUserContext);
        const canManageGrid = userContext.can_plan;
        const lecteur = (userContext.roles || []).includes("Lecture");

        var page = frappe.ui.make_app_page({
            parent: wrapper,
            title: 'Grilles d\'enseignements',
            single_column: true
        });

        // Enseignant : la grille de ses classes (semestre 1 puis semestre 2), réduite aux cours qui lui sont
        // affectés, en lecture seule ; même tableau et même design que la grille d'édition.
        if (!canManageGrid && !lecteur && frappe.user.has_role("Teacher")) {
            mes_cours(page, wrapper);
            return;
        }
        if (lecteur && !canManageGrid) {
            page.set_indicator(__("Consultation"), "blue");
        }

        // Filtres : Classe (commune au planning, aux fiches de cours et à la saisie des notes) et Semestre.
        // Année : celle du menu du profil (changer d'année recharge la page).
        let filters = {
            academic_year: Udshed.FiltreClasse.annee() || userContext.default_academic_year || null,
            faculty: null,
            filiere: null,
            niveau: null,
            semestre: Udshed.FiltreClasse.semestre() || "Semestre 1",
        };

        let teaching_grid = new Udshed.TeachingGrid.DataGrid(wrapper, canManageGrid);

        const btnImporter = page.set_primary_action(__('Importer'), function() {
            Udshed.TeachingGrid.Dialog.show_import_dialog(filters,()=>teaching_grid.refresh());
        }, 'upload');

        const btnExporter = page.set_secondary_action(__('Exporter'), function() {
            Udshed.TeachingGrid.UtilsQueries.export_grid(filters,()=>teaching_grid.refresh());
        }, 'download');
        Udshed.TeachingGrid.UtilsUi.update_page_actions(filters, btnExporter, btnImporter, canManageGrid);

        // Édition : ajout / retrait de cours (le contenu se modifie dans le tableau).
        const grilleChoisie = () => {
            if (Udshed.TeachingGrid.UtilsUi.isValideFilterForGrid(filters)) return true;
            Udshed.Messages.validation(__("Sélectionnez la classe et le semestre."));
            return false;
        };
        if (canManageGrid) {
            page.add_inner_button(__("Ajouter un cours"), () => {
                if (grilleChoisie()) Udshed.TeachingGrid.Dialog.open_add_course_dialog(filters, () => teaching_grid.refresh());
            });
            // Deux grilles côte à côte : tronc commun et cours liés reliés par des traits.
            page.add_inner_button(__("Cours communs"), () => {
                Udshed.TeachingGrid.CoursCommuns.open({ ...filters }, () => {
                    if (Udshed.TeachingGrid.UtilsUi.isValideFilterForGrid(filters)) teaching_grid.refresh();
                });
            });
            // Glisser-déposer des cours entre UE.
            page.add_inner_button(__("Organiser les UE"), () => {
                if (grilleChoisie()) Udshed.TeachingGrid.Organiser.open(filters, teaching_grid.data, () => teaching_grid.refresh());
            });
            page.add_inner_button(__("Retirer un cours"), () => {
                if (grilleChoisie()) {
                    Udshed.TeachingGrid.Dialog.open_delete_course_dialog(filters, teaching_grid.courses_list(), () => teaching_grid.refresh());
                }
            });
        }

        function update_grid() {
            if (Udshed.TeachingGrid.UtilsUi.isValideFilterForGrid(filters)) {
                teaching_grid.load_data(filters);
            } else {
                teaching_grid.initData();
                teaching_grid.render_datatable();
            }
            Udshed.TeachingGrid.UtilsUi.update_page_actions(filters, btnExporter, btnImporter, canManageGrid);
        }

        const choisirClasse = (c) => Object.assign(filters, {
            niveau: c ? c.value : null, filiere: c ? c.filiere : null, faculty: c ? c.faculty : null,
        });
        const filtreClasse = Udshed.FiltreClasse.creer(page, {
            usage: "grille",
            premier: canManageGrid,
            change(c) {
                choisirClasse(c);
                update_grid();
            },
            pret(ctrl) {
                choisirClasse(ctrl.courante);
                update_grid();
            },
        });
        page.add_field({
            fieldtype: 'Select',
            label: 'Semestre',
            fieldname: 'semestre',
            options: [
                {value:'Semestre 1', label:'Semestre 1'},
                {value:'Semestre 2', label:'Semestre 2'},
            ],
            default: filters.semestre,
            change() {
                filters.semestre = this.get_value() || null;
                Udshed.FiltreClasse.retenirSemestre(filters.semestre);
                update_grid();
            }
        });
    });
}

// Vue de l'enseignant : ses cours, classe par classe (udshed/api/consultation.py : mes_cours).
function mes_cours(page, wrapper) {
    const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
    const API = "udshed.api.consultation.";
    page.set_title(__("Mes cours — grille d'enseignement"));
    let annee = (window.Udshed && Udshed.Session && Udshed.Session.annee()) || null;
    page.set_secondary_action(__("Télécharger (Excel)"), () =>
        window.open(`/api/method/${API}exporter_mes_cours?academic_year=${encodeURIComponent(annee || "")}`), "download");
    const $zone = $(`<div class="mes-cours-grille" style="padding:0 15px 30px"></div>`).appendTo($(wrapper).find(".page-content"));
    frappe.xcall(API + "mes_cours", annee ? { academic_year: annee } : {}).then((d) => {
        annee = d.annee;
        page.set_indicator(__("Année {0}", [annee]), "gray");
        if (!(d.classes || []).length) {
            $zone.html(`<div class="text-muted text-center" style="padding:40px">${__("Aucun cours ne vous est affecté pour {0}.", [esc(annee)])}</div>`);
            return;
        }
        d.classes.forEach((c) => {
            $zone.append(`<h4 style="margin:22px 15px 0;font-weight:600">${esc(c.classe.filiere_label)} — ${esc(c.classe.niveau_label)}</h4>`);
            c.semestres.forEach((s) => {
                const $cont = $(`<div></div>`).appendTo($zone);
                new Udshed.TeachingGrid.DataGrid(wrapper, false, {
                    container: $cont, titre: __("Grille d'enseignement - {0}", [s.semestre]),
                }).show_data(s);
            });
        });
    });
}
