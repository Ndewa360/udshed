window.Udshed = window.Udshed || {};

window.Udshed.Dialogs = {
    _check_edit(filter, userContext) {
        if (!Udshed.Perms || !Udshed.Perms.user_can_edit_planning_cell) return true;
        return Udshed.Perms.user_can_edit_planning_cell(filter, userContext);
    },

    _error(err, title) {
        return Udshed.Messages.error(err, title);
    },

    // Valeur = libellé canonique stocké en base ; seul le libellé est traduit.
    // Traduire la valeur casserait les conflits, le CSS et les patchs de normalisation.
    _type_options() {
        return [
            "Cours Magistral (CM)",
            "Traveaux Pratiques (TP)",
            "Traveaux Dirigés (TD)",
            "Controlle Continue (CC)",
            "Examen de session normal",
            "Examen de rattrapage",
            // Travail personnel : ni enseignant ni salle à réserver (aucun conflit de salle).
            "Travail Personnel (TPE)",
            // Stage : cours marqué « Est un stage » ; le serveur impose ce type.
            "Stage"
        ].map((value) => ({ value, label: __(value) }));
    },

    _session_type(type) {
        const valeur = type || "";
        if (valeur.includes("CC") || valeur.includes("Controlle Continue")) return "Controlle Continue (CC)";
        if (valeur.toLowerCase().includes("rattrapage")) return "Examen de rattrapage";
        if (valeur.includes("Examen de session normal")) return "Examen de session normal";
        return null;
    },

    // Séance programmée pendant une période de stage de la classe (refusée sinon).
    _stage_field(defaultValue) {
        return {
            fieldtype: "Check",
            label: __("Autorisée pendant le stage"),
            fieldname: "pendant_stage",
            default: defaultValue ? 1 : 0,
            description: __("À cocher seulement si la classe est en stage à cette date (visite, regroupement…).")
        };
    },

    // Un cours marqué « Est un stage » impose le type « Stage » : on le sélectionne et on
    // verrouille le champ (le serveur le force de toute façon, inutile de le choisir).
    _apply_stage_type(dialog) {
        const cours = dialog.get_value("cours");
        if (!cours) {
            dialog.set_df_property("course_type", "read_only", 0);
            return;
        }
        frappe.db.get_value("Teaching Unit", cours, "est_un_stage").then((r) => {
            if (dialog.get_value("cours") !== cours) return; // réponse obsolète
            const estStage = !!(r && r.message && r.message.est_un_stage);
            if (estStage) {
                dialog.set_value("course_type", "Stage");
            } else if (dialog.get_value("course_type") === "Stage") {
                dialog.set_value("course_type", "");
            }
            dialog.set_df_property("course_type", "read_only", estStage ? 1 : 0);
            dialog.refresh();
        }).catch(() => dialog.set_df_property("course_type", "read_only", 0));
    },

    _mode_options() {
        return ["En présentiel", "En ligne", "Hybride"];
    },

    // Matériel pédagogique utilisé par la séance (libre sur ce créneau ; udshed/utils/materiel.py).
    _materiel_field(day, half_day, planning_item, defaultValue) {
        return {
            fieldtype: "MultiSelectList",
            label: __("Matériel pédagogique"),
            fieldname: "materiels",
            default: defaultValue || [],
            description: __("Vidéoprojecteur, rallonge… seulement le matériel encore libre sur ce créneau."),
            get_data(txt) {
                return frappe.xcall("udshed.api.planning_calendar.materiels_disponibles", {
                    day_of_week: frappe.datetime.obj_to_str(day), half_day, planning_item: planning_item || null
                }).then((rows) => (rows || [])
                    .filter((r) => r.restant > 0 || (defaultValue || []).includes(r.value))
                    .filter((r) => !txt || (r.label + " " + r.description).toLowerCase().includes(txt.toLowerCase()))
                    .map((r) => ({ value: r.value, label: r.label, description: r.description })));
            }
        };
    },

    _teacher_field(defaultValue) {
        return {
            fieldtype: "Link",
            label: __("Enseignant de la séance"),
            fieldname: "enseignant",
            options: "Teacher",
            default: defaultValue || null,
            description: __("Vide : les enseignants de l'UE. Permet d'affecter un remplaçant à cette séance.")
        };
    },

    _room_field(defaultValue) {
        return {
            fieldtype: "Select",
            label: __("Salle"),
            fieldname: "salle",
            default: defaultValue || null,
            depends_on: 'eval:doc.mode!="En ligne" && !(doc.course_type || "").includes("TPE") && doc.course_type!="Stage"'
        };
    },

    _building_field(defaultValue, salleFieldName) {
        return {
            fieldtype: "Link",
            label: __("Batiment"),
            fieldname: "batiment",
            options: "Building",
            default: defaultValue || null,
            depends_on: 'eval:doc.mode!="En ligne" && !(doc.course_type || "").includes("TPE") && doc.course_type!="Stage"',
            change() {
                const dialog = cur_dialog;
                Udshed.UtilsQueries.loadRooms(this.get_value(), dialog.fields_dict[salleFieldName], (rooms) => {
                    dialog.fields_dict[salleFieldName].df.options = rooms || [];
                    dialog.fields_dict[salleFieldName].refresh();
                });
            }
        };
    },

    // Champs communs aux fenêtres de séance ; la salle se charge avec sa disponibilité (Udshed.PlanningSaisie).
    _champs_seance(filter, day, half_day, v, item) {
        const sansChangement = (f) => ({ ...f, change: null });
        const champs = [
            {
                fieldtype: "Link",
                label: __("Cours"),
                fieldname: "cours",
                options: "Teaching Unit",
                get_query() {
                    // Le cours de la séance ouverte reste proposé (cours lié, vue par enseignant…).
                    return { query: "udshed.api.planning_saisie.cours_query", filters: { ...filter, courant: (item && item.cours) || v.cours || null } };
                },
                // Un cours marqué « Est un stage » impose le type « Stage ».
                change() { if (cur_dialog) Udshed.Dialogs._apply_stage_type(cur_dialog); },
                reqd: 1,
                default: v.cours || null
            },
            { fieldtype: "HTML", fieldname: "aide" },
            {
                fieldtype: "Select",
                label: __("Type"),
                fieldname: "course_type",
                options: this._type_options(),
                default: v.course_type || null,
                reqd: 1,
                change() { if (cur_dialog) cur_dialog.refresh(); }
            },
            {
                fieldtype: "Select",
                label: __("Mode"),
                fieldname: "mode",
                options: this._mode_options(),
                default: v.mode || "En présentiel",
                reqd: 1,
                change() { if (cur_dialog) cur_dialog.refresh(); }
            },
            this._teacher_field(v.enseignant),
            sansChangement(this._building_field(v.batiment, "salle")),
            this._room_field(v.salle),
        ];
        if (day) champs.push(this._materiel_field(day, half_day, item ? item.name : null, v.materiels || []));
        champs.push(this._stage_field(v.pendant_stage));
        if (day) champs.push({ fieldtype: "HTML", fieldname: "verif" });
        return champs;
    },

    _valeurs_seance(values) {
        return {
            cours: values.cours,
            course_type: values.course_type,
            mode: values.mode,
            enseignant: values.enseignant || null,
            batiment: values.batiment || null,
            salle: values.salle || null,
            pendant_stage: values.pendant_stage ? 1 : 0,
        };
    },

    /**
     * Nouvelle séance sur une case.
     * options.valeurs : valeurs de départ (« Créer et continuer », coller) ;
     * options.suivante(valeurs) : après « Créer et continuer », ouvre la case libre suivante ;
     * options.pinceau(valeurs) : fenêtre du mode pinceau (sans case : on choisit seulement la séance à poser).
     * callback({type: "creation", name, valeurs}) après chaque création.
     */
    openCreatePlanningDialog(filter, day, half_day, halfLibelle, userContext, callback, options = {}) {
        if (!this._check_edit(filter, userContext)) {
            Udshed.Messages.warning(__("Vous n'avez pas le droit de modifier ce créneau."));
            return;
        }
        const missing = [
            ["academic_year", __("année académique")],
            ["faculty", __("faculté")],
            ["filiere", __("filière")],
            ["niveau", __("niveau")]
        ].find(([key]) => !filter[key]);
        if (missing) {
            Udshed.Messages.validation(
                __("Veuillez sélectionner une {0} avant de créer une planification.", [missing[1]]),
                __("Filtre requis")
            );
            return;
        }
        const pinceau = typeof options.pinceau === "function";
        const valeurs = options.valeurs || {};
        const periodLabel = halfLibelle ? `(${halfLibelle})` : "";
        const titre = pinceau
            ? __("Mode pinceau : séance à poser")
            : __("Nouvelle planification du {0} {1}", [day.toLocaleDateString("fr-FR", { weekday: "long", day: "2-digit", month: "long" }), periodLabel]);
        const fields = this._champs_seance(filter, pinceau ? null : day, half_day, valeurs, null);
        if (pinceau) {
            fields.unshift({ fieldtype: "HTML", options: `<p class="text-muted small">${__("Choisissez la séance, puis cliquez les cases vides où la poser : chaque clic crée la séance, sans fenêtre. Échap ou P pour arrêter.")}</p>` });
        }
        const creer = (values, continuer) => frappe.call({
            method: "udshed.api.planning_calendar.create_planning",
            freeze: true,
            freeze_message: __("Nouvelle planification en cours..."),
            args: {
                academic_year: filter.academic_year,
                ...this._valeurs_seance(values),
                day_of_week: frappe.datetime.obj_to_str(day),
                half_day: half_day,
                filiere: filter.filiere,
                niveau: filter.niveau,
                materiels: JSON.stringify(values.materiels || [])
            },
            callback: (r) => {
                dialog.hide();
                const name = r.message && r.message.data && r.message.data.name;
                const v = this._valeurs_seance(values);
                if (typeof callback === "function") callback({ type: "creation", name, valeurs: v });
                if (continuer && typeof options.suivante === "function") options.suivante(v);
            },
            error: (err) => window.Udshed.Dialogs._error(err, __("Échec de planification"))
        });
        const dialog = new frappe.ui.Dialog({
            title: titre,
            fields: fields,
            primary_action_label: pinceau ? __("Activer le pinceau") : __("Créer"),
            primary_action(values) {
                if (pinceau) {
                    dialog.hide();
                    options.pinceau(Udshed.Dialogs._valeurs_seance(values));
                    return;
                }
                creer(values, false);
            }
        });
        if (!pinceau && typeof options.suivante === "function") {
            dialog.set_secondary_action_label(__("Créer et continuer"));
            dialog.set_secondary_action(() => {
                const values = dialog.get_values();
                if (values) creer(values, true);
            });
        }
        dialog.show();
        if (window.Udshed.PlanningSaisie) {
            Udshed.PlanningSaisie.assister(dialog, { filter, day: pinceau ? null : day, half: half_day, proposer: !options.valeurs });
        }
        this._apply_stage_type(dialog);
    },

    /**
     * Modifier une séance. options.pinceau(valeurs) : bouton « Pinceau » — poser cette séance (telle qu'affichée
     * dans la fenêtre) sur d'autres cases.
     */
    openEditPlanningDialog(filter, day, half_day, halfLibelle, course, userContext, callback, options = {}) {
        if (!this._check_edit(filter, userContext)) {
            Udshed.Messages.warning(__("Vous n'avez pas le droit de modifier ce créneau."));
            return;
        }
        const item = course.item || {};
        const valeurs = {
            cours: item.cours, course_type: item.type, mode: item.mode || "En présentiel", enseignant: item.enseignant_id,
            batiment: item.batiment_name || item.batiment, salle: item.salle_name || item.salle,
            pendant_stage: item.pendant_stage, materiels: item.materiels_ids || [],
        };
        const champsSeance = this._champs_seance(filter, day, half_day, valeurs, item);
        const verif = champsSeance.pop();  // contrôle en direct : affiché en bas de la fenêtre
        const dialog = new frappe.ui.Dialog({
            title: __("Modifier la planification"),
            fields: [
                ...champsSeance,
                {
                    // Pointage : par défaut la séance est pointée « Fait » automatiquement
                    // le dimanche à 23 h. Un choix explicite fige le statut.
                    fieldtype: "Select",
                    label: __("Statut de la séance"),
                    fieldname: "statut",
                    options: [
                        { value: "auto", label: __("Planifiée — pointée « Fait » automatiquement dimanche 23 h") },
                        { value: "Fait", label: __("Fait") },
                        { value: "Non fait", label: __("Non faite — ne pas pointer automatiquement") },
                        { value: "Annulée", label: __("Annulée — libère le créneau") }
                    ],
                    default: item.pointage_manuel ? (item.status || "Non fait")
                        : (item.status === "Annulée" ? "Annulée" : "auto")
                },
                verif
            ],
            primary_action_label: __("Mettre à jour"),
            primary_action(values) {
                frappe.call({
                    method: "udshed.api.planning_calendar.update_planning",
                    freeze: true,
                    freeze_message: __("Mise à jour du planning en cours..."),
                    args: {
                        planning_item_name: item.name,
                        academic_year: filter.academic_year,
                        cours: values.cours,
                        course_type: values.course_type,
                        mode: values.mode,
                        enseignant: values.enseignant || null,
                        batiment: values.batiment || null,
                        salle: values.salle || null,
                        day_of_week: frappe.datetime.obj_to_str(day),
                        half_day: half_day,
                        filiere: filter.filiere || null,
                        niveau: filter.niveau || null,
                        statut: values.statut || null,
                        pendant_stage: values.pendant_stage ? 1 : 0,
                        materiels: JSON.stringify(values.materiels || [])
                    },
                    callback: () => {
                        dialog.hide();
                        Udshed.Messages.success(__("Planning mis à jour."));
                        if (typeof callback === "function") callback({ type: "modification", name: item.name });
                    },
                    error: (err) => window.Udshed.Dialogs._error(err, __("Échec de modification"))
                });
            }
        });
        dialog.$wrapper.find(".modal-footer").prepend(`
            <button class="btn btn-danger btn-delete-planning">
                <i class="fa fa-trash"></i> Supprimer
            </button>
        `);
        dialog.$wrapper.find(".btn-delete-planning").on("click", () => {
            Udshed.Messages.confirm(__("Voulez-vous vraiment supprimer ce planning ?"), () => {
                Udshed.PlanningQueries.deletePlanning(item.name, (r) => {
                    dialog.hide();
                    if (typeof callback === "function") callback({ type: "suppression", name: item.name, instantane: r && r.instantane });
                }, filter);
            });
        });
        if (typeof options.pinceau === "function") {
            dialog.$wrapper.find(".modal-footer").prepend(`<button class="btn btn-default btn-pinceau" title="${__("Poser cette séance sur d'autres cases vides, un clic par case")}">🖌 ${__("Pinceau")}</button>`);
            dialog.$wrapper.find(".btn-pinceau").on("click", () => {
                const v = Udshed.Dialogs._valeurs_seance(dialog.get_values(true) || {});
                if (!v.cours) return Udshed.Messages.info(__("Choisissez d'abord le cours."));
                dialog.hide();
                options.pinceau({ ...v, filiere: item.filiere, niveau: item.niveau,
                    libelle: v.cours === item.cours ? (item.intitule_label || item.course_label) : null });
            });
        }
        // Même séance chaque semaine jusqu'à une date (udshed/api/planning_saisie.py : repeter).
        if (window.Udshed.PlanningSaisie) {
            dialog.$wrapper.find(".modal-footer").prepend(`<button class="btn btn-default btn-repeter"><i class="fa fa-repeat"></i> ${__("Répéter chaque semaine")}</button>`);
            dialog.$wrapper.find(".btn-repeter").on("click", () => {
                dialog.hide();
                Udshed.PlanningSaisie.openRepeter(item, filter, callback);
            });
        }
        // Feuille de présence de la séance (modèle éditable) et cahier de texte (udshed/utils/cahier_texte.py).
        dialog.$wrapper.find(".modal-footer").prepend(`
            <button class="btn btn-default btn-feuille-presence"><i class="fa fa-print"></i> ${__("Feuille de présence")}</button>
            <button class="btn btn-default btn-cahier-texte"><i class="fa fa-book"></i> ${__("Cahier de texte")}</button>
        `);
        dialog.$wrapper.find(".btn-feuille-presence").on("click", () =>
            window.open(`/api/method/udshed.utils.cahier_texte.feuille_presence?planning_item=${encodeURIComponent(item.name)}`));
        dialog.$wrapper.find(".btn-cahier-texte").on("click", () => {
            dialog.hide();
            Udshed.Dialogs.openCahierTexte(item.name);
        });
        if (this._session_type(item.type)) {
            dialog.$wrapper.find(".modal-footer").prepend(`
                <button class="btn btn-default btn-saisie-notes"><i class="fa fa-pencil"></i> ${__("Saisir les notes")}</button>
            `);
            dialog.$wrapper.find(".btn-saisie-notes").on("click", () => {
                dialog.hide();
                Udshed.Dialogs.openGradeEntryDialog(item.name);
            });
        }
        dialog.show();
        if (window.Udshed.PlanningSaisie) {
            Udshed.PlanningSaisie.assister(dialog, { filter, day, half: half_day, planning_item: item.name, proposer: false });
        }
        this._apply_stage_type(dialog);
    },

    // Cahier de texte et compte rendu d'une séance (enseignant, coordination, décanat).
    openCahierTexte(planning_item, callback) {
        frappe.xcall("udshed.utils.cahier_texte.seance", { planning_item }).then((s) => {
            const visa = s.cahier_vise_par
                ? __("Visé par {0} le {1}", [s.vise_par_nom, frappe.datetime.str_to_user(s.cahier_vise_le)])
                : (s.cahier_rempli_par ? __("Rempli par {0} — non visé", [s.rempli_par_nom]) : __("Non rempli"));
            const d = new frappe.ui.Dialog({
                title: __("Cahier de texte — {0}", [s.intitule || s.cours]),
                size: "large",
                fields: [
                    { fieldtype: "HTML", options: `<p class="text-muted">${frappe.utils.escape_html(frappe.datetime.str_to_user(s.date))}
                        · ${frappe.utils.escape_html(s.horaire || "")} · ${frappe.utils.escape_html(s.type || "")}<br>${frappe.utils.escape_html(visa)}</p>` },
                    { fieldtype: "Text", fieldname: "contenu", label: __("Contenu de la séance"), reqd: 1, default: s.cahier_contenu },
                    { fieldtype: "Small Text", fieldname: "travaux", label: __("Travaux donnés aux étudiants"), default: s.cahier_travaux },
                    { fieldtype: "Text", fieldname: "compte_rendu", label: __("Compte rendu (déroulement, difficultés, observations)"),
                      default: s.compte_rendu }
                ],
                primary_action_label: __("Enregistrer"),
                primary_action(v) {
                    frappe.xcall("udshed.utils.cahier_texte.enregistrer", { planning_item, ...v }).then(() => {
                        d.hide();
                        frappe.show_alert({ message: __("Cahier de texte enregistré."), indicator: "green" });
                        if (typeof callback === "function") callback();
                    });
                }
            });
            if (s.peut_viser && s.cahier_contenu && !s.cahier_vise_par) {
                d.set_secondary_action_label(__("Viser"));
                d.set_secondary_action(() => frappe.xcall("udshed.utils.cahier_texte.viser", { planning_item }).then(() => {
                    d.hide();
                    frappe.show_alert({ message: __("Cahier visé."), indicator: "green" });
                    if (typeof callback === "function") callback();
                }));
            }
            d.show();
        });
    },

    // Saisie des notes depuis une séance CC / examen (udshed/api/planning_grade_entry.py).
    openGradeEntryDialog(planning_item) {
        frappe.xcall("udshed.api.planning_grade_entry.get_students_for_grade_entry",
            { planning_item_name: planning_item }).then((data) => {
            const p = data.planning || {};
            if (!p.session_type) {
                Udshed.Messages.warning(__("Cette séance ne correspond pas à une session de notes."));
                return;
            }
            const champ = p.session_type === "Controlle Continue (CC)" ? "note_cc"
                : p.session_type === "Examen de rattrapage" ? "note_examen_rattrapage" : "note_examen";
            const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
            const rows = (data.students || []).map((s) => `
                <tr data-student="${esc(s.student)}">
                    <td>${esc(s.matricule)}</td><td>${esc(s.nom)}</td>
                    <td><input type="number" class="form-control input-sm grade-note" step="0.01" min="0" max="20"
                        value="${s[champ] === null || s[champ] === undefined ? "" : esc(s[champ])}"></td>
                </tr>`).join("");
            const d = new frappe.ui.Dialog({
                title: __("Saisie des notes — {0}", [p.intitule_cours]),
                size: "large",
                fields: [
                    { fieldtype: "HTML", fieldname: "notes_html", options: rows
                        ? `<table class="table table-sm"><thead><tr><th>${__("Matricule")}</th><th>${__("Étudiant")}</th>
                            <th>${__("Note / 20")}</th></tr></thead><tbody>${rows}</tbody></table>`
                        : `<div class="text-muted">${__("Aucun étudiant inscrit à cette UE.")}</div>` }
                ],
                primary_action_label: __("Enregistrer"),
                primary_action() {
                    const grades = [];
                    d.$wrapper.find("tr[data-student]").each(function () {
                        const valeur = $(this).find(".grade-note").val();
                        if (valeur !== "" && valeur !== null && valeur !== undefined) {
                            grades.push({ student: $(this).data("student"), note: Number(valeur) });
                        }
                    });
                    if (!grades.length) { d.hide(); return; }
                    frappe.xcall("udshed.api.planning_grade_entry.save_bulk_grades",
                        { planning_item_name: planning_item, grades: JSON.stringify(grades) }).then((r) => {
                        d.hide();
                        if ((r.errors || []).length) {
                            Udshed.Messages.warning(__("{0} note(s) enregistrée(s), {1} erreur(s).", [r.saved, r.errors.length]));
                        } else {
                            Udshed.Messages.success(__("{0} note(s) enregistrée(s).", [r.saved]));
                        }
                    });
                }
            });
            d.show();
        });
    },

    openDuplicateWeekDialog(filter, currentWeekStart, callback) {
        if (!filter.academic_year || !filter.filiere || !filter.niveau) {
            Udshed.Messages.validation(__("Sélectionnez l'année, la filière et le niveau de la classe à dupliquer."), __("Filtre requis"));
            return;
        }
        let d = null;
        const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
        const lundi = (date) => frappe.datetime.obj_to_str(Udshed.DateUtils.getMonday(date));
        const cible = new Date(currentWeekStart);
        const source = new Date(currentWeekStart);
        source.setDate(source.getDate() - 7);
        const ETATS = {
            libre: ["#e8f5e9", __("Libre")],
            occupe_commun: ["#e3f2fd", __("Tronc commun / cours lié")],
            occupe: ["#eceff1", __("Déjà occupé")],
            a_creer: ["#c8e6c9", __("Sera dupliqué")],
            sans_salle: ["#fff3e0", __("Dupliqué sans salle")],
            evenement: ["#fef3c7", __("Événement")],
        };
        const ACTIONS = {
            a_creer: ["green", __("À créer")],
            sans_salle: ["orange", __("Sans salle")],
            deja_planifiee: ["blue", __("Déjà planifiée (commun)")],
            conflit: ["red", __("Créneau occupé")],
            ignoree: ["gray", __("Ignorée")],
        };
        const args = () => ({
            academic_year: filter.academic_year,
            filiere: filter.filiere,
            niveau: filter.niveau,
            semaine_source: d.get_value("semaine_source"),
            semaine_cible: d.get_value("semaine_cible"),
            inclure_evaluations: d.get_value("inclure_evaluations") ? 1 : 0,
        });

        const rendre = (data) => {
            const s = data.stats;
            const legende = Object.values(ETATS).map(([c, l]) => `<span style="background:${c};padding:2px 8px;border-radius:4px;margin-right:6px">${l}</span>`).join("");
            const recap = `
                <table class="table table-bordered table-sm" style="font-size:12px">
                    <thead><tr><th></th>${data.jours.map((j) => `<th>${esc(j)}</th>`).join("")}</tr></thead>
                    <tbody>${data.recapitulatif.map((ligne) => `
                        <tr><th style="white-space:nowrap">${esc(ligne.libelle)}<br><small class="text-muted">${esc(ligne.heures)}</small></th>
                        ${ligne.jours.map((c) => {
                            const [couleur, label] = ETATS[c.etat] || ["#fff", c.etat];
                            return `<td style="background:${couleur}" title="${esc(label)}">${esc(c.texte) || `<span class="text-muted">${label}</span>`}</td>`;
                        }).join("")}</tr>`).join("")}
                    </tbody>
                </table>`;
            const seances = data.seances.length ? `
                <table class="table table-sm">
                    <thead><tr><th>${__("Séance")}</th><th>${__("Cible")}</th><th>${__("Action")}</th></tr></thead>
                    <tbody>${data.seances.map((e) => {
                        const [couleur, label] = ACTIONS[e.action] || ["gray", e.action];
                        return `<tr><td>${esc(e.intitule)} <small class="text-muted">${esc(e.type)}</small>${e.commun ? ` <span class="indicator-pill blue">${__("commun")}</span>` : ""}</td>
                            <td>${esc(e.jour)} ${esc(e.date)}</td>
                            <td><span class="indicator-pill ${couleur}">${label}</span>${e.motif ? `<div class="small text-muted">${esc(e.motif)}</div>` : ""}</td></tr>`;
                    }).join("")}</tbody>
                </table>` : `<div class="text-muted">${__("Aucune séance dans la semaine source.")}</div>`;
            return `
                <div class="alert alert-info small">
                    ${__("{0} séance(s) à créer, {1} sans salle, {2} déjà planifiée(s) en commun, {3} en conflit, {4} ignorée(s).",
                        [s.a_creer, s.sans_salle, s.deja_planifiees, s.conflits, s.ignorees])}<br>
                    ${__("Semaine cible : {0} créneau(x) libre(s), {1} occupé(s) par un tronc commun / cours lié, {2} occupé(s) par d'autres cours.",
                        [s.creneaux_libres, s.creneaux_tronc_commun, s.creneaux_occupes])}
                </div>
                <h6>${__("Récapitulatif de la semaine cible")}</h6><div class="mb-2">${legende}</div>${recap}
                <h6>${__("Séances de la semaine source")}</h6>${seances}`;
        };

        let analyse = null;
        const previsualiser = () => frappe.call({
            method: "udshed.api.planning_duplication.previsualiser_duplication",
            args: args(),
            freeze: true,
            freeze_message: __("Analyse des créneaux..."),
            callback: (r) => {
                analyse = r.message;
                d.fields_dict.apercu.$wrapper.html(rendre(analyse));
                const n = analyse.stats.a_creer + analyse.stats.sans_salle;
                d.set_primary_action(n ? __("Dupliquer {0} séance(s)", [n]) : __("Rien à dupliquer"), n ? dupliquer : () => {});
            },
            error: (err) => Udshed.Messages.error(err, __("Analyse impossible")),
        });
        const dupliquer = () => frappe.call({
            method: "udshed.api.planning_duplication.dupliquer_semaine",
            type: "POST",
            args: args(),
            freeze: true,
            freeze_message: __("Duplication en cours..."),
            callback: (r) => {
                const res = r.message || {};
                d.hide();
                if ((res.echecs || []).length) {
                    Udshed.Messages.warning(__("{0} séance(s) dupliquée(s), {1} non créée(s) (créneau pris entre-temps).", [res.creees, res.echecs.length]));
                } else {
                    Udshed.Messages.success(__("{0} séance(s) dupliquée(s).", [res.creees]));
                }
                const aReattribuer = res.sans_salle || [];
                if (aReattribuer.length) {
                    const liste = aReattribuer.map((e) => `${e.intitule} (${e.date})`).join(", ");
                    Udshed.Messages.warning(__("{0} séance(s) créée(s) sans salle, à réattribuer : {1}",
                        [aReattribuer.length, liste]));
                }
                if (typeof callback === "function") callback();
            },
            error: (err) => Udshed.Messages.error(err, __("Duplication impossible")),
        });

        const reinit = () => {
            if (!d) return; // change déclenché pendant la construction du dialogue
            analyse = null;
            d.fields_dict.apercu.$wrapper.empty();
            d.set_primary_action(__("Prévisualiser"), previsualiser);
        };
        d = new frappe.ui.Dialog({
            title: __("Dupliquer le planning d'une semaine"),
            size: "extra-large",
            fields: [
                { fieldtype: "Date", fieldname: "semaine_source", label: __("Semaine à copier (n'importe quel jour)"), reqd: 1, default: lundi(source), change: reinit },
                { fieldtype: "Column Break" },
                { fieldtype: "Date", fieldname: "semaine_cible", label: __("Semaine de destination"), reqd: 1, default: lundi(cible), change: reinit },
                { fieldtype: "Column Break" },
                { fieldtype: "Check", fieldname: "inclure_evaluations", label: __("Inclure CC et examens"), default: 0, change: reinit },
                { fieldtype: "Section Break" },
                { fieldtype: "HTML", fieldname: "apercu" },
            ],
            primary_action_label: __("Prévisualiser"),
            primary_action: previsualiser,
        });
        d.show();
    },

    openSendPlanningDialog(filter, userContext, callback) {
        if (!Udshed.Utils.isValidFecthDataFilter(filter)) {
            Udshed.Messages.warning(__("Sélectionnez une filière et un niveau, ou un enseignant, avant l'envoi."));
            return;
        }
        const escapeHtml = (value) => frappe.utils.escape_html(String(value === null || value === undefined ? "" : value));
        const dialog = new frappe.ui.Dialog({
            title: __("Envoi du planning par mail"),
            fields: [
                {
                    fieldtype: "HTML",
                    fieldname: "explication",
                    options: `<div class="text-muted small" style="margin-bottom: 10px;">${__(
                        "Chaque enseignant reçoit uniquement SON planning de la semaine : toutes ses séances, dans toutes les classes et toutes les salles, en pièce jointe PDF et détaillées dans le corps du mail."
                    )}</div>`
                },
                {
                    fieldtype: "Check",
                    label: __("Envoyer à tous les enseignants de cette classe"),
                    description: __("Les enseignants ayant au moins une séance cette semaine dans la classe affichée."),
                    fieldname: "to_all_teacher",
                    depends_on: () => filter.niveau ? 1 : 0,
                    default: 0
                },
                {
                    fieldtype: "Check",
                    label: __("Envoyer à l'enseignant sélectionné"),
                    fieldname: "to_teacher",
                    depends_on: () => filter.teacher ? 1 : 0,
                    default: 0
                },
                {
                    fieldtype: "Check",
                    label: __("M'envoyer une copie"),
                    description: __("Enseignant : votre propre planning. Sinon : le planning affiché à l'écran."),
                    fieldname: "to_me",
                    default: 0
                }
            ],
            primary_action_label: __("Envoyer le planning"),
            primary_action(values) {
                if (!values.to_all_teacher && !values.to_teacher && !values.to_me) {
                    Udshed.Messages.warning(__("Cochez au moins un destinataire."));
                    return;
                }
                frappe.call({
                    method: "udshed.api.planning_calendar_email.send_planning_to_mail",
                    freeze: true,
                    freeze_message: __("Envoi du planning en cours..."),
                    args: {
                        filters: { ...filter },
                        to_all_teacher: values.to_all_teacher,
                        to_teacher: values.to_teacher,
                        to_me: values.to_me
                    },
                    callback: (response) => {
                        dialog.hide();
                        const result = response.message || {};
                        if (result.queued) {
                            Udshed.Messages.success(__(
                                "Envoi lancé en arrière-plan pour {0} destinataire(s). Vous serez notifié à la fin.",
                                [result.total || 0]
                            ));
                        } else {
                            const details = [];
                            (result.errors || []).forEach((e) => details.push(`<li>${escapeHtml(e)}</li>`));
                            (result.sans_email || []).forEach((t) => details.push(
                                `<li>${escapeHtml(t)} : ${__("aucune adresse email renseignée")}</li>`
                            ));
                            const sendMessage = __("Planning envoyé à {0} destinataire(s).", [result.sent || 0]);
                            if (details.length) {
                                frappe.msgprint({
                                    title: __("Envoi du planning"),
                                    indicator: result.sent ? "orange" : "red",
                                    message: `<p>${escapeHtml(sendMessage)}</p><p>${__("Non envoyés :")}</p><ul>${details.join("")}</ul>`
                                });
                            } else {
                                Udshed.Messages.success(sendMessage);
                            }
                        }
                        if (typeof callback === "function") callback();
                    },
                    error: (err) => window.Udshed.Dialogs._error(err, __("Échec de l'envoi"))
                });
            }
        });
        dialog.show();
    },

    openRoomsAvailabilityDialog(currentWeekStart, periods) {
        const dayOptions = Udshed.DateUtils.joursPlanning().map(([value, libelle]) => ({ value, label: __(libelle) }));
        const periodOptions = (periods || []).map((period) => ({
            value: period.name,
            label: period.libelle || [period.heure_de_debut, period.heure_de_fin].filter(Boolean).join(" - ") || period.name
        }));
        if (!periodOptions.length) {
            Udshed.Messages.warning(__("Aucun créneau horaire disponible."));
            return;
        }

        const escapeHtml = (value) => String(value === null || value === undefined ? "" : value)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
        const dayOffsets = { Monday: 0, Tuesday: 1, Wednesday: 2, Thursday: 3, Friday: 4, Saturday: 5, Sunday: 6 };
        let availabilityDialog;

        const render = async () => {
            if (!availabilityDialog) return;
            const day = availabilityDialog.get_value("day");
            const period = availabilityDialog.get_value("period");
            const building = availabilityDialog.get_value("building");
            const date = new Date(currentWeekStart);
            date.setDate(date.getDate() + (dayOffsets[day] || 0));
            const wrapper = availabilityDialog.fields_dict.availability.$wrapper;
            wrapper.html(`<div class="rooms-loading">${__("Chargement des salles...")}</div>`);
            const data = await Udshed.PlanningQueries.loadAvailableRooms(
                frappe.datetime.obj_to_str(date),
                period,
                building
            );
            if (!data) {
                wrapper.html(`<div class="rooms-empty">${__("Impossible de charger les salles disponibles.")}</div>`);
                return;
            }
            const total = data.buildings.reduce((sum, item) => sum + item.total, 0);
            const available = data.buildings.reduce((sum, item) => sum + item.available_count, 0);
            const selectedPeriod = periodOptions.find((option) => option.value === period);
            const buildingsHtml = data.buildings.map((item) => {
                const rooms = item.rooms.map((room) => `
                    <div class="room-chip ${room.available ? "available" : "occupied"}">
                        <span class="room-name">${escapeHtml(room.label)}</span>
                        <span class="room-type">${escapeHtml(room.type || "")}</span>
                        <span class="room-state">${room.available ? __("Libre") : `${__("Occupée")} : ${escapeHtml(room.occupant || "")}`}</span>
                    </div>
                `).join("");
                return `
                    <div class="rooms-building">
                        <div class="rooms-building-head">
                            <strong>${escapeHtml(item.label)}</strong>
                            <span>${item.available_count}/${item.total} ${__("libres")}</span>
                        </div>
                        <div class="rooms-grid">${rooms || `<div class="rooms-empty">${__("Aucune salle configurée.")}</div>`}</div>
                    </div>
                `;
            }).join("");
            wrapper.html(`
                <div class="rooms-availability">
                    <div class="rooms-summary">${available}/${total} ${__("salles libres")} · ${escapeHtml(day)} · ${escapeHtml(selectedPeriod ? selectedPeriod.label : period)}</div>
                    ${buildingsHtml || `<div class="rooms-empty">${__("Aucun bâtiment disponible.")}</div>`}
                </div>
            `);
        };

        availabilityDialog = new frappe.ui.Dialog({
            title: __("Salles libres par bâtiment"),
            fields: [
                {
                    fieldtype: "Select",
                    fieldname: "day",
                    label: __("Jour"),
                    options: dayOptions,
                    default: "Monday",
                    reqd: 1,
                    change: render
                },
                {
                    fieldtype: "Select",
                    fieldname: "period",
                    label: __("Créneau"),
                    options: periodOptions,
                    default: periodOptions[0].value,
                    reqd: 1,
                    change: render
                },
                {
                    fieldtype: "Link",
                    fieldname: "building",
                    label: __("Bâtiment"),
                    options: "Building",
                    change: render
                },
                {
                    fieldtype: "HTML",
                    fieldname: "availability"
                }
            ],
            primary_action_label: __("Fermer"),
            primary_action: () => availabilityDialog.hide()
        });
        availabilityDialog.set_secondary_action_label(__("Actualiser"));
        availabilityDialog.set_secondary_action(render);
        availabilityDialog.show();
        render();
    }
};
