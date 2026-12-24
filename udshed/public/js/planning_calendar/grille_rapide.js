window.Udshed = window.Udshed || {};

/**
 * Grille du planning : clavier, case active, copier / couper / coller, glisser-déposer, mode pinceau,
 * « Créer et continuer », annulation et aide des raccourcis.
 *
 * La page fournit (installer) : wrapper, zone (grille), filters(), userContext, semaine() (lundi affiché),
 * periodes(), recharger() (mise à jour discrète de la semaine), et les boutons de navigation existants.
 * Toutes les écritures passent par les API habituelles (mêmes contrôles qu'une saisie dans la fenêtre).
 */
window.Udshed.GrilleRapide = {
    installer(p) {
        const S = Udshed.PlanningSaisie;
        const etat = { active: null, pressePapier: null, pinceau: null, glisse: null };
        const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
        const peutModifier = () => Udshed.Perms.user_can_edit_planning_cell(p.filters(), p.userContext);
        const surLaPage = () => (frappe.get_route() || [])[0] === "planning-academique";
        const jours = () => Udshed.DateUtils.joursPlanning().map(([j]) => j);

        // ------------------------------------------------------------------ cases
        const caseDe = (jour, half) => p.zone.find(`.planning-cell[data-day="${jour}"][data-half="${CSS.escape(String(half))}"]`);
        const dateDe = (jour) => {
            const d = new Date(p.semaine());
            d.setDate(d.getDate() + jours().indexOf(jour));
            return d;
        };
        const libelleDe = (half) => {
            const per = (p.periodes() || []).find((x) => String(x.name) === String(half));
            return per ? per.libelle : "";
        };
        const seancesDe = ($c) => $c.find(".planning-item[data-course]").map(function () {
            const d = $(this).data("course");
            return d && d.item && d.item.name ? d.item : null;
        }).get().filter(Boolean);
        const estLibre = ($c) => $c.length && !$c.hasClass("occupe-evenement") && !$c.hasClass("hors-planning") && !seancesDe($c).length;
        const refuserHorsPlanning = () => Udshed.Messages.info(__("Ce créneau appartient à un autre planning horaire que celui de la classe : programmez la séance sur un créneau du planning actuel. Les séances déjà placées ici se réalignent depuis Gestion des niveaux."));

        const activer = (jour, half) => {
            etat.active = jour && half ? { jour, half: String(half) } : null;
            p.zone.find(".planning-cell.cellule-active").removeClass("cellule-active");
            if (etat.active) {
                const $c = caseDe(etat.active.jour, etat.active.half).addClass("cellule-active");
                if ($c.length) $c[0].scrollIntoView({ block: "nearest", inline: "nearest" });
            }
        };
        const deplacerActive = (dx, dy) => {
            const js = jours(), ps = (p.periodes() || []).map((x) => String(x.name));
            if (!js.length || !ps.length) return;
            if (!etat.active) return activer(js[0], ps[0]);
            const x = Math.min(Math.max(js.indexOf(etat.active.jour) + dx, 0), js.length - 1);
            const y = Math.min(Math.max(ps.indexOf(etat.active.half) + dy, 0), ps.length - 1);
            activer(js[x], ps[y]);
        };

        // Case libre suivante : créneaux suivants du même jour, puis jours suivants de la semaine.
        const caseLibreApres = (jour, half) => {
            const js = jours(), ps = (p.periodes() || []).map((x) => String(x.name));
            for (let x = js.indexOf(jour); x < js.length; x++) {
                for (let y = x === js.indexOf(jour) ? ps.indexOf(String(half)) + 1 : 0; y < ps.length; y++) {
                    if (estLibre(caseDe(js[x], ps[y]))) return { jour: js[x], half: ps[y] };
                }
            }
            return null;
        };

        // ------------------------------------------------------------------ après une action
        const apresAction = (info) => {
            const f = { ...p.filters() };
            if (info && info.type === "creation" && info.name) {
                S.annulable(__("Séance créée."), () => S.supprimer([info.name], f).then(p.recharger));
            } else if (info && info.type === "suppression" && info.instantane) {
                S.annulable(__("Séance supprimée."), () => S.retablir(info.instantane, f).then(p.recharger));
            } else if (info && info.type === "modification") {
                // Message déjà affiché par la fenêtre.
            }
            return p.recharger();
        };

        // ------------------------------------------------------------------ ouvrir une case
        const ouvrirCreation = (jour, half, valeurs = null) => {
            if (caseDe(jour, half).hasClass("hors-planning")) return refuserHorsPlanning();
            const f = p.filters();
            Udshed.Dialogs.openCreatePlanningDialog(f, dateDe(jour), half, libelleDe(half), p.userContext, apresAction, {
                valeurs,
                suivante: (v) => {
                    // Recharger d'abord : la case qu'on vient de remplir n'est plus libre.
                    Promise.resolve(p.recharger()).then(() => {
                        const suivante = caseLibreApres(jour, half);
                        if (!suivante) {
                            Udshed.Messages.info(__("Plus aucune case libre après celle-ci cette semaine."));
                            return;
                        }
                        activer(suivante.jour, suivante.half);
                        ouvrirCreation(suivante.jour, suivante.half, v);
                    });
                },
            });
        };
        const ouvrirCase = (jour, half, item = null) => {
            const $c = caseDe(jour, half);
            const seance = item || seancesDe($c)[0];
            if (seance) {
                Udshed.Dialogs.openEditPlanningDialog(p.filters(), dateDe(jour), half, libelleDe(half), { item: seance }, p.userContext, apresAction,
                    { pinceau: lancerPinceau });
                return;
            }
            if ($c.hasClass("occupe-evenement")) {
                Udshed.Messages.warning(__("Créneau occupé par l'événement « {0} » : aucun cours ne peut y être programmé.", [String($c.data("occupe"))]));
                return;
            }
            ouvrirCreation(jour, half);
        };

        // ------------------------------------------------------------------ déplacer, copier, coller
        const deplacerOuCopier = (item, jour, half, copier) => {
            const f = { ...p.filters() };
            const cible = frappe.datetime.obj_to_str(dateDe(jour));
            const titre = item.intitule_label || item.course_label || item.cours;
            return S.deplacer(item.name, cible, half, f, copier).then((r) => {
                if (copier) {
                    S.annulable(__("« {0} » copiée.", [titre]), () => S.supprimer([r.name], f).then(p.recharger));
                } else if (r.ancien) {
                    S.annulable(__("« {0} » déplacée.", [titre]),
                        () => S.deplacer(item.name, r.ancien.day_of_week, r.ancien.half_day, f, false).then(p.recharger));
                }
                activer(jour, half);
                return p.recharger();
            }).catch((err) => Udshed.Messages.error(err, copier ? __("Copie impossible") : __("Déplacement impossible")));
        };

        const copier = (couper) => {
            if (!etat.active) return Udshed.Messages.info(__("Choisissez d'abord une case (clic ou flèches)."));
            const seances = seancesDe(caseDe(etat.active.jour, etat.active.half));
            if (!seances.length) return Udshed.Messages.info(__("Aucune séance dans cette case."));
            if (seances.length > 1) return Udshed.Messages.info(__("Plusieurs séances dans cette case : faites-les glisser une par une."));
            etat.pressePapier = { item: seances[0], couper };
            marquerPressePapier();
            Udshed.Messages.info(couper
                ? __("Séance coupée : choisissez la case de destination puis Ctrl+V.")
                : __("Séance copiée : choisissez une case puis Ctrl+V (autant de fois que voulu)."));
        };
        const coller = () => {
            const pp = etat.pressePapier;
            if (!pp) return Udshed.Messages.info(__("Rien à coller : copiez d'abord une séance (Ctrl+C)."));
            if (!etat.active) return Udshed.Messages.info(__("Choisissez la case de destination."));
            if (!peutModifier()) return Udshed.Messages.warning(__("Vous n'avez pas le droit de modifier le planning de cette classe."));
            const { jour, half } = etat.active;
            if (pp.couper) etat.pressePapier = null;
            deplacerOuCopier(pp.item, jour, half, !pp.couper).then(marquerPressePapier);
        };
        const marquerPressePapier = () => {
            p.zone.find(".planning-item.dans-presse-papier").removeClass("dans-presse-papier");
            const pp = etat.pressePapier;
            if (pp && pp.couper) {
                p.zone.find(".planning-item[data-course]").filter(function () {
                    const d = $(this).data("course");
                    return d && d.item && d.item.name === pp.item.name;
                }).addClass("dans-presse-papier");
            }
        };

        const supprimerActive = () => {
            if (!etat.active) return;
            const seances = seancesDe(caseDe(etat.active.jour, etat.active.half));
            if (!seances.length) return;
            if (seances.length > 1) return Udshed.Messages.info(__("Plusieurs séances dans cette case : ouvrez-la (Entrée) pour choisir."));
            const item = seances[0];
            Udshed.Messages.confirm(__("Supprimer « {0} » ?", [item.intitule_label || item.course_label || item.cours]), () => {
                Udshed.PlanningQueries.deletePlanning(item.name, (r) => apresAction({ type: "suppression", instantane: r && r.instantane }), p.filters());
            });
        };

        // ------------------------------------------------------------------ mode pinceau
        const $bande = $(`<div class="planning-pinceau-bande" style="display:none"></div>`).insertBefore(p.zone.closest("#planning_calendar"));
        const pinceau = (valeurs) => {
            etat.pinceau = valeurs;
            p.zone.toggleClass("mode-pinceau", !!valeurs);
            if (!valeurs) { $bande.hide().empty(); return; }
            $bande.html(`🖌 <b>${__("Mode pinceau")}</b> — ${esc(valeurs.libelle || valeurs.cours)} · ${esc(valeurs.course_type)}${valeurs.salle ? " · " + esc(valeurs.salle) : ""}
                <span class="text-muted">${__("Cliquez les cases vides pour y poser la séance.")}</span>
                <button class="btn btn-xs btn-default planning-pinceau-stop">${__("Arrêter")} <kbd>Échap</kbd></button>`).show();
            $bande.find(".planning-pinceau-stop").on("click", () => pinceau(null));
        };
        // Pinceau chargé avec une séance : nouvelle (fenêtre) ou existante (touche P sur sa case, Alt + clic,
        // bouton « Pinceau » de sa fenêtre). Classe de la séance gardée pour poser hors d'un filtre de classe.
        const lancerPinceau = (v) => {
            if (!peutModifier()) return Udshed.Messages.warning(__("Vous n'avez pas le droit de modifier le planning de cette classe."));
            if (v.libelle) return pinceau(v);
            return frappe.db.get_value("Teaching Unit", v.cours, "intitule_cours")
                .then((r) => pinceau({ ...v, libelle: (r.message || {}).intitule_cours }));
        };
        const valeursDe = (item) => ({
            cours: item.cours, course_type: item.type, mode: item.mode || "En présentiel",
            enseignant: item.enseignant_seance || null, batiment: item.batiment_name || null,
            salle: item.salle_name || null, pendant_stage: item.pendant_stage ? 1 : 0,
            filiere: item.filiere, niveau: item.niveau,
            libelle: item.intitule_label || item.course_label || item.cours,
        });
        const basculerPinceau = () => {
            if (etat.pinceau) return pinceau(null);
            if (!peutModifier()) return Udshed.Messages.warning(__("Vous n'avez pas le droit de modifier le planning de cette classe."));
            // Case active avec une séance : le pinceau part de cette séance.
            const seances = etat.active ? seancesDe(caseDe(etat.active.jour, etat.active.half)) : [];
            if (seances.length === 1) return lancerPinceau(valeursDe(seances[0]));
            if (seances.length > 1) return Udshed.Messages.info(__("Plusieurs séances dans cette case : ouvrez celle à reproduire et utilisez son bouton « Pinceau » (ou Alt + clic sur la séance)."));
            Udshed.Dialogs.openCreatePlanningDialog(p.filters(), null, null, null, p.userContext, null, { pinceau: lancerPinceau });
        };
        const poser = (jour, half) => {
            const { libelle, filiere, niveau, ...v } = etat.pinceau;
            const f = p.filters();
            return frappe.xcall("udshed.api.planning_calendar.create_planning", {
                academic_year: f.academic_year, ...v, day_of_week: frappe.datetime.obj_to_str(dateDe(jour)),
                half_day: half, filiere: f.filiere || filiere, niveau: f.niveau || niveau, materiels: "[]",
            }).then((r) => {
                activer(jour, half);
                return apresAction({ type: "creation", name: r && r.data && r.data.name });
            }).catch((err) => Udshed.Messages.error(err, __("Case refusée")));
        };

        // ------------------------------------------------------------------ souris
        // Un clic sélectionne la case (pour copier, couper, supprimer, pinceau…) ; un double-clic l'ouvre.
        // Exceptions au simple clic : événement (sa fiche), Alt + clic (pinceau), mode pinceau (pose).
        p.wrapper.on("click", ".planning-cell", function (event) {
            const $c = $(this);
            const jour = $c.data("day"), half = String($c.data("half"));
            activer(jour, half);
            const evenement = $(event.target).closest("[data-evenement]").data("evenement");
            if (evenement) {
                if (frappe.model.can_read("Evenement")) frappe.set_route("Form", "Evenement", evenement);
                return;
            }
            const $carte = $(event.target).closest(".planning-item[data-course]");
            // Alt + clic sur une séance : le pinceau prend cette séance.
            if (event.altKey && $carte.length) {
                const d = $carte.data("course");
                if (d && d.item && d.item.name) lancerPinceau(valeursDe(d.item));
                return;
            }
            if (etat.pinceau) {
                if ($c.hasClass("hors-planning") && !$carte.length) return refuserHorsPlanning();
                if ($carte.length || !estLibre($c)) {
                    Udshed.Messages.info(__("Case déjà occupée : le pinceau ne pose que dans les cases vides."));
                    return;
                }
                poser(jour, half);
            }
        });
        p.wrapper.on("dblclick", ".planning-cell", function (event) {
            if (etat.pinceau || event.altKey) return;
            if ($(event.target).closest("[data-evenement]").length) return;
            window.getSelection && window.getSelection().removeAllRanges();
            const $c = $(this);
            const jour = $c.data("day"), half = String($c.data("half"));
            const $carte = $(event.target).closest(".planning-item[data-course]");
            activer(jour, half);
            if ($c.hasClass("hors-planning") && !$carte.length) {
                refuserHorsPlanning();
                return;
            }
            if ($c.data("occupe") && !$carte.length) {
                Udshed.Messages.warning(__("Créneau occupé par l'événement « {0} » : aucun cours ne peut y être programmé.", [String($c.data("occupe"))]));
                return;
            }
            if (!peutModifier()) {
                Udshed.Messages.warning(__("Vous n'avez pas le droit de modifier ce créneau."));
                return;
            }
            const d = $carte.length ? $carte.data("course") : null;
            ouvrirCase(jour, half, d && d.item && d.item.name ? d.item : null);
        });

        // Glisser une séance : déplacer ; avec Ctrl (ou Alt) : copier.
        p.wrapper.on("dragstart", ".planning-item[draggable=true]", function (e) {
            const d = $(this).data("course");
            if (!d || !d.item || !d.item.name || !peutModifier()) { e.preventDefault(); return; }
            etat.glisse = d.item;
            e.originalEvent.dataTransfer.effectAllowed = "copyMove";
            e.originalEvent.dataTransfer.setData("text/plain", String(d.item.name));
            $(this).addClass("en-deplacement");
        });
        p.wrapper.on("dragend", ".planning-item", function () {
            $(this).removeClass("en-deplacement");
            p.zone.find(".planning-cell.cible-depot").removeClass("cible-depot");
            etat.glisse = null;
        });
        p.wrapper.on("dragover", ".planning-cell", function (e) {
            if (!etat.glisse || $(this).hasClass("occupe-evenement") || $(this).hasClass("hors-planning")) return;
            e.preventDefault();
            e.originalEvent.dataTransfer.dropEffect = (e.ctrlKey || e.altKey) ? "copy" : "move";
            $(this).addClass("cible-depot");
        });
        p.wrapper.on("dragleave", ".planning-cell", function () { $(this).removeClass("cible-depot"); });
        p.wrapper.on("drop", ".planning-cell", function (e) {
            e.preventDefault();
            const item = etat.glisse;
            $(this).removeClass("cible-depot");
            if (!item) return;
            if ($(this).hasClass("hors-planning")) return refuserHorsPlanning();
            const jour = $(this).data("day"), half = String($(this).data("half"));
            const copie = e.ctrlKey || e.altKey;
            if (!copie && String(item.period) === half && Udshed.DateUtils.dayNameFromServerDate(item.date) === jour) return;
            deplacerOuCopier(item, jour, half, copie);
        });

        // ------------------------------------------------------------------ clavier
        const enSaisie = (t) => t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
        const fenetreOuverte = () => $(".modal.show, .udshed-message-overlay").length > 0;
        const touches = (e) => {
            if (!surLaPage() || fenetreOuverte() || enSaisie(e.target)) return;
            const k = e.key, ctrl = e.ctrlKey || e.metaKey;
            const agir = (fn) => { e.preventDefault(); e.stopImmediatePropagation(); fn(); };
            if (k === "?" || (k === "/" && e.shiftKey)) return agir(aide);
            if (ctrl && (k === "z" || k === "Z")) return agir(() => S.annulerDerniere());
            if (ctrl && (k === "c" || k === "C")) return agir(() => copier(false));
            if (ctrl && (k === "x" || k === "X")) return agir(() => copier(true));
            if (ctrl && (k === "v" || k === "V")) return agir(coller);
            if (ctrl || e.altKey && !["ArrowLeft", "ArrowRight"].includes(k)) return;
            if (k === "PageUp" || (e.altKey && k === "ArrowLeft")) return agir(() => p.semainePrecedente());
            if (k === "PageDown" || (e.altKey && k === "ArrowRight")) return agir(() => p.semaineSuivante());
            if (k === "t" || k === "T") return agir(() => p.aujourdhui());
            if (k === "ArrowLeft") return agir(() => deplacerActive(-1, 0));
            if (k === "ArrowRight") return agir(() => deplacerActive(1, 0));
            if (k === "ArrowUp") return agir(() => deplacerActive(0, -1));
            if (k === "ArrowDown") return agir(() => deplacerActive(0, 1));
            if (k === "Enter" && etat.active) {
                return agir(() => {
                    if (etat.pinceau) return poser(etat.active.jour, etat.active.half);
                    if (!peutModifier()) return Udshed.Messages.warning(__("Vous n'avez pas le droit de modifier ce créneau."));
                    ouvrirCase(etat.active.jour, etat.active.half);
                });
            }
            if ((k === "Delete" || k === "Backspace") && etat.active && peutModifier()) return agir(supprimerActive);
            if (k === "p" || k === "P") return agir(basculerPinceau);
            if (k === "Escape") {
                if (etat.pinceau) return agir(() => pinceau(null));
                if (etat.pressePapier) return agir(() => { etat.pressePapier = null; marquerPressePapier(); });
                if (etat.active) return agir(() => activer(null));
            }
        };
        // Phase de capture : « ? » ouvre l'aide du planning plutôt que la liste générale de Frappe.
        window.addEventListener("keydown", touches, true);

        // ------------------------------------------------------------------ aide
        const aide = () => {
            const ligne = (t, d) => `<tr><td style="white-space:nowrap">${t}</td><td>${d}</td></tr>`;
            const kbd = (...k) => k.map((x) => `<kbd>${x}</kbd>`).join(" + ");
            new frappe.ui.Dialog({
                title: __("Raccourcis du planning"),
                size: "large",
                fields: [{ fieldtype: "HTML", options: `<table class="table table-sm planning-aide-raccourcis"><tbody>
                    <tr><th colspan="2">${__("Se déplacer")}</th></tr>
                    ${ligne(`${kbd("Page préc.")} / ${kbd("Page suiv.")} · ${kbd("Alt", "←")} / ${kbd("Alt", "→")}`, __("Semaine précédente / suivante"))}
                    ${ligne(kbd("T"), __("Revenir à la semaine actuelle"))}
                    ${ligne(`${__("Clic")} · ${kbd("←")} ${kbd("→")} ${kbd("↑")} ${kbd("↓")}`, __("Sélectionner une case de la grille"))}
                    <tr><th colspan="2">${__("Saisir")}</th></tr>
                    ${ligne(`${__("Double-clic")} · ${kbd("Entrée")}`, __("Ouvrir la case : modifier sa séance, ou en créer une"))}
                    ${ligne(kbd("Ctrl", "S"), __("Valider la fenêtre ouverte"))}
                    ${ligne(kbd("Échap"), __("Fermer la fenêtre, arrêter le pinceau, vider le presse-papier"))}
                    ${ligne(__("« Créer et continuer »"), __("Crée la séance et ouvre la case libre suivante avec les mêmes choix"))}
                    ${ligne(kbd("P"), __("Mode pinceau : sur une case qui contient une séance, le pinceau prend cette séance ; sinon choisir la séance à poser. Puis cliquer les cases vides"))}
                    ${ligne(`${kbd("Alt")} + ${__("clic sur une séance")}`, __("Pinceau avec cette séance (aussi : bouton « Pinceau » de sa fenêtre)"))}
                    <tr><th colspan="2">${__("Modifier")}</th></tr>
                    ${ligne(__("Glisser une séance"), __("La déplacer (cahier de texte, pointage et matériel conservés)"))}
                    ${ligne(`${__("Glisser")} + ${kbd("Ctrl")}`, __("La copier"))}
                    ${ligne(`${kbd("Ctrl", "C")} / ${kbd("Ctrl", "X")} puis ${kbd("Ctrl", "V")}`, __("Copier / couper la séance de la case, puis la coller dans la case choisie"))}
                    ${ligne(kbd("Suppr"), __("Supprimer la séance de la case (avec confirmation)"))}
                    ${ligne(kbd("Ctrl", "Z"), __("Annuler la dernière action (création, suppression, déplacement, copie, répétition)"))}
                    ${ligne(kbd("?"), __("Afficher cette aide"))}
                    </tbody></table>
                    <p class="text-muted small">${__("Les mêmes contrôles qu'une saisie dans la fenêtre s'appliquent toujours : conflits de classe, d'enseignant et de salle, stages, événements, jours non planifiables.")}</p>` }],
            }).show();
        };

        return {
            apresAction,
            aide,
            basculerPinceau,
            // Après chaque rendu de la grille : case active et presse-papier restent visibles.
            apresRendu() {
                if (etat.active) activer(etat.active.jour, etat.active.half);
                marquerPressePapier();
            },
            arreter() { pinceau(null); },
        };
    },
};
