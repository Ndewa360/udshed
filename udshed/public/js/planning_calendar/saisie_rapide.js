window.Udshed = window.Udshed || {};

/**
 * Saisie rapide du planning (udshed/api/planning_saisie.py) :
 *  - assistance dans les fenêtres de séance : heures restantes, type, enseignant et salle proposés,
 *    salles libres d'abord, conflits signalés avant l'enregistrement ;
 *  - annulation (« Annuler » et Ctrl+Z) de la dernière action ;
 *  - répétition d'une séance chaque semaine.
 * Aucune règle nouvelle : chaque écriture passe par les mêmes contrôles serveur que la saisie habituelle.
 */
window.Udshed.PlanningSaisie = {
    API: "udshed.api.planning_saisie.",
    _derniere: null,

    _esc(v) {
        return frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
    },

    _code(type) {
        const t = String(type || "");
        if (t.includes("(TD)")) return "TD";
        if (t.includes("(TP)")) return "TP";
        if (t.includes("(CM)")) return "CM";
        return null;
    },

    // ------------------------------------------------------------------ assistance d'une fenêtre de séance
    /**
     * ctx : { filter, day (Date|null), half, planning_item, proposer (bool) }
     * Retourne { chargerSalles } ; la fenêtre doit avoir les champs cours, course_type, mode, enseignant,
     * batiment, salle, pendant_stage, et des champs HTML « aide » et « verif ».
     */
    assister(dialog, ctx) {
        const me = this;
        const touches = new Set(ctx.proposer ? [] : ["course_type", "enseignant", "batiment", "salle", "mode"]);
        let auto = false, infos = null, jetonInfos = 0, jetonVerif = 0, minuterie = null;
        const jour = () => (ctx.day ? frappe.datetime.obj_to_str(ctx.day) : null);
        const poser = async (champ, valeur) => {
            auto = true;
            try { await dialog.set_value(champ, valeur); } finally { auto = false; }
        };

        const chargerSalles = async (garder) => {
            const champ = dialog.fields_dict.salle;
            const batiment = dialog.get_value("batiment");
            const voulue = garder === undefined ? dialog.get_value("salle") : garder;
            if (!batiment) {
                champ.df.options = [];
                champ.refresh();
                return;
            }
            let options = [];
            try {
                options = await frappe.xcall(me.API + "salles", {
                    batiment, day_of_week: jour(), half_day: ctx.day ? ctx.half : null, planning_item: ctx.planning_item || null,
                });
            } catch (e) { options = []; }
            champ.df.options = [{ value: "", label: "" }].concat(options.map((o) => ({ value: o.value, label: o.label })));
            champ.refresh();
            if (voulue && options.some((o) => o.value === voulue)) await poser("salle", voulue);
            verifier();
        };

        const afficherAide = () => {
            const zone = dialog.fields_dict.aide && dialog.fields_dict.aide.$wrapper;
            if (!zone) return;
            if (!infos) { zone.empty(); return; }
            const s = infos.salle;
            const note = s && s.libre === false && !touches.has("salle")
                ? `<div class="text-warning small">${__("Salle habituelle {0} occupée sur ce créneau : choisissez-en une autre.", [me._esc(s.code || s.salle)])}</div>` : "";
            zone.html(`<div class="planning-aide small">${infos.resume ? me._esc(infos.resume) : ""}${note}</div>`);
        };

        const enseignantPropose = () => {
            const code = me._code(dialog.get_value("course_type"));
            return (infos && infos.enseignants && code && infos.enseignants[code]) || "";
        };

        const appliquerInfos = async () => {
            const cours = dialog.get_value("cours");
            const moi = ++jetonInfos;
            if (!cours) { infos = null; afficherAide(); verifier(); return; }
            try {
                infos = await frappe.xcall(me.API + "infos_cours", {
                    academic_year: ctx.filter.academic_year, cours, filiere: ctx.filter.filiere || null,
                    niveau: ctx.filter.niveau || null, day_of_week: jour(), half_day: ctx.day ? ctx.half : null,
                    planning_item: ctx.planning_item || null,
                });
            } catch (e) { infos = null; }
            if (moi !== jetonInfos) return;
            if (infos && ctx.proposer) {
                if (!touches.has("course_type") && infos.type) await poser("course_type", infos.type);
                if (!touches.has("enseignant")) await poser("enseignant", enseignantPropose());
                const s = infos.salle;
                if (s && !touches.has("batiment") && !touches.has("salle") && s.libre !== false && dialog.get_value("mode") !== "En ligne") {
                    await poser("batiment", s.batiment);
                    await chargerSalles(s.salle);
                }
            }
            afficherAide();
            verifier();
        };

        const verifier = () => {
            clearTimeout(minuterie);
            minuterie = setTimeout(async () => {
                const zone = dialog.fields_dict.verif && dialog.fields_dict.verif.$wrapper;
                if (!zone || !ctx.day) return;
                const v = dialog.get_values(true) || {};
                if (!v.cours || !v.course_type) { zone.empty(); return; }
                const moi = ++jetonVerif;
                let r = { messages: [] };
                try {
                    r = await frappe.xcall(me.API + "verifier", {
                        academic_year: ctx.filter.academic_year, cours: v.cours, course_type: v.course_type,
                        day_of_week: jour(), half_day: ctx.half, mode: v.mode, salle: v.salle || null,
                        enseignant: v.enseignant || null, pendant_stage: v.pendant_stage ? 1 : 0,
                        planning_item: ctx.planning_item || null, filiere: ctx.filter.filiere || null, niveau: ctx.filter.niveau || null,
                    });
                } catch (e) { return; }
                if (moi !== jetonVerif) return;
                const m = r.messages || [];
                zone.html(m.length
                    ? `<div class="planning-verif ko"><b>${__("Enregistrement impossible en l'état :")}</b><ul>${m.map((x) => `<li>${me._esc(x)}</li>`).join("")}</ul></div>`
                    : `<div class="planning-verif ok">✓ ${__("Créneau libre : la séance peut être enregistrée.")}</div>`);
            }, 250);
        };

        const suivre = (champ, action) => {
            const f = dialog.fields_dict[champ];
            if (!f) return;
            const origine = f.df.change;
            f.df.change = function () {
                if (!auto) touches.add(champ);
                if (origine) origine.apply(this, arguments);
                if (action) action();
                verifier();
            };
        };
        suivre("cours", appliquerInfos);
        suivre("course_type");
        // Changer de type propose l'enseignant de ce type, tant qu'on n'a pas choisi soi-même l'enseignant.
        const fType = dialog.fields_dict.course_type;
        const origineType = fType.df.change;
        fType.df.change = function () {
            if (origineType) origineType.apply(this, arguments);
            if (infos && !touches.has("enseignant")) poser("enseignant", enseignantPropose());
        };
        suivre("mode");
        suivre("enseignant");
        suivre("batiment", () => { if (!auto) chargerSalles(""); });
        suivre("salle");
        suivre("pendant_stage");

        (async () => {
            if (dialog.get_value("batiment")) await chargerSalles(dialog.get_value("salle") || ctx.salle || "");
            if (dialog.get_value("cours")) await appliquerInfos();
            else verifier();
        })();
        return { chargerSalles, verifier };
    },

    // ------------------------------------------------------------------ annulation
    annulable(message, annuler, titre = null) {
        const me = this;
        me._derniere = { message, annuler };
        let stack = $(".udshed-toast-stack");
        if (!stack.length) stack = $('<div class="udshed-toast-stack"></div>').appendTo("body");
        const toast = $(`
            <div class="udshed-toast success">
                <span class="udshed-toast-icon">✓</span>
                <div class="udshed-toast-content"><strong>${me._esc(titre || __("Fait"))}</strong><span>${me._esc(message)}</span></div>
                <button class="btn btn-xs btn-default udshed-toast-annuler" type="button">${__("Annuler")} <kbd>Ctrl+Z</kbd></button>
                <button class="udshed-toast-close" type="button" aria-label="${__("Fermer")}">×</button>
            </div>`).appendTo(stack);
        const fermer = () => toast.addClass("is-leaving").delay(180).queue((next) => { toast.remove(); next(); });
        toast.find(".udshed-toast-close").on("click", fermer);
        toast.find(".udshed-toast-annuler").on("click", () => { fermer(); me.annulerDerniere(); });
        setTimeout(fermer, 9000);
    },

    annulerDerniere() {
        const d = this._derniere;
        if (!d) {
            Udshed.Messages.info(__("Rien à annuler."));
            return Promise.resolve(false);
        }
        this._derniere = null;
        return Promise.resolve(d.annuler()).then(() => {
            Udshed.Messages.success(__("Action annulée : {0}", [d.message]));
            return true;
        }).catch((err) => {
            Udshed.Messages.error(err, __("Annulation impossible"));
            return false;
        });
    },

    // ------------------------------------------------------------------ écritures
    supprimer(noms, filter) {
        return frappe.xcall(this.API + "supprimer", { noms: JSON.stringify(noms), filiere: filter.filiere || null, niveau: filter.niveau || null });
    },

    deplacer(nom, jour, half, filter, copier = false) {
        return frappe.xcall(this.API + "deplacer", {
            planning_item: nom, day_of_week: jour, half_day: half, filiere: filter.filiere || null,
            niveau: filter.niveau || null, copier: copier ? 1 : 0,
        });
    },

    retablir(instantane, filter) {
        return frappe.xcall(this.API + "retablir", {
            instantane_seance: JSON.stringify(instantane), filiere: filter.filiere || null, niveau: filter.niveau || null,
        });
    },

    // ------------------------------------------------------------------ répéter chaque semaine
    openRepeter(item, filter, callback) {
        const me = this;
        const date = String(item.date || "").slice(0, 10);
        let apercu = null;
        const d = new frappe.ui.Dialog({
            title: __("Répéter chaque semaine — {0}", [item.intitule_label || item.course_label || item.cours]),
            fields: [
                { fieldtype: "HTML", options: `<p class="text-muted small">${__("La séance du {0} est recopiée à l'identique (type, enseignant, salle, matériel) le même jour et au même créneau de chaque semaine. Les semaines où le créneau n'est pas libre sont signalées et ignorées.", [frappe.datetime.str_to_user(date)])}</p>` },
                { fieldtype: "Date", fieldname: "jusqu_au", label: __("Jusqu'au"), reqd: 1,
                  default: frappe.datetime.add_days(date, 28), change: () => { apercu = null; d.fields_dict.liste.$wrapper.empty(); d.set_primary_action(__("Voir les semaines"), voir); } },
                { fieldtype: "HTML", fieldname: "liste" },
            ],
            primary_action_label: __("Voir les semaines"),
            primary_action: () => voir(),
        });
        const appel = (appliquer) => frappe.xcall(me.API + "repeter", {
            planning_item: item.name, jusqu_au: d.get_value("jusqu_au"), filiere: filter.filiere || null,
            niveau: filter.niveau || null, appliquer: appliquer ? 1 : 0,
        });
        const voir = () => appel(false).then((r) => {
            apercu = r.semaines || [];
            const libres = apercu.filter((s) => s.libre).length;
            d.fields_dict.liste.$wrapper.html(`<table class="table table-sm table-bordered"><tbody>${apercu.map((s) => `
                <tr><td style="white-space:nowrap">${me._esc(frappe.datetime.str_to_user(s.date))}</td>
                <td>${s.libre ? `<span class="indicator-pill green">${__("Libre")}</span>` : `<span class="indicator-pill orange">${__("Ignorée")}</span> <span class="small text-muted">${me._esc(s.motif)}</span>`}</td></tr>`).join("")}</tbody></table>`);
            d.set_primary_action(libres ? __("Créer {0} séance(s)", [libres]) : __("Aucune semaine libre"), libres ? creer : () => {});
        });
        const creer = () => appel(true).then((r) => {
            d.hide();
            const creees = r.creees || [];
            if ((r.echecs || []).length) Udshed.Messages.warning(__("{0} séance(s) non créée(s) : créneau pris entre-temps.", [r.echecs.length]));
            if (creees.length) {
                me.annulable(__("{0} séance(s) créée(s) par répétition.", [creees.length]), () => me.supprimer(creees, filter).then(() => callback && callback({ type: "annulation" })));
            }
            if (callback) callback({ type: "creations", noms: creees });
        });
        d.show();
    },
};
