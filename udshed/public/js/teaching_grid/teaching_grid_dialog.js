window.Udshed = window.Udshed || {};
window.Udshed.TeachingGrid = window.Udshed.TeachingGrid || {};

window.Udshed.TeachingGrid.Dialog = {
    
    
// Ouvrir le dialogue d'assignation des enseignants
open_teacher_assignment_dialog(courseCode,teachingUnitCode, rowIndex, colIndex,filters,callbackFunction) {
    
    // Créer un dialogue avec un grid lié au child table de votre doctype
    var dialog = new frappe.ui.Dialog({
        title: __('Gestion des enseignants - {0}', [courseCode]),
        size: 'large',
        fields: [
            {
                fieldtype: 'HTML',
                fieldname: 'info_html',
                options: `<div class="alert alert-info">
                    <i class="fa fa-info-circle"></i> 
                    Gérez les enseignants assignés à ce cours. Les modifications sont automatiquement sauvegardées.
                    ${__("Un cours lié à d'autres cours a les mêmes enseignants partout : la modification s'applique à tous les cours liés.")}
                </div>`
            },
            {
                fieldtype: 'Section Break'
            },
            {
                fieldtype: 'Table',
                fieldname: 'table_enseignant',
                label: __('Enseignants'),
                options: 'Course Teacher Item',
                description: 'Liste des enseignants pour ce cours',
                fields: [
                    {
                        fieldtype: 'Link',
                        fieldname: 'enseignant',
                        label: 'Enseignant',
                        options: 'Teacher', // Votre doctype enseignant
                        in_list_view: 1,
                        reqd: 1,
                        columns: 4
                    },
                    {
                        fieldtype: 'Select',
                        fieldname: 'type_de_cours',
                        label: 'Type',
                        options: [
                            "Cours Magistral (CM)",
                            "Travaux Pratique (TP)",
                            "Travaux Dirigés (TD)"
                        ],
                        default: 'Cours Magistral (CM)',
                        in_list_view: 1,
                        columns: 3
                    }
                ],
            },
            {
                fieldtype: 'Section Break'
            },
            {
                fieldtype: 'HTML',
                fieldname: 'preview_html',
                options: '<div class="teacher-hours-preview">Prévisualisation de la répartition des heures</div>'
            }
        ],
        data:[],
        primary_action_label: __('Enregistrer'),        
        primary_action: function(values) {
            console.log("Field ",values)
            Udshed.TeachingGrid.UtilsQueries.update_teacher_list(teachingUnitCode,values.table_enseignant?values.table_enseignant:[],()=>{
                    dialog.hide()
                    callbackFunction()
                }
            );
        }
    });

    // Charger les données du cours pour la prévisualisation
    Udshed.TeachingGrid.Dialog.load_course_data_for_preview(teachingUnitCode, dialog,filters.academic_year);
        
    dialog.show();
},

load_course_data_for_preview(teachingUnitCode,dialog,academic_year)
{
    Udshed.TeachingGrid.UtilsQueries.load_doctype(
        {
            doctype: 'Teaching Unit',
            filters: {
                'name': teachingUnitCode,
            },
            fields: ['*']
        },
        (data)=>{
            if(!data) return;
            teacher_list = data.table_enseignant
            console.log("Teacher list ",teacher_list)
            // Récupérer le grid
            var grid = dialog.fields_dict.table_enseignant.grid;

            // Ajouter les données existantes
            if (teacher_list && teacher_list.length > 0) {
                grid.df.data = teacher_list.map((t)=>({
                    enseignant:t.enseignant,
                    type_de_cours: t.type_de_cours
                }))
                grid.refresh();
            } else {
                // Vider le grid
                grid.df.data = [];
                grid.refresh();
            }

        },
        "Chargement de la liste des enseignants du cours",
    )
},

// Mettre à jour la prévisualisation à partir du grid
update_teacher_preview_from_grid(courseDocName,teachingUnitName, dialog) {

    
    // Récupérer les données du grid
    var gridData = dialog.fields_dict.teachers.grid.get_data();
    
    // Créer un objet cours temporaire avec les données du grid
    Udshed.TeachingGrid.UtilsQueries.load_doctype_list(
        {
            doctype: 'Teaching Unit',
            name: teachingUnitName
        },
        (data)=>{
            if(data){
                var tempDoc = r.message;
                tempDoc.teachers = gridData;
                Udshed.TeachingGrid.Dialog.update_teacher_preview(tempDoc, dialog);
            }
        }
    )
},
   	 
open_course_editor(filters, cours, onDone = () => {}) {
    const esc = frappe.utils.escape_html;
    const TYPES = ["Cours Magistral (CM)", "Travaux Dirigés (TD)", "Travaux Pratique (TP)"];
    Promise.all([
        frappe.call({ method: "udshed.api.grille_edition.infos_cours", args: { ...filters, teaching_unit: cours.teaching_unit } }),
        frappe.call({ method: "udshed.api.teaching_grid.lister_ues", args: { ...filters } }),
    ]).then(([r1, r2]) => {
        const info = r1.message;
        const ues = (r2.message || []).filter((u) => !u.semestre || u.semestre === filters.semestre)
            .map((u) => ({ value: u.code, label: `${u.code} — ${u.intitule || ""}` }));
        ues.push({ value: "__nouvelle__", label: __("+ Nouvelle UE") });
        const partage = (info.autres_classes || []).length;
        const alertes = [
            partage ? `<div class="alert alert-info small mb-2">${__("Tronc commun avec {0} : code, intitulé, heures, UE et enseignants valent pour toutes ces classes ; les crédits restent propres à chaque classe.", [esc(info.autres_classes.join(", "))])}</div>` : "",
            (info.cours_lies || []).length ? `<div class="alert alert-info small mb-2">${__("Cours lié à {0} : les enseignants sont communs, les modifier ici les modifie sur tous les cours liés.", [esc(info.cours_lies.map((c) => `${c.code} — ${c.intitule || ""} (${(c.classes || []).join(", ")})`).join(" ; "))])}</div>` : "",
            info.donnees ? `<div class="alert alert-warning small mb-2">${__("Ce cours a déjà des données ({0}). Un changement de code est répercuté partout (notes, résultats, planning, délibérations…).", [esc(info.donnees)])}</div>` : "",
        ].join("");

        const d = new frappe.ui.Dialog({
            title: __("Modifier le cours {0}", [info.code]),
            size: "large",
            fields: [
                { fieldtype: "HTML", options: alertes },
                { fieldtype: "Data", fieldname: "code", label: __("Code du cours"), reqd: 1, default: info.code },
                { fieldtype: "Data", fieldname: "intitule_cours", label: __("Intitulé"), reqd: 1, default: info.intitule_cours },
                { fieldtype: "Float", fieldname: "credits", label: __("Crédits (pour cette classe)"), default: info.credits },
                { fieldtype: "Check", fieldname: "optionnelle", label: __("Matière optionnelle"), default: info.optionnelle,
                  description: __("Pas obligatoire : sans note elle ne bloque pas l'UE, avec une note elle ne compte que si elle améliore la moyenne.") },
                { fieldtype: "Check", fieldname: "est_un_stage", label: __("Est un stage"), default: info.est_un_stage,
                  description: __("Programmé sans enseignant, obligatoirement en type « Stage ».") },
                { fieldtype: "Column Break" },
                { fieldtype: "Select", fieldname: "ue_code", label: __("UE"), options: ues, default: info.ue_code, hidden: !info.avec_ue },
                { fieldtype: "Data", fieldname: "ue_nouveau_code", label: __("Code de la nouvelle UE"), depends_on: "eval:doc.ue_code==='__nouvelle__'" },
                { fieldtype: "Data", fieldname: "ue_intitule", label: __("Intitulé de la nouvelle UE"), depends_on: "eval:doc.ue_code==='__nouvelle__'" },
                { fieldtype: "Section Break", label: __("Volume horaire") },
                { fieldtype: "Int", fieldname: "nombre_dheure_cm", label: "CM", default: info.nombre_dheure_cm },
                { fieldtype: "Int", fieldname: "nombre_dheure_td", label: "TD", default: info.nombre_dheure_td },
                { fieldtype: "Column Break" },
                { fieldtype: "Int", fieldname: "nombre_dheure_tp", label: "TP", default: info.nombre_dheure_tp },
                { fieldtype: "Int", fieldname: "nombre_dheure_tpe", label: "TPE", default: info.nombre_dheure_tpe },
                { fieldtype: "Section Break", label: __("Enseignants") },
                {
                    fieldtype: "Table", fieldname: "enseignants", label: __("Enseignants"), cannot_add_rows: false,
                    data: (info.enseignants || []).map((e) => ({ ...e })),
                    fields: [
                        { fieldtype: "Link", fieldname: "enseignant", label: __("Enseignant"), options: "Teacher", in_list_view: 1, reqd: 1, columns: 6 },
                        { fieldtype: "Select", fieldname: "type_de_cours", label: __("Type"), options: TYPES, default: TYPES[0], in_list_view: 1, columns: 4 },
                    ],
                },
            ],
            primary_action_label: __("Enregistrer"),
            primary_action(v) {
                const nouvelleUe = v.ue_code === "__nouvelle__";
                if (nouvelleUe && !(v.ue_nouveau_code || "").trim()) {
                    Udshed.Messages.validation(__("Indiquez le code de la nouvelle UE."));
                    return;
                }
                const valeurs = {
                    code: (v.code || "").trim(),
                    intitule_cours: (v.intitule_cours || "").trim(),
                    credits: v.credits,
                    optionnelle: v.optionnelle ? 1 : 0,
                    est_un_stage: v.est_un_stage ? 1 : 0,
                    nombre_dheure_cm: v.nombre_dheure_cm, nombre_dheure_td: v.nombre_dheure_td,
                    nombre_dheure_tp: v.nombre_dheure_tp, nombre_dheure_tpe: v.nombre_dheure_tpe,
                    enseignants: (v.enseignants || []).filter((e) => e.enseignant)
                        .map((e) => ({ enseignant: e.enseignant, type_de_cours: e.type_de_cours || TYPES[0] })),
                };
                if (info.avec_ue) {
                    valeurs.ue_code = nouvelleUe ? v.ue_nouveau_code.trim() : v.ue_code;
                    if (nouvelleUe) valeurs.ue_intitule = (v.ue_intitule || "").trim();
                }
                const cle = (l) => l.map((e) => `${e.enseignant}|${e.type_de_cours}`).sort().join(",");
                const communModifie = valeurs.code !== info.code || valeurs.intitule_cours !== info.intitule_cours
                    || ["nombre_dheure_cm", "nombre_dheure_td", "nombre_dheure_tp", "nombre_dheure_tpe"].some((k) => (valeurs[k] || 0) !== (info[k] || 0))
                    || (info.avec_ue && valeurs.ue_code !== info.ue_code)
                    || valeurs.optionnelle !== (info.optionnelle || 0)
                    || valeurs.est_un_stage !== (info.est_un_stage || 0)
                    || cle(valeurs.enseignants) !== cle(info.enseignants || []);
                const envoyer = (confirme, pour_cette_classe) => frappe.call({
                    method: "udshed.api.grille_edition.enregistrer_cours",
                    args: { ...filters, teaching_unit: info.teaching_unit, valeurs, appliquer_au_tronc_commun: confirme ? 1 : 0,
                            pour_cette_classe: pour_cette_classe ? 1 : 0 },
                    freeze: true,
                    freeze_message: __("Enregistrement du cours…"),
                    callback: (r) => {
                        const res = r.message || {};
                        d.hide();
                        Udshed.Messages.success(__("Cours enregistré."));
                        (res.avertissements || []).forEach((a) => Udshed.Messages.warning(a));
                        onDone();
                    },
                    error: (err) => Udshed.Messages.error(err, __("Modification refusée")),
                });
                if (partage && communModifie) {
                    Udshed.TeachingGrid.Dialog.choisir_portee(
                        __("Ce cours est commun à plusieurs classes (tronc commun)."),
                        () => envoyer(true, false), () => envoyer(false, true));
                } else if (valeurs.code !== info.code) {
                    frappe.confirm(__("Le code {0} deviendra {1} partout où ce cours est utilisé.", [esc(info.code), esc(valeurs.code)])
                        + "<br>" + __("Continuer ?"), () => envoyer(false, false));
                } else {
                    envoyer(false, false);
                }
            },
            // Même accès que la fiche de l'UE : voir, délier ou lier la matière.
            secondary_action_label: __("Matières liées"),
            secondary_action() { d.hide(); Udshed.TeachingGrid.Dialog.open_liaisons_matiere(filters, info.teaching_unit, onDone); },
        });
        d.show();
    });
},

// Cours ou UE commun à plusieurs classes : modifier pour toutes, ou seulement pour cette classe (qui prend alors sa
// propre matière / UE, de même code, liée à la commune : chaque classe garde son intitulé).
choisir_portee(message, onToutes, onClasse) {
    const d = new frappe.ui.Dialog({
        title: __("Élément commun à plusieurs classes"),
        fields: [{ fieldtype: "HTML", options: `<p>${message}</p><p class="text-muted small">${__("« Seulement pour cette classe » : la classe garde le même code avec ses propres valeurs ; les deux restent liés (même enseignement).")}</p>` }],
        primary_action_label: __("Seulement pour cette classe"),
        primary_action() { d.hide(); onClasse(); },
        secondary_action_label: __("Pour toutes les classes"),
        secondary_action() { d.hide(); onToutes(); },
    });
    d.show();
},

// UE liées entre classes : chaque matière d'une UE correspond à exactement une matière de l'autre (bijection).
open_liaisons_ue(filters, ueCode, onDone = () => {}) {
    const esc = frappe.utils.escape_html;
    const API = "udshed.api.liaisons_grille.";
    frappe.call({ method: API + "etat_ue", args: { ...filters, ue_code: ueCode } }).then((r) => {
        const etat = r.message || {};
        if (!etat.groupe) {
            const d = new frappe.ui.Dialog({
                title: __("Lier l'UE {0} à une UE d'une autre classe", [ueCode]),
                fields: [
                    { fieldtype: "HTML", options: `<p class="text-muted small">${__("Deux UE liées représentent la même UE dans des classes différentes : chacune garde son intitulé, et chaque matière de l'une est liée à une matière de l'autre (planifiées ensemble).")}</p>` },
                    { fieldtype: "Select", fieldname: "autre_ue", label: __("UE de l'autre classe"), reqd: 1,
                      options: [{ value: "", label: "" }].concat((etat.liables || []).map((u) => ({
                          value: u.name, label: `${u.code} — ${u.intitule || ""} (${(u.classes || []).join(", ")})` }))) },
                ],
                primary_action_label: __("Lier"),
                primary_action(v) {
                    frappe.call({ method: API + "lier", args: { ...filters, ue_code: ueCode, autre_ue: v.autre_ue }, freeze: true })
                        .then(() => { d.hide(); onDone(); Udshed.TeachingGrid.Dialog.open_liaisons_ue(filters, ueCode, onDone); });
                },
            });
            d.show();
            return;
        }
        const ues = etat.ues || [];
        const moi = ues.find((u) => u.name === etat.ue) || ues[0];
        const autres = ues.filter((u) => u.name !== moi.name);
        const actuelles = {};
        (etat.lignes || []).forEach((l) => { if (l[moi.name]) actuelles[l[moi.name]] = l; });
        const lignes = moi.matieres.map((m) => `<tr><td><b>${esc(m.code)}</b> — ${esc(m.intitule)}</td>${autres.map((u) => `
            <td><select class="form-control input-sm tg-paire" data-moi="${esc(m.teaching_unit)}" data-ue="${esc(u.name)}">
                <option value="">${__("— aucune —")}</option>
                ${u.matieres.map((x) => `<option value="${esc(x.teaching_unit)}" ${(actuelles[m.teaching_unit] || {})[u.name] === x.teaching_unit ? "selected" : ""}>${esc(x.code)} — ${esc(x.intitule)}</option>`).join("")}
            </select></td>`).join("")}</tr>`).join("");
        const d = new frappe.ui.Dialog({
            title: __("Matières liées — UE {0}", [moi.code]), size: "extra-large",
            fields: [{ fieldtype: "HTML", fieldname: "table", options: `
                ${etat.complete ? "" : `<div class="alert alert-warning small">${__("Correspondance incomplète : chaque matière doit être liée à exactement une matière de chaque UE liée (les UE doivent avoir le même nombre de matières).")}</div>`}
                <p class="text-muted small">${__("Chaque classe garde ses intitulés. Choisissez, pour chaque matière de cette classe, la matière correspondante de l'autre classe.")}</p>
                <table class="table table-bordered table-sm"><thead><tr>
                    <th>${esc(moi.code)} — ${esc(moi.intitule)}<br><small class="text-muted">${esc((moi.classes || []).join(", "))}</small></th>
                    ${autres.map((u) => `<th>${esc(u.code)} — ${esc(u.intitule)}<br><small class="text-muted">${esc((u.classes || []).join(", "))}</small></th>`).join("")}
                </tr></thead><tbody>${lignes}</tbody></table>` }],
            primary_action_label: __("Enregistrer la correspondance"),
            primary_action() {
                const parMoi = {};
                d.$wrapper.find(".tg-paire").each(function () {
                    const tu = $(this).val(), m = $(this).data("moi");
                    parMoi[m] = parMoi[m] || { [moi.name]: m };
                    if (tu) parMoi[m][$(this).data("ue")] = tu;
                });
                const choisies = Object.values(parMoi).flatMap((l) => Object.values(l));
                if (new Set(choisies).size !== choisies.length) {
                    Udshed.Messages.validation(__("Une matière ne peut être liée qu'à une seule autre matière."));
                    return;
                }
                frappe.call({ method: API + "enregistrer_paires", args: { ...filters, ue_code: ueCode, lignes: Object.values(parMoi) }, freeze: true })
                    .then((x) => {
                        d.hide();
                        if ((x.message || {}).complete) Udshed.Messages.success(__("Matières liées enregistrées."));
                        else Udshed.Messages.warning(__("Correspondance enregistrée, mais incomplète."));
                        onDone();
                    });
            },
            secondary_action_label: __("Délier les UE"),
            secondary_action() {
                frappe.confirm(__("Délier l'UE {0} ? Ses matières ne seront plus liées à celles des autres classes.", [esc(moi.code)]), () =>
                    frappe.call({ method: API + "delier", args: { ...filters, ue_code: ueCode }, freeze: true })
                        .then(() => { d.hide(); onDone(); }));
            },
        });
        d.show();
    });
},

// Matière liée : toutes les matières du même groupe (autres classes), à délier une par une, ou retirer celle-ci.
// La grille n'est rechargée qu'à la fermeture, si quelque chose a changé.
open_liaisons_matiere(filters, teachingUnit, onDone = () => {}) {
    const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
    const API = "udshed.api.cours_commun.";
    const nom = (m) => `<b>${esc(m.code)}</b> — ${esc(m.intitule)}`;
    const classes = (ms) => esc([...new Set(ms.flatMap((m) => m.classes || []))].join(", ")) || "—";
    let etat = null, modifie = false, d = null;

    const charger = () => frappe.xcall(API + "liaisons_matiere", { teaching_unit: teachingUnit }).then((r) => { etat = r; });

    const ligne = (m, action) => `<tr>
        <td>${nom(m)}${m.ue ? `<div class="text-muted small">${__("UE")} ${esc(m.ue)}</div>` : ""}
            ${m.par_ue ? `<span class="indicator-pill purple" title="${esc(__("Les deux UE sont liées : cette matière fait partie de leur correspondance."))}">${__("via l'UE liée")}</span>` : ""}</td>
        <td>${(m.classes || []).map(esc).join("<br>") || "—"}</td>
        <td>${(m.enseignants || []).map(esc).join("<br>") || "—"}</td>
        <td class="text-right">${m.seances || 0}</td>
        <td class="text-right" style="white-space:nowrap">${action}</td></tr>`;

    const rendre = () => {
        const { matiere, liees } = etat;
        const entete = `<thead><tr><th>${__("Matière")}</th><th>${__("Classes")}</th><th>${__("Enseignants")}</th>
            <th class="text-right">${__("Séances")}</th><th></th></tr></thead>`;
        d.set_title(__("Matières liées — {0}", [matiere.code]));
        d.fields_dict.zone.$wrapper.html(liees.length ? `
            <p class="text-muted small">${__("Ces matières sont un seul enseignement : une séance programmée pour l'une occupe toutes les classes, les heures faites et les notes sont suivies ensemble. Chaque classe garde son code, son intitulé et ses crédits.")}</p>
            <div style="overflow-x:auto"><table class="table table-bordered table-sm">${entete}<tbody>
                ${ligne(matiere, `<span class="text-muted small">${__("cette grille")}</span>`)}
                ${liees.map((m) => ligne(m, `<button class="btn btn-default btn-xs tg-delier" data-tu="${esc(m.teaching_unit)}">${__("Délier")}</button>`)).join("")}
            </tbody></table></div>
            ${liees.some((m) => m.par_ue) ? `<p class="small">${__("L'UE de cette matière est elle-même liée.")}
                <a class="tg-voir-ue" href="#">${__("Voir la correspondance des UE")}</a></p>` : ""}`
            : `<p>${nom(matiere)}</p><p class="text-muted">${__("Cette matière n'est liée à aucune autre matière.")}</p>`);
        // Retirer cette matière d'un groupe de trois ou plus : les autres restent liées entre elles.
        d.get_secondary_btn().toggle(liees.length > 1);
    };

    // Ce qui change concrètement, avant de confirmer.
    const consequences = (retiree, restantes) => {
        const lignes = [];
        if (restantes.length > 1) {
            lignes.push(__("Elle ne sera plus liée à aucune de ces matières : {0}. Celles-ci restent liées entre elles.",
                [restantes.map(nom).join(", ")]));
        }
        if (retiree.seances) {
            lignes.push(__("{0} séance(s) programmée(s) sur {1} restent au planning de {2} et disparaissent de celui de {3}.",
                [retiree.seances, nom(retiree), classes([retiree]), classes(restantes)]));
        }
        const autres = restantes.reduce((s, m) => s + (m.seances || 0), 0);
        if (autres) {
            lignes.push(__("{0} séance(s) programmée(s) sur {1} restent au planning de {2} et disparaissent de celui de {3}.",
                [autres, restantes.map(nom).join(", "), classes(restantes), classes([retiree])]));
        }
        lignes.push(__("Les heures faites, les conflits de planning et les notes seront suivis séparément."));
        if (restantes.some((m) => m.groupe_ue && m.groupe_ue === retiree.groupe_ue)) {
            lignes.push(__("Les UE restent liées : leur correspondance sera signalée incomplète, et un nouvel import de la grille peut relier ces matières. Pour une séparation définitive, déliez aussi les UE."));
        }
        return `<ul style="margin-top:8px">${lignes.map((l) => `<li>${l}</li>`).join("")}</ul>`;
    };

    const delier = (retiree, avec, restantes) => frappe.confirm(
        `${__("Délier {0} ?", [nom(retiree)])}${consequences(retiree, restantes)}`,
        () => frappe.call({
            method: API + "delier_cours",
            args: { teaching_unit: retiree.teaching_unit, avec: avec.teaching_unit },
            freeze: true,
        }).then(() => {
            modifie = true;
            Udshed.Messages.success(__("Liaison supprimée."));
            return charger().then(() => (etat.liees.length ? rendre() : d.hide()));
        })
    );

    charger().then(() => {
        d = new frappe.ui.Dialog({
            title: __("Matières liées"),
            size: "extra-large",
            fields: [{ fieldtype: "HTML", fieldname: "zone" }],
            primary_action_label: __("Lier une autre matière"),
            primary_action() {
                d.hide();
                Udshed.TeachingGrid.CoursCommuns.open({ ...filters }, onDone);
            },
            secondary_action_label: __("Retirer cette matière du groupe"),
            secondary_action() { delier(etat.matiere, etat.liees[0], etat.liees); },
        });
        d.on_hide = () => { if (modifie) { modifie = false; onDone(); } };
        d.$wrapper.on("click", ".tg-delier", function () {
            const tu = $(this).attr("data-tu");
            const m = etat.liees.find((x) => x.teaching_unit === tu);
            if (m) delier(m, etat.matiere, [etat.matiere, ...etat.liees.filter((x) => x !== m)]);
        });
        d.$wrapper.on("click", ".tg-voir-ue", (e) => {
            e.preventDefault();
            const code = etat.matiere.ue_code;
            d.hide();
            Udshed.TeachingGrid.Dialog.open_liaisons_ue(filters, code, onDone);
        });
        rendre();
        d.show();
    });
},

open_ue_editor(filters, ueCode, onDone = () => {}) {
    const esc = frappe.utils.escape_html;
    frappe.call({
        method: "udshed.api.grille_edition.infos_ue",
        args: { ...filters, ue_code: ueCode },
        callback: (r) => {
            const info = r.message;
            const autres = info.autres_classes || [];
            const alertes = [
                autres.length ? `<div class="alert alert-info small mb-2">${__("UE aussi utilisée par {0} : la modification vaudra pour ces classes.", [esc(autres.join(", "))])}</div>` : "",
                info.resultats ? `<div class="alert alert-warning small mb-2">${__("{0} résultat(s) d'UE déjà calculé(s) : ils suivront le nouveau code.", [info.resultats])}</div>` : "",
                `<div class="text-muted small mb-2">${__("Pour déplacer des cours entre UE, utilisez « Organiser les UE » ou la fiche du cours.")}</div>`,
            ].join("");
            const d = new frappe.ui.Dialog({
                title: __("Modifier l'UE {0}", [info.code]),
                fields: [
                    { fieldtype: "HTML", options: alertes },
                    { fieldtype: "Data", fieldname: "code", label: __("Code de l'UE"), reqd: 1, default: info.code },
                    { fieldtype: "Data", fieldname: "intitule", label: __("Intitulé"), reqd: 1, default: info.intitule },
                    { fieldtype: "Check", fieldname: "optionnelle", label: __("UE optionnelle"), default: info.optionnelle,
                      description: __("Pas obligatoire pour valider le niveau : non validée, elle n'est ni exigée ni une dette ; validée, ses crédits sont acquis.") },
                ],
                primary_action_label: __("Enregistrer"),
                primary_action(v) {
                    const envoyer = (pour_cette_classe) => frappe.call({
                        method: "udshed.api.grille_edition.enregistrer_ue",
                        args: { ...filters, ue_code: info.code, code: (v.code || "").trim(), intitule: (v.intitule || "").trim(),
                                optionnelle: v.optionnelle ? 1 : 0, appliquer_aux_autres_classes: autres.length ? 1 : 0,
                                pour_cette_classe: pour_cette_classe ? 1 : 0 },
                        freeze: true,
                        callback: () => { d.hide(); Udshed.Messages.success(__("UE enregistrée.")); onDone(); },
                        error: (err) => Udshed.Messages.error(err, __("Modification refusée")),
                    });
                    const change = (v.code || "").trim() !== info.code || (v.intitule || "").trim() !== info.intitule
                        || (v.optionnelle ? 1 : 0) !== (info.optionnelle || 0);
                    if (autres.length && change) {
                        Udshed.TeachingGrid.Dialog.choisir_portee(
                            __("Cette UE est partagée avec {0}.", [esc(autres.join(", "))]), () => envoyer(false), () => envoyer(true));
                    } else {
                        envoyer(false);
                    }
                },
                secondary_action_label: __("Matières liées / lier l'UE"),
                secondary_action() { d.hide(); Udshed.TeachingGrid.Dialog.open_liaisons_ue(filters, info.code, onDone); },
            });
            d.show();
        },
    });
},

open_add_course_dialog(filters, onDone = () => {}) {
    const d = new frappe.ui.Dialog({
        title: __("Ajouter un cours à la grille"),
        fields: [
            { fieldtype: "HTML", options: `<div class="text-muted small">${__("Si le code existe déjà pour l'année avec le même intitulé, le cours est rattaché à cette classe (tronc commun) avec ses propres crédits. Avec un autre intitulé, la classe garde le sien : une matière liée est créée.")}</div>` },
            { fieldtype: "Data", fieldname: "code", label: __("Code du cours"), reqd: 1 },
            { fieldtype: "Data", fieldname: "intitule_cours", label: __("Intitulé") },
            { fieldtype: "Float", fieldname: "credits", label: __("Crédits (pour cette classe)"), reqd: 1, default: 3 },
            { fieldtype: "Column Break" },
            { fieldtype: "Select", fieldname: "ue_code", label: __("UE") },
            { fieldtype: "Data", fieldname: "ue_intitule", label: __("Intitulé de la nouvelle UE"),
              depends_on: "eval:doc.ue_code==='__nouvelle__'" },
            { fieldtype: "Data", fieldname: "ue_nouveau_code", label: __("Code de la nouvelle UE"),
              depends_on: "eval:doc.ue_code==='__nouvelle__'" },
            { fieldtype: "Section Break", label: __("Volume horaire") },
            { fieldtype: "Int", fieldname: "nombre_dheure_cm", label: "CM", default: 0 },
            { fieldtype: "Int", fieldname: "nombre_dheure_td", label: "TD", default: 0 },
            { fieldtype: "Column Break" },
            { fieldtype: "Int", fieldname: "nombre_dheure_tp", label: "TP", default: 0 },
            { fieldtype: "Int", fieldname: "nombre_dheure_tpe", label: "TPE", default: 0 },
            { fieldtype: "Section Break" },
            { fieldtype: "HTML", fieldname: "coherence" },
        ],
        primary_action_label: __("Ajouter"),
        primary_action(v) {
            const nouvelleUe = v.ue_code === "__nouvelle__";
            frappe.call({
                method: "udshed.api.teaching_grid.ajouter_cours",
                args: {
                    ...filters,
                    code: v.code,
                    intitule_cours: v.intitule_cours,
                    credits: v.credits,
                    ue_code: nouvelleUe ? v.ue_nouveau_code : v.ue_code,
                    ue_intitule: nouvelleUe ? v.ue_intitule : null,
                    nombre_dheure_cm: v.nombre_dheure_cm, nombre_dheure_td: v.nombre_dheure_td,
                    nombre_dheure_tp: v.nombre_dheure_tp, nombre_dheure_tpe: v.nombre_dheure_tpe,
                },
                freeze: true,
                callback: (r) => {
                    const res = r.message || {};
                    d.hide();
                    Udshed.Messages.success(res.rattache ? __("Cours existant rattaché à la classe.") : __("Cours ajouté."));
                    if (res.avertissement) Udshed.Messages.warning(res.avertissement);
                    onDone();
                },
                error: (err) => Udshed.Messages.error(err, __("Ajout impossible")),
            });
        },
    });

    // Rappel en direct de la règle 1 crédit ≈ 10-15 h (CM + TD + TP).
    const majCoherence = () => {
        const v = d.get_values(true) || {};
        const credits = Number(v.credits) || 0;
        const heures = (v.nombre_dheure_cm || 0) + (v.nombre_dheure_td || 0) + (v.nombre_dheure_tp || 0);
        const ok = credits > 0 && heures >= credits * 10 && heures <= credits * 15;
        d.fields_dict.coherence.$wrapper.html(
            `<div class="small ${ok ? "text-success" : "text-warning"}">${__("Norme : {0} à {1} h de CM+TD+TP pour {2} crédit(s) — saisi : {3} h", [credits * 10, credits * 15, credits, heures])}</div>`
        );
    };
    ["credits", "nombre_dheure_cm", "nombre_dheure_td", "nombre_dheure_tp"].forEach((f) => {
        d.fields_dict[f].$input && d.fields_dict[f].$input.on("input change", majCoherence);
    });

    frappe.call({
        method: "udshed.api.teaching_grid.lister_ues",
        args: { ...filters },
        callback: (r) => {
            const ues = (r.message || []).map((u) => ({ value: u.code, label: `${u.code} — ${u.intitule || ""}` }));
            ues.push({ value: "__nouvelle__", label: __("+ Nouvelle UE") });
            d.set_df_property("ue_code", "options", ues);
            majCoherence();
        },
    });
    d.show();
},

open_delete_course_dialog(filters, courses, onDone = () => {}) {
    if (!courses.length) {
        Udshed.Messages.warning(__("Aucun cours dans cette grille."));
        return;
    }
    const d = new frappe.ui.Dialog({
        title: __("Retirer un cours de la grille"),
        fields: [
            {
                fieldtype: "Select", fieldname: "teaching_unit", label: __("Cours"), reqd: 1,
                options: courses.map((c) => ({ value: c.teaching_unit, label: `${c.code} — ${c.title}` })),
                change() { verifier(); },
            },
            { fieldtype: "HTML", fieldname: "etat" },
        ],
        primary_action_label: __("Retirer"),
        primary_action(v) {
            frappe.confirm(__("Retirer définitivement ce cours de la grille de la classe ?"), () => {
                frappe.call({
                    method: "udshed.api.teaching_grid.supprimer_cours",
                    args: { ...filters, teaching_unit: v.teaching_unit },
                    freeze: true,
                    callback: (r) => {
                        const res = r.message || {};
                        d.hide();
                        Udshed.Messages.success(res.supprime
                            ? __("Cours supprimé (il n'était utilisé par aucune autre classe).")
                            : __("Cours retiré de la grille de la classe."));
                        onDone();
                    },
                    error: (err) => Udshed.Messages.error(err, __("Suppression impossible")),
                });
            });
        },
    });
    function verifier() {
        const tu = d.get_value("teaching_unit");
        if (!tu) return;
        frappe.call({
            method: "udshed.api.teaching_grid.dependances_suppression",
            args: { ...filters, teaching_unit: tu },
            callback: (r) => {
                const res = r.message || {};
                const esc = frappe.utils.escape_html;
                let html = res.bloque
                    ? `<div class="alert alert-danger">🔒 ${__("Suppression impossible : ce cours a des données pour cette classe")} (${esc(res.dependances)}).</div>`
                    : `<div class="alert alert-success">${__("Aucune donnée ne dépend de ce cours pour cette classe : il peut être retiré.")}</div>`;
                if ((res.classes_partagees || []).length) {
                    html += `<div class="text-muted small">${__("Cours partagé avec : {0}. Il reste dans leurs grilles.", [esc(res.classes_partagees.join(", "))])}</div>`;
                }
                d.fields_dict.etat.$wrapper.html(html);
                d.get_primary_btn().prop("disabled", Boolean(res.bloque));
            },
        });
    }
    d.show();
    verifier();
},

show_import_dialog(filters, onAfterImported = (data) => {}) {
    const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
    const fmt = (v) => (Number(v) || 0).toLocaleString("fr-FR", { maximumFractionDigits: 2 });
    const STATUTS = {
        nouveau: ["green", __("Nouveau")],
        mis_a_jour: ["blue", __("Mis à jour")],
        ajout_classe: ["orange", __("Ajouté à la classe (tronc commun)")],
        lie: ["purple", __("Matière propre, liée")],
        separe: ["purple", __("Séparé pour cette classe, lié")],
        conserve: ["orange", __("Tronc commun conservé")],
    };
    const STATUTS_UE = {
        nouvelle: ["green", __("Nouvelle UE")],
        liee: ["purple", __("UE propre, liée")],
        separee: ["purple", __("UE séparée pour cette classe, liée")],
        conservee: ["orange", __("UE commune conservée")],
        partagee: ["blue", __("UE commune")],
    };
    let analyse = null;

    const renderPreview = (data) => {
        const s = data.stats;
        const card = (valeur, libelle, couleur) =>
            `<div class="tg-prev-card ${couleur || ""}"><div class="v">${valeur}</div><div class="l">${libelle}</div></div>`;
        const erreurs = data.erreurs.length
            ? `<div class="alert alert-danger"><strong>${__("Erreurs bloquantes")} (${data.erreurs.length})</strong><ul>${
                data.erreurs.map((e) => `<li>${e.ligne ? __("Ligne {0}", [e.ligne]) + " : " : ""}${esc(e.message)}</li>`).join("")
              }</ul></div>`
            : `<div class="alert alert-success">${__("Aucune erreur : le fichier peut être importé.")}</div>`;
        const lignes = data.ues.map((ue) => {
            const [coulUe, libUe] = STATUTS_UE[ue.statut] || ["", ""];
            const avertUe = (ue.avertissements || []).map((a) => `<div class="text-warning small">⚠ ${esc(a)}</div>`).join("");
            const tete = ue.code === "UNKNOW" ? "" : `
                <tr class="tg-prev-ue"><td>${esc(ue.code)}</td><td colspan="4">${esc(ue.intitule)}${avertUe}</td>
                <td>${libUe ? `<span class="indicator-pill ${coulUe}">${libUe}</span>` : ""}</td></tr>`;
            const cours = ue.cours.map((c) => {
                let [couleur, libelle] = STATUTS[c.statut] || ["gray", c.statut];
                if (c.statut === "mis_a_jour" && !(c.changements || []).length) [couleur, libelle] = ["gray", __("Inchangé")];
                const heures = (c.nombre_dheure_cm || 0) + (c.nombre_dheure_td || 0) + (c.nombre_dheure_tp || 0);
                const avert = (c.avertissements || []).map((a) => `<div class="text-warning small">⚠ ${esc(a)}</div>`).join("");
                const changements = (c.changements || []).map((x) =>
                    `<div class="small tg-prev-diff"><span class="text-muted">${esc(x.champ)} :</span> <s>${esc(x.avant === null || x.avant === "" ? "—" : x.avant)}</s> → <strong>${esc(x.apres === null || x.apres === "" ? "—" : x.apres)}</strong></div>`
                ).join("");
                return `<tr>
                    <td class="text-muted">${c.ligne}</td>
                    <td><strong>${esc(c.code)}</strong> ${esc(c.intitule_cours)}${changements}${avert}</td>
                    <td class="text-right">${fmt(c.credits)}</td>
                    <td class="text-right">${fmt(heures)} h</td>
                    <td>${(c.enseignants || []).length}${(c.enseignants_ignores || []).length ? ` <span class="text-warning" title="${__("Enseignant(s) inconnu(s) : case laissée vide")}">+${c.enseignants_ignores.length} ?</span>` : ""}</td>
                    <td><span class="indicator-pill ${couleur}">${libelle}</span></td>
                </tr>`;
            }).join("");
            return tete + cours;
        }).join("");
        const retraits = data.retraits.length ? `
            <h6 class="mt-3">${__("Cours absents du fichier (actuellement dans la grille de la classe)")}</h6>
            <ul class="small">${data.retraits.map((r) => r.bloque
                ? `<li>🔒 <strong>${esc(r.code)}</strong> ${esc(r.intitule)} : <span class="text-danger">${__("conservé")}</span> (${esc(r.dependances)})</li>`
                : `<li>🗑 <strong>${esc(r.code)}</strong> ${esc(r.intitule)} : ${__("sera retiré de la classe")}</li>`).join("")}</ul>` : "";
        return `
            <div class="tg-prev">
                <div class="tg-prev-cards">
                    ${card(s.ues_nouvelles + s.ues_existantes + (s.ues_liees || 0), __("UE"))}
                    ${card(s.cours_nouveaux, __("Cours nouveaux"), "green")}
                    ${card((s.cours_lies || 0) + (s.ues_liees || 0), __("Liaisons (intitulés conservés)"), (s.cours_lies || s.ues_liees) ? "blue" : "")}
                    ${card(s.cours_modifies + s.cours_ajoutes_a_la_classe, __("Cours modifiés"), "blue")}
                    ${card(s.cours_retires, __("Retirés"), s.cours_retires ? "orange" : "")}
                    ${card(fmt(s.total_credits), __("Crédits"))}
                    ${card(s.enseignants_ignores, __("Enseignants inconnus"), s.enseignants_ignores ? "orange" : "")}
                    ${card(s.avertissements, __("Avertissements"), s.avertissements ? "orange" : "")}
                </div>
                ${data.colonnes ? `<div class="small text-muted mb-2"><strong>${__("Colonnes reconnues")}</strong>
                    ${data.mode_colonnes === "position" ? `(${__("en-têtes non reconnus : ordre du modèle utilisé")})` : ""} :
                    ${Object.entries(data.colonnes).map(([role, entete]) => `${esc(role)} ← « ${esc(entete)} »`).join(" · ")}</div>` : ""}
                ${erreurs}
                <div class="tg-prev-table"><table class="table table-sm table-bordered">
                    <thead><tr><th>${__("Ligne")}</th><th>${__("Cours")}</th><th class="text-right">${__("Crédits")}</th>
                    <th class="text-right">CM+TD+TP</th><th>${__("Ens.")}</th><th>${__("Action")}</th></tr></thead>
                    <tbody>${lignes || `<tr><td colspan="6" class="text-muted">${__("Aucun cours")}</td></tr>`}</tbody>
                </table></div>
                ${retraits}
            </div>
            <style>
                .tg-prev-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px;margin-bottom:12px}.tg-prev-diff s{color:var(--text-muted)}
                .tg-prev-card{border:1px solid var(--border-color);border-radius:8px;padding:8px;text-align:center}
                .tg-prev-card .v{font-size:18px;font-weight:700}.tg-prev-card .l{font-size:11px;color:var(--text-muted)}
                .tg-prev-card.green .v{color:var(--green-600)}.tg-prev-card.blue .v{color:var(--blue-600)}.tg-prev-card.orange .v{color:var(--orange-600)}
                .tg-prev-table{max-height:380px;overflow:auto}.tg-prev-ue td{background:#eef3f8;font-weight:600}
                @media (max-width:768px){.tg-prev-cards{grid-template-columns:repeat(3,1fr)}}
            </style>`;
    };

    const d = new frappe.ui.Dialog({
        title: __('Importer une grille'),
        size: 'extra-large',
        fields: [
            {
                fieldtype: 'HTML',
                fieldname: 'template_info',
                options: `
                    <div class="alert alert-primary" style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
                        <div><i class="fa fa-download"></i> <strong>${__("Téléchargez d'abord le modèle")}</strong> ${__("pour respecter le format attendu.")}</div>
                        <button class="btn btn-sm btn-default download-template-btn"><i class="fa fa-file-excel-o"></i> ${__("Télécharger le modèle")}</button>
                    </div>`
            },
            {
                fieldtype: 'Attach',
                fieldname: 'file',
                label: __('Fichier Excel'),
                reqd: 1,
                description: __('Format .xlsx. Une prévisualisation est affichée avant tout import.'),
                change() {
                    analyse = null;
                    d.fields_dict.preview.$wrapper.empty();
                    d.set_primary_action(__('Prévisualiser'), previsualiser);
                }
            },
            { fieldtype: 'HTML', fieldname: 'preview' }
        ],
        primary_action_label: __('Prévisualiser'),
        primary_action: previsualiser,
    });

    function previsualiser(values) {
        const file_url = (values && values.file) || d.get_value('file');
        if (!file_url) {
            Udshed.Messages.validation(__('Joignez un fichier Excel.'));
            return;
        }
        Udshed.TeachingGrid.UtilsQueries.preview_import({ file_url, ...filters }, (data) => {
            if (!data) return;
            analyse = data;
            d.fields_dict.preview.$wrapper.html(renderPreview(data));
            if (data.erreurs.length) {
                d.set_primary_action(__('Corrigez le fichier puis rejoignez-le'), () => {
                    Udshed.Messages.warning(__("L'import est impossible tant que le fichier contient des erreurs."));
                });
                return;
            }
            d.set_primary_action(__('Confirmer l\'import'), () => importer(file_url));
        });
    }

    function importer(file_url) {
        if (!analyse || analyse.erreurs.length) return;
        Udshed.TeachingGrid.UtilsQueries.import_grid({ file_url, ...filters }, (data) => {
            if (!data || !data.status) return;
            d.hide();
            frappe.utils.play_sound("submit");
            const r = data.data;
            Udshed.Messages.dialog({
                title: __('Import réussi'),
                message: __("UE créées : {0}\nCours créés : {1}\nCours mis à jour : {2}\nCours retirés : {3}\nCours conservés (données existantes) : {4}\nEnseignants inconnus (cases laissées vides) : {5}",
                    [r.ues_created, r.courses_created, r.courses_updated, r.courses_deleted, r.courses_kept, (data.analyse || {}).enseignants_ignores || 0]),
                type: 'success'
            });
            onAfterImported(data);
        });
    }

    d.$wrapper.find('.download-template-btn').on('click', () => Udshed.TeachingGrid.UtilsQueries.download_template());
    d.show();
},
    

}
