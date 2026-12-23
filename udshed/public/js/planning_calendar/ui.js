window.Udshed = window.Udshed || {};

window.Udshed.UI = {
    _escape(value) {
        return String(value === null || value === undefined ? "" : value)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    },

    _format_hours(value) {
        const number = Number(value) || 0;
        return Number.isInteger(number) ? String(number) : String(Number(number.toFixed(2))).replace(".", ",");
    },

    _progress_html(item) {
        if (!item || !item.progress_label) return "";
        const pct = Math.max(0, Math.min(100, Number(item.progress_pct) || 0));
        let badge = "";
        if (item.progress_state === "depassement") {
            badge = `<span class="planning-item-badge over">Dépassement +${this._escape(this._format_hours(item.progress_extra_hours))}h</span>`;
        } else if (item.progress_is_last) {
            badge = `<span class="planning-item-badge done">Séance de fin</span>`;
        }
        const state = item.progress_state === "depassement" ? " over" : (item.progress_is_last ? " done" : "");
        return `
            <div class="planning-item-progress${state}">
                <div class="planning-progress-track"><div class="planning-progress-fill" style="width:${pct}%"></div></div>
                <div class="planning-progress-row"><span>${this._escape(item.progress_label)}</span>${badge}</div>
            </div>`;
    },

    // Créneaux à afficher : ceux du planning de la classe, plus ceux des séances qui n'en font pas partie.
    // Une séance dont le créneau (autre planning) a les mêmes heures qu'un créneau affiché va dans cette
    // ligne (item._case) ; sinon une ligne est ajoutée, marquée « hors planning » dans la vue d'une classe
    // (ancien planning horaire : à réaligner), neutre dans la vue d'un enseignant (classes aux plannings
    // différents). Ainsi aucune séance n'est jamais invisible.
    creneaux_affiches(items, periods, horsPlanning) {
        const minutes = (v) => {
            const p = String(v || "").split(":");
            return p.length >= 2 && p[0] !== "" ? Number(p[0]) * 60 + Number(p[1]) : null;
        };
        const cleHeures = (debut, fin) => `${minutes(debut)}-${minutes(fin)}`;
        const liste = (periods || []).map((p) => ({ ...p }));
        const connus = new Set(liste.map((p) => String(p.name)));
        const parHeures = new Map(liste.map((p) => [cleHeures(p.heure_de_debut, p.heure_de_fin), p.name]));
        const fuseau = liste.length ? liste[0].fuseau_horaire : "";
        (items || []).forEach((item) => {
            item._case = item.period;
            if (!item.period || connus.has(String(item.period))) return;
            const cle = cleHeures(item.periode_debut, item.periode_fin);
            if (item.periode_debut && parHeures.has(cle)) {
                item._case = parHeures.get(cle);
                return;
            }
            liste.push({
                name: item.period, libelle: item.periode_libelle || "", heure_de_debut: item.periode_debut || "",
                heure_de_fin: item.periode_fin || "", fuseau_horaire: fuseau, hors_planning: Boolean(horsPlanning),
                calendrier: item.periode_calendrier || "",
            });
            connus.add(String(item.period));
            if (item.periode_debut) parHeures.set(cle, item.period);
        });
        const rang = (v) => { const m = minutes(v); return m === null ? 9999 : m; };
        return liste.sort((a, b) => rang(a.heure_de_debut) - rang(b.heure_de_debut) || rang(a.heure_de_fin) - rang(b.heure_de_fin));
    },

    // Affiche la semaine (grille + créneaux complétés) ; renvoie les créneaux affichés.
    afficher_semaine(zone, items, periods, forTeacher, filter, userContext, evenements) {
        const horsPlanning = !forTeacher && Boolean(filter && filter.niveau);
        const creneaux = this.creneaux_affiches(items || [], periods || [], horsPlanning);
        this.show_calendar(zone, this.get_grid_calendar_item(items || [], filter, creneaux), creneaux, forTeacher, filter, userContext, evenements || []);
        return creneaux;
    },

    get_grid_calendar_item(items, filter, coursePeriod) {
        const grid = Udshed.Utils.initDataPeriodForUi(coursePeriod);
        items.forEach((item) => {
            const dayOfWeek = Udshed.DateUtils.dayNameFromServerDate(item.date);
            if (!grid[dayOfWeek]) return;
            const caseItem = item._case || item.period;
            const cell = grid[dayOfWeek].get(caseItem);
            if (!cell) {
                grid[dayOfWeek].set(caseItem, {
                    level: item.niveau_label || (filter && filter.niveau) || "",
                    items: [item],
                    teachers: [...(item.teachers || [])]
                });
            } else {
                cell.items.push(item);
                (item.teachers || []).forEach((teacher) => {
                    if (!cell.teachers.includes(teacher)) cell.teachers.push(teacher);
                });
            }
        });
        return grid;
    },

    show_calendar_hearder() {
        return `
            <div class="planning-calendar" id="planning_calendar">
                <div class="planning-nav">
                    <div class="planning-nav-left">
                        <button class="btn btn-default btn-sm" id="prev-week">◀</button>
                        <button class="btn btn-default btn-sm" id="today-week">Aujourd’hui</button>
                        <button class="btn btn-default btn-sm" id="next-week">▶</button>
                    </div>
                    <div class="planning-nav-center"><span id="week-label"></span></div>
                    <div class="planning-nav-right">
                        <select id="month-picker" class="form-control input-sm"></select>
                        <select id="week-select" class="form-control input-sm"></select>
                    </div>
                </div>
                <div class="planning-grid"></div>
            </div>
        `;
    },

    _minutes(valeur) {
        const [h, m] = String(valeur || "").split(":").map(Number);
        return Number.isInteger(h) && Number.isInteger(m) ? h * 60 + m : null;
    },

    // L'événement recoupe-t-il ce créneau ? (même règle que udshed/utils/evenements.py : chevauche)
    _evenement_dans_creneau(ev, period) {
        if (ev.journee_entiere) return true;
        const [a, b, c, d] = [ev.heure_debut, ev.heure_fin, period.heure_de_debut, period.heure_de_fin].map(this._minutes);
        if ([a, b, c, d].includes(null) || d <= c) return true;
        return a < d && c < b;
    },

    _evenement_html(ev, forTeacher) {
        const details = [ev.horaire, ev.lieu, (ev.intervenants || []).join(" • "), forTeacher ? ev.public : ""].filter(Boolean);
        return `
            <div class="planning-item evenement" data-evenement="${this._escape(ev.name)}" title="${this._escape([ev.titre, ...details].join("\n"))}">
                <div class="planning-item-head"><span class="planning-item-kind">${this._escape(__(ev.type_evenement))}</span></div>
                <div class="planning-item-title">${this._escape(ev.titre)}</div>
                <div class="planning-item-details">${details.map((x) => `<span>${this._escape(x)}</span>`).join("")}</div>
            </div>`;
    },

    // Événements dont l'horaire ne tombe dans aucun créneau (soirée…) : bande au-dessus de la grille.
    _bande_evenements(evenements, coursePeriod) {
        const hors = evenements.filter((ev) => !coursePeriod.some((p) => this._evenement_dans_creneau(ev, p)));
        if (!hors.length) return "";
        const lignes = hors.map((ev) => {
            const jours = ev.jours.map((j) => j.split("-").reverse().slice(0, 2).join("/")).join(", ");
            return `<div><b>${this._escape(`${__(ev.type_evenement)} : ${ev.titre}`)}</b> — ${this._escape([jours, ev.horaire, ev.lieu, ...(ev.intervenants || [])].filter(Boolean).join(" · "))}</div>`;
        }).join("");
        return `<div class="planning-evenement-bande">${lignes}</div>`;
    },

    show_calendar(calendar_zone, grid_data, coursePeriod, forTeacher = false, filter = null, userContext = null, evenements = []) {
        if (!calendar_zone) return;
        calendar_zone.empty();
        const plan = new Map();
        coursePeriod.forEach((period) => {
            plan.set(period.name, {
                libelle: period.libelle,
                items: [],
                fuseau_horaire: period.fuseau_horaire,
                heure_de_debut: period.heure_de_debut,
                heure_de_fin: period.heure_de_fin,
                hors_planning: Boolean(period.hors_planning),
                calendrier: period.calendrier || ""
            });
        });

        const canEdit = Udshed.Perms && filter && Udshed.Perms.user_can_edit_planning_cell(filter, userContext);
        const classByType = {
            "Cours Magistral (CM)": "cm",
            "Cours": "cm",
            "Traveaux Pratiques (TP)": "tp",
            "Travaux Pratique (TP)": "tp",
            "Traveaux Dirigés (TD)": "td",
            "Travaux Dirigés (TD)": "td",
            "Controlle Continue (CC)": "cc",
            "Examen de session normal": "exam",
            "Examen de rattrapage": "exam",
            "Travail Personnel (TPE)": "tpe",
            "Stage": "stage"
        };

        const jours = Udshed.DateUtils.joursPlanning();
        calendar_zone[0].style.setProperty("--planning-jours", jours.length);
        for (const [day] of jours) {
            for (const period of coursePeriod) {
                const periodItem = grid_data && grid_data[day] ? grid_data[day].get(period.name) : null;
                const evs = evenements.filter((ev) =>
                    ev.jours.some((j) => Udshed.DateUtils.dayNameFromServerDate(j) === day) && this._evenement_dans_creneau(ev, period));
                const evHtml = evs.map((ev) => this._evenement_html(ev, forTeacher)).join("");
                const bloquant = evs.find((ev) => ev.bloque);
                // Case occupée : aucune séance ne peut y être ajoutée (le serveur refuse aussi).
                const occupe = (bloquant ? " occupe-evenement" : "") + (period.hors_planning ? " hors-planning" : "");
                const occupeData = bloquant ? ` data-occupe="${this._escape(bloquant.titre)}"` : "";
                let periodCell = "";
                if (periodItem && periodItem.items && periodItem.items.length) {
                    const cards = periodItem.items.map((item) => {
                        const css = classByType[item.type] || "cm";
                        const title = item.intitule_label || item.course_label || item.cours;
                        const teacherInfo = forTeacher
                            ? `${item.filiere || ""} ${item.niveau_label || ""}`.trim()
                            : (item.teachers || []).join(" • ");
                        const location = item.mode === "En ligne"
                            ? "En ligne"
                            : [item.batiment, item.salle].filter(Boolean).join(" / ") || "—";
                        const modeBadge = (item.mode && item.mode !== "En présentiel"
                            ? `<span class="planning-item-mode">${this._escape(item.mode)}</span>`
                            : "") + (item.cours_lie
                            // Cours lié : séance commune planifiée via la grille d'une autre classe.
                            ? `<span class="planning-item-mode" title="${this._escape(__("Séance commune avec « {0} »", [item.cours_planifie_label || item.cours]))}">🔗 ${__("commun")}</span>`
                            : "");
                        const courseData = this._escape(JSON.stringify({ item: item }));
                        const etat = item.status === "Annulée" ? " annulee" : "";
                        const pointage = item.status === "Fait"
                            ? `<span class="planning-item-mode" title="${this._escape(__("Séance pointée : faite"))}">✓</span>`
                            : item.status === "Annulée"
                                ? `<span class="planning-item-mode">${__("Annulée")}</span>`
                                : item.pointage_manuel
                                    // « Non fait » déclaré : le pointage du dimanche ne la touchera pas.
                                    ? `<span class="planning-item-mode" title="${this._escape(__("Déclarée non faite : pas de pointage automatique"))}">✗ ${__("non faite")}</span>`
                                    : "";
                        return `
                            <div class="planning-item ${css}${etat}" data-course="${courseData}"${canEdit && item.name ? ' draggable="true"' : ""} ${etat ? 'style="opacity:.55;text-decoration:line-through"' : ""}>
                                <div class="planning-item-head">
                                    <span class="planning-item-kind">${this._escape(item.type || "")}</span>
                                    ${modeBadge}${pointage}
                                </div>
                                <div class="planning-item-title">${this._escape(title)}</div>
                                <div class="planning-item-details">
                                    <span>${this._escape(location)}</span>
                                    <span>${this._escape(teacherInfo || "—")}</span>
                                </div>
                                ${this._progress_html(item)}
                            </div>`;
                    }).join("");
                    const cellData = this._escape(JSON.stringify({ item: periodItem.items[0] }));
                    periodCell = `
                        <div class="planning-cell ${canEdit ? "" : "readonly"}${occupe}"${occupeData} data-day="${day}" data-half-libelle="${this._escape(period.libelle)}" data-half="${this._escape(period.name)}" data-course="${cellData}">
                            ${evHtml}${cards}
                        </div>`;
                } else if (evHtml) {
                    periodCell = `
                        <div class="planning-cell ${canEdit ? "" : "readonly"}${occupe}"${occupeData} data-day="${day}" data-half-libelle="${this._escape(period.libelle)}" data-half="${this._escape(period.name)}">
                            ${evHtml}
                        </div>`;
                } else if (period.hors_planning) {
                    // Créneau d'un autre planning : on n'y programme pas de nouvelle séance.
                    periodCell = `
                        <div class="planning-cell readonly empty hors-planning" data-day="${day}" data-half="${this._escape(period.name)}" data-half-libelle="${this._escape(period.libelle)}"></div>`;
                } else {
                    periodCell = `
                        <div class="planning-cell ${canEdit ? "" : "readonly"} empty" data-day="${day}" data-half="${this._escape(period.name)}" data-half-libelle="${this._escape(period.libelle)}"${canEdit ? ` title="${this._escape(__("Cliquer (ou Entrée) pour programmer une séance"))}"` : ""}>
                            <div class="no-course">Pas cours</div>
                        </div>`;
                }
                plan.get(period.name).items.push(periodCell);
            }
        }

        let calendarHTML = `${this._bande_evenements(evenements, coursePeriod)}
            <div></div>
            ${jours.map(([, libelle]) => `<div class="planning-header">${__(libelle)}</div>`).join("")}`;
        for (const period of plan.keys()) {
            const info = plan.get(period);
            const start = String(info.heure_de_debut || "").split(":");
            const end = String(info.heure_de_fin || "").split(":");
            const horsPlanning = info.hors_planning
                ? `<span class="planning-hors-planning" title="${this._escape(__("Créneau du planning « {0} », qui n'est pas celui de la classe. Ses séances n'apparaissent pas aux horaires du planning actuel : réalignez-les (Gestion des niveaux > Réaligner).", [info.calendrier || "?"]))}">${__("Autre planning")}</span>`
                : "";
            calendarHTML += `
                <div class="planning-time-label${info.hors_planning ? " hors-planning" : ""}">
                    ${horsPlanning}
                    ${info.libelle ? `<span>${this._escape(info.libelle)}</span>` : ""}
                    <div class="planning-time-range">${start[0] || ""}:${start[1] || ""} - ${end[0] || ""}:${end[1] || ""}</div>
                    <div class="planning-time-fuseau">${this._escape(info.fuseau_horaire)}</div>
                </div>
                ${info.items.join("")}`;
        }
        calendar_zone.html(calendarHTML);
    },

    update_page_actions(filter, btnExportPDF, btnEnvoiMail) {
        const valid = Udshed.Utils.isValidFecthDataFilter(filter);
        if (valid) {
            btnExportPDF.show();
            btnEnvoiMail.show();
        } else {
            btnExportPDF.hide();
            btnEnvoiMail.hide();
        }
    }
};
