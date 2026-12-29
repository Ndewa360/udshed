frappe.pages["planning-academique"].on_page_load = function (wrapper) {
    frappe.require([
        "/assets/udshed/css/planning_academique.css",
        "/assets/udshed/js/utils/utils.js",
        "/assets/udshed/js/planning_calendar/dialog_box.js",
        "/assets/udshed/js/planning_calendar/date_utils.js",
        "/assets/udshed/js/planning_calendar/planning_queries.js",
        "/assets/udshed/js/utils/utils_queries.js",
        "/assets/udshed/js/planning_calendar/ui.js",
        "/assets/udshed/js/utils/permission.js",
        "/assets/udshed/js/planning_calendar/saisie_rapide.js",
        "/assets/udshed/js/planning_calendar/grille_rapide.js",
        "/assets/udshed/js/udshed/filtre_classe.js"
    ]).then(async () => {
        const rawUserContext = await Udshed.UtilsQueries.get_data_of_user();
        const userContext = Udshed.Perms.normalizeUserContext(rawUserContext);
        const canPlan = Udshed.Perms.user_can_plan(userContext);
        const defaultScope = Udshed.Perms.default_planning_scope(userContext);

        let currentWeekStart = Udshed.DateUtils.getMonday(new Date());
        const page = frappe.ui.make_app_page({
            parent: wrapper,
            title: "Planning",
            single_column: true
        });

        let filters = {
            // Année de travail choisie dans le menu du profil (changer d'année recharge la page).
            academic_year: (Udshed.Session && Udshed.Session.annee()) || defaultScope.academic_year || null,
            faculty: defaultScope.faculty || null,
            filiere: defaultScope.filiere || null,
            niveau: defaultScope.niveau || null,
            teacher: defaultScope.teacher || null
        };
        if (!canPlan && !filters.teacher && userContext.teacher) filters.teacher = userContext.teacher;

        // Classe et semaine : celles de l'adresse (favori, lien, rafraîchissement), sinon la dernière consultée.
        const MEMOIRE = `udshed.planning.${frappe.session.user}`;
        const memoire = (() => {
            const url = new URLSearchParams(window.location.search);
            if (["faculte", "filiere", "niveau", "enseignant", "semaine"].some((k) => url.get(k))) {
                return { faculty: url.get("faculte"), filiere: url.get("filiere"), niveau: url.get("niveau"),
                         teacher: url.get("enseignant"), semaine: url.get("semaine") };
            }
            try { return JSON.parse(localStorage.getItem(MEMOIRE) || "null") || {}; } catch (e) { return {}; }
        })();
        const enseignantAutorise = (valeur) => Boolean(valeur) && (Udshed.Perms.is_admin(userContext) || canPlan
            || (userContext.roles || []).includes("Lecture"));
        // Filtre « Classe » commun (udshed/public/js/udshed/filtre_classe.js) : classe de l'adresse, sinon la
        // dernière choisie sur l'une des pages (planning, grille, fiches de cours, notes), sinon la première du
        // planificateur. Planning d'un enseignant consulté en dernier : pas de classe présélectionnée.
        const choisirClasse = (c) => Object.assign(filters, {
            niveau: c ? c.value : null, filiere: c ? c.filiere : null, faculty: c ? c.faculty : null,
        });
        choisirClasse(null);
        const vueEnseignant = enseignantAutorise(memoire.teacher) && !memoire.niveau;
        if (vueEnseignant) filters.teacher = memoire.teacher;
        if (memoire.semaine && !isNaN(new Date(memoire.semaine))) currentWeekStart = Udshed.DateUtils.getMonday(new Date(memoire.semaine));

        function retenirPosition() {
            const etat = { faculte: filters.faculty, filiere: filters.filiere, niveau: filters.niveau, enseignant: filters.teacher,
                           semaine: frappe.datetime.obj_to_str(currentWeekStart) };
            const params = new URLSearchParams();
            Object.entries(etat).forEach(([k, v]) => { if (v) params.set(k, v); });
            try {
                window.history.replaceState(window.history.state, "", `${window.location.pathname}?${params.toString()}`);
                localStorage.setItem(MEMOIRE, JSON.stringify({ faculty: filters.faculty, filiere: filters.filiere, niveau: filters.niveau,
                                                               teacher: filters.teacher, semaine: etat.semaine }));
            } catch (e) { /* stockage indisponible : sans effet sur la page */ }
        }

        let rapide = null;
        let academicYearMonths = [];
        let initializing = true;
        let filterRequest = 0;
        const defaultPeriods = await Udshed.PlanningQueries.loadCourseDefaultPeriod();
        let periods = [...defaultPeriods];
        // Créneaux réellement affichés (planning de la classe + créneaux d'autres plannings encore utilisés).
        let periodsAffiches = [...defaultPeriods];

        const grid_wrapper = $('<div id="planning-grid-wrapper"></div>');
        $(wrapper).append(grid_wrapper);
        grid_wrapper.html(Udshed.UI.show_calendar_hearder());
        $('<div id="planning-filter-hint" class="planning-filter-hint"></div>').prependTo(grid_wrapper);
        const filterHint = grid_wrapper.find("#planning-filter-hint");
        const calendar_zone = grid_wrapper.find("#planning_calendar .planning-grid");
        const monthPicker = grid_wrapper.find("#month-picker")[0];
        const weekSelect = grid_wrapper.find("#week-select")[0];

        async function resolvePeriods() {
            if (filters.niveau && filters.academic_year) {
                const loaded = await Udshed.PlanningQueries.loadCoursePeriod(
                    filters.niveau, currentWeekStart, filters.academic_year
                );
                if (loaded && loaded.length) return loaded;
            }
            return [...defaultPeriods];
        }

        async function loadPlanning(request) {
            periods = await resolvePeriods();
            if (request !== filterRequest) return;
            currentWeekStart = Udshed.DateUtils.syncSelectors(weekSelect, monthPicker, currentWeekStart, academicYearMonths);
            Udshed.DateUtils.updateWeekLabel(currentWeekStart);
            const [items, evenements] = await Promise.all([
                Udshed.PlanningQueries.fetchPlanningItems(filters, currentWeekStart),
                Udshed.PlanningQueries.fetchEvenements(filters, currentWeekStart),
            ]);
            if (request !== filterRequest) return;
            periodsAffiches = Udshed.UI.afficher_semaine(calendar_zone, items, periods, Boolean(filters.teacher), filters, userContext, evenements);
            if (rapide) rapide.apresRendu();
            retenirPosition();
            afficherStages(request);
        }

        // Après une saisie : la semaine est mise à jour sans écran de chargement ni rechargement des créneaux.
        async function recharger() {
            if (!Udshed.Utils.isValidFecthDataFilter(filters)) return;
            const request = ++filterRequest;
            const args = {
                academic_year: filters.academic_year, week_start: frappe.datetime.obj_to_str(currentWeekStart),
                filiere: filters.filiere || null, niveau: filters.niveau || null, teacher: filters.teacher || null,
            };
            let items = [], evenements = [];
            try {
                [items, evenements] = await Promise.all([
                    frappe.xcall("udshed.api.planning_calendar.get_week_planning", { ...args, faculty: filters.faculty || null }),
                    frappe.xcall("udshed.api.planning_calendar.evenements_semaine", args).catch(() => []),
                ]);
            } catch (err) {
                return refreshAll();
            }
            if (request !== filterRequest) return;
            const defilement = window.scrollY;
            periodsAffiches = Udshed.UI.afficher_semaine(calendar_zone, items || [], periods, Boolean(filters.teacher), filters, userContext, evenements || []);
            window.scrollTo(0, defilement);
            rapide.apresRendu();
            afficherStages(request);
        }

        // Période de stage de la classe pendant la semaine : bande au-dessus de la grille.
        // Les cours y sont refusés sauf séance « Autorisée pendant le stage ».
        async function afficherStages(request) {
            calendar_zone.find(".planning-stage-bande").remove();
            if (!filters.filiere || !filters.niveau || !filters.academic_year || filters.teacher) return;
            let stages = [];
            try {
                stages = await frappe.xcall("udshed.api.planning_calendar.periodes_stage", {
                    academic_year: filters.academic_year,
                    week_start: frappe.datetime.obj_to_str(currentWeekStart),
                    filiere: filters.filiere,
                    niveau: filters.niveau,
                });
            } catch (e) {
                return;
            }
            if (request !== filterRequest || !stages.length) return;
            const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
            const texte = stages.map((s) => __("{0} : en stage du {1} au {2}", [
                esc(s.libelle || s.type_travail || __("Stage")),
                frappe.datetime.str_to_user(s.date_debut), frappe.datetime.str_to_user(s.date_fin),
            ])).join("<br>");
            calendar_zone.prepend(`<div class="planning-stage-bande">${texte}
                <div class="small">${__("Les cours de la classe ne peuvent pas être programmés pendant le stage, sauf séance cochée « Autorisée pendant le stage ».")}</div></div>`);
        }

        async function updateExamLabel(request) {
            if (!filters.niveau || !filters.academic_year) {
                page.clear_indicator();
                return;
            }
            const planningType = await Udshed.PlanningQueries.getPlanningType(
                filters.niveau, currentWeekStart, filters.academic_year
            );
            if (request !== filterRequest) return;
            if (planningType === "Examen") page.set_indicator("Session d'examen", "orange");
            else page.clear_indicator();
        }

        function updateFilterHint() {
            if (Udshed.Utils.isValidFecthDataFilter(filters)) {
                filterHint.empty();
                return;
            }
            const lecteur = (userContext.roles || []).includes("Lecture");
            const message = (canPlan || lecteur)
                ? "Sélectionnez une classe ou un enseignant pour afficher le planning."
                : "Sélectionnez un enseignant pour afficher votre planning.";
            filterHint.html(`<div class="planning-filter-hint-text">${message}</div>`);
        }

        async function updateAcademicYearMonths() {
            academicYearMonths = await Udshed.PlanningQueries.loadAcademicYearMonths(filters.academic_year);
            Udshed.DateUtils.initMonthPicker(monthPicker, academicYearMonths);
            currentWeekStart = Udshed.DateUtils.clampWeekStart(currentWeekStart, academicYearMonths);
            Udshed.DateUtils.syncSelectors(weekSelect, monthPicker, currentWeekStart, academicYearMonths);
        }

        async function refreshAll() {
            if (initializing) return;
            const request = ++filterRequest;
            updateFilterHint();
            Udshed.UI.update_page_actions(filters, btnExportPDF, btnEnvoiMail);
            await loadPlanning(request);
            await updateExamLabel(request);
        }

        function applyUserRestrictions() {
            if (Udshed.Perms.is_admin(userContext)) return;
            if (!canPlan && userContext.teacher) page.fields_dict.teacher.$input.prop("disabled", true);
        }

        let btnExportPDF = page.set_primary_action("Exporter en PDF", () => {
            if (!Udshed.Utils.isValidFecthDataFilter(filters)) return;
            const params = encodeURIComponent(JSON.stringify({
                ...filters,
                week_start: frappe.datetime.obj_to_str(currentWeekStart)
            }));
            window.open(`/api/method/udshed.www.planning_pdf.download_planning_pdf?filters=${params}`);
        });

        let btnEnvoiMail = page.set_secondary_action("Envoyer par mail", () => {
            if (!Udshed.Utils.isValidFecthDataFilter(filters)) return;
            Udshed.Dialogs.openSendPlanningDialog(
                { ...filters, week_start: frappe.datetime.obj_to_str(currentWeekStart) },
                userContext,
                () => {}
            );
        });

        const btnSallesLibres = $(`
            <button class="btn btn-default btn-sm" id="rooms-availability" title="${__("Voir les salles libres par bâtiment")}">
                ${__("Salles libres")}
            </button>
        `).prependTo(page.page_actions);
        btnSallesLibres.on("click", () => {
            Udshed.Dialogs.openRoomsAvailabilityDialog(new Date(currentWeekStart), periods);
        });

        $(`<button class="btn btn-default btn-sm" title="${__("Raccourcis clavier et gestes de la souris")}">${__("Raccourcis")} <kbd>?</kbd></button>`)
            .prependTo(page.page_actions).on("click", () => rapide && rapide.aide());

        if (canPlan) {
            $(`<button class="btn btn-default btn-sm" title="${__("Poser une séance d'un clic dans plusieurs cases : la séance de la case sélectionnée, sinon une séance à choisir")}">🖌 ${__("Pinceau")} <kbd>P</kbd></button>`)
                .prependTo(page.page_actions).on("click", () => rapide && rapide.basculerPinceau());
            const btnDupliquer = $(`
                <button class="btn btn-default btn-sm" id="duplicate-week" title="${__("Copier le planning d'une semaine vers la semaine affichée")}">
                    ${__("Dupliquer une semaine")}
                </button>
            `).prependTo(page.page_actions);
            btnDupliquer.on("click", () => {
                if (!Udshed.Perms.user_can_edit_planning_cell(filters, userContext)) {
                    Udshed.Messages.warning(__("Vous n'avez pas le droit de modifier le planning de cette classe."));
                    return;
                }
                Udshed.Dialogs.openDuplicateWeekDialog({ ...filters }, new Date(currentWeekStart), refreshAll);
            });
        }

        const filtreClasse = Udshed.FiltreClasse.creer(page, {
            usage: "planning",
            initial: new URLSearchParams(window.location.search).get("niveau"),
            vide: vueEnseignant,
            premier: canPlan,
            change(c) {
                if (page._planning_filter_sync) return;
                choisirClasse(c);
                refreshAll();
            },
        });

        page.add_field({
            fieldtype: "Link",
            label: "Enseignant",
            fieldname: "teacher",
            options: "Teacher",
            default: filters.teacher,
            change() {
                if (page._planning_filter_sync) return;
                filters.teacher = this.get_value() || null;
                refreshAll();
            }
        });

        applyUserRestrictions();
        await filtreClasse.pret;
        if (filtreClasse.courante) {
            choisirClasse(filtreClasse.courante);
            if (canPlan || (userContext.roles || []).includes("Lecture") || Udshed.Perms.is_admin(userContext)) {
                filters.teacher = null;
                page.fields_dict.teacher.set_input("");
            }
        }
        await updateAcademicYearMonths();
        initializing = false;
        await refreshAll();

        grid_wrapper.on("click", "#prev-week", async () => {
            currentWeekStart = Udshed.DateUtils.clampWeekStart(
                Udshed.DateUtils.addDays(currentWeekStart, -7),
                academicYearMonths
            );
            await refreshAll();
        });
        grid_wrapper.on("click", "#next-week", async () => {
            currentWeekStart = Udshed.DateUtils.clampWeekStart(
                Udshed.DateUtils.addDays(currentWeekStart, 7),
                academicYearMonths
            );
            await refreshAll();
        });
        grid_wrapper.on("click", "#today-week", async () => {
            currentWeekStart = Udshed.DateUtils.clampWeekStart(
                Udshed.DateUtils.getMonday(new Date()),
                academicYearMonths
            );
            await refreshAll();
        });
        grid_wrapper.on("change", "#month-picker", async function () {
            const selectedMonth = Udshed.DateUtils.parseMonthValue(this.value);
            if (!selectedMonth) return;
            currentWeekStart = Udshed.DateUtils.getFirstWeekInsideMonth(selectedMonth.year, selectedMonth.month);
            // Mois commençant en fin de semaine (ex. dimanche 1er novembre 2026) : cette semaine est rattachée
            // au mois précédent et le sélecteur y revenait ; on ouvre la suivante.
            if (Udshed.DateUtils.getWeekMonth(currentWeekStart).month !== selectedMonth.month) {
                currentWeekStart = Udshed.DateUtils.addDays(currentWeekStart, 7);
            }
            await refreshAll();
        });
        grid_wrapper.on("change", "#week-select", async function () {
            const value = Number(this.value);
            if (Number.isFinite(value)) currentWeekStart = new Date(value);
            await refreshAll();
        });
        // Clic sur une case, clavier, glisser-déposer, pinceau, copier-coller, annulation (grille_rapide.js).
        rapide = Udshed.GrilleRapide.installer({
            wrapper: grid_wrapper,
            zone: calendar_zone,
            userContext,
            filters: () => filters,
            semaine: () => currentWeekStart,
            periodes: () => periodsAffiches,
            recharger,
            semainePrecedente: () => grid_wrapper.find("#prev-week").trigger("click"),
            semaineSuivante: () => grid_wrapper.find("#next-week").trigger("click"),
            aujourdhui: () => grid_wrapper.find("#today-week").trigger("click"),
        });
        rapide.apresRendu();
    });
};
