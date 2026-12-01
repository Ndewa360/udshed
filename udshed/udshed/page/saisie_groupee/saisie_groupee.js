// Saisie groupée : une matière enseignée à plusieurs classes (tronc commun ou matières liées), toutes les classes sur
// un seul écran, regroupées par classe. Chaque note est enregistrée dans la matière de la classe de l'étudiant
// (mêmes contrôles et même calcul que la saisie classique) ; crédits, résultats et PV restent par classe.
frappe.pages["saisie-groupee"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Saisie groupée des notes"), single_column: true });
	const API = "udshed.api.saisie_groupee.";
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
	const annee = (window.Udshed && Udshed.Session && Udshed.Session.annee()) || frappe.defaults.get_user_default("academic_year");
	const etat = { semestre: "", matiere: "", evaluation: "examen", data: null, initial: {} };

	$(`<style>
		.sg { max-width: 1200px; margin: 0 auto; padding: 4px 0 40px; font-size: 14px; }
		.sg-aide { color: var(--text-muted); margin-bottom: 12px; }
		.sg-classe { border: 1px solid var(--border-color); border-radius: 10px; margin-bottom: 16px; background: var(--card-bg); overflow: hidden; }
		.sg-tete { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; padding: 10px 14px;
			background: var(--subtle-fg); border-bottom: 1px solid var(--border-color); }
		.sg-tete .titre { font-weight: 600; }
		.sg-tete .meta { color: var(--text-muted); font-size: 12px; }
		.sg table { width: 100%; margin: 0; }
		.sg th, .sg td { padding: 6px 10px; border-bottom: 1px solid var(--border-color); }
		.sg input.sg-note { width: 90px; text-align: right; }
		.sg input.sg-note.modifiee { border-color: var(--orange-500, #f08000); }
		.sg input.sg-note.invalide { border-color: var(--red-500, #e03636); }
		.sg-msg { padding: 8px 14px; font-size: 13px; }
		.sg-barre { position: sticky; bottom: 0; background: var(--bg-color); padding: 10px 0; display: flex; gap: 10px;
			justify-content: flex-end; border-top: 1px solid var(--border-color); }
	</style>`).appendTo(page.main);
	const $racine = $('<div class="sg"></div>').appendTo(page.main);

	if (annee) page.set_indicator(__("Année {0}", [annee]), "gray");
	const f_semestre = page.add_field({ fieldtype: "Select", fieldname: "semestre", label: __("Semestre"),
		options: ["", "Semestre 1", "Semestre 2"], change() { etat.semestre = this.get_value(); charger_matieres(); } });
	const f_matiere = page.add_field({ fieldtype: "Select", fieldname: "matiere", label: __("Matière"), options: [""],
		change() { etat.matiere = this.get_value(); charger(); } });
	page.add_field({ fieldtype: "Select", fieldname: "evaluation", label: __("Évaluation"), default: "examen",
		options: [{ value: "cc", label: __("Contrôle continu") }, { value: "examen", label: __("Examen") },
				  { value: "rattrapage", label: __("Rattrapage") }],
		change() { etat.evaluation = this.get_value(); charger(); } });

	function charger_matieres() {
		frappe.call(API + "matieres", { academic_year: annee, semestre: etat.semestre || null }).then((r) => {
			const liste = r.message || [];
			f_matiere.df.options = [{ value: "", label: "" }].concat(liste.map((m) => ({
				value: m.teaching_unit, label: `${m.code} — ${m.intitule} (${m.classes.length} ${__("classes")})` })));
			f_matiere.refresh();
			if (!liste.some((m) => m.teaching_unit === etat.matiere)) { etat.matiere = ""; f_matiere.set_input(""); }
			if (!etat.matiere) {
				$racine.html(`<p class="sg-aide">${liste.length
					? __("Choisissez une matière enseignée à plusieurs classes (tronc commun ou matières liées).")
					: __("Aucune de vos matières n'est enseignée à plusieurs classes pour cette année.")}</p>`);
			}
		});
	}

	// Colonnes de saisie : celles de l'écran de saisie (formule de la matière de chaque classe : CC1, CC2…,
	// CCTP / EXAM, EXAMTP…).
	function colonnes(bloc) {
		return (bloc.colonnes || []).map((c) => [c.field, c.label]);
	}

	function valeur_initiale(bloc, ligne, champ) {
		if (champ === "rattrapage") return (bloc.rattrapage || {})[ligne.student];
		return (ligne.valeurs || {})[champ];
	}

	// Note valide : vide, nombre entre 0 et 20, ou ABS (absent, compte 0).
	function invalide(v) {
		if (v === "" || /^abs(ent)?$/i.test(v)) return false;
		const n = Number(v);
		return isNaN(n) || n < 0 || n > 20;
	}

	// Ligne figée : non concerné par le rattrapage, note validée, ou note issue des copies anonymes.
	function figee(ligne, champ) {
		const rt = ligne.rattrapage || {};
		if (etat.evaluation === "rattrapage") {
			if (rt.eligible === false) return __("Non concerné par le rattrapage");
			if (rt.verrouillee || rt.leve) return __("Note validée ou issue des copies : demande de correction");
			return "";
		}
		if (ligne.verrouillee || (champ === "examen" && ligne.examen_leve)) return __("Note validée ou issue des copies : demande de correction");
		return "";
	}

	function resultat(ligne) {
		const rt = ligne.rattrapage || {};
		if (etat.evaluation === "rattrapage") return rt.complete ? esc(rt.note_finale) : "";
		if (ligne.complete) return esc(ligne.note_finale);
		return (ligne.manquantes || []).length && Object.keys(ligne.valeurs || {}).length ? esc(__("En attente")) : "";
	}

	function charger() {
		if (!etat.matiere) return;
		frappe.call({ method: API + "charger", args: { teaching_unit: etat.matiere, evaluation: etat.evaluation }, freeze: true })
			.then((r) => { etat.data = r.message || {}; afficher(); });
	}

	function afficher() {
		const anonyme = etat.evaluation === "examen";
		etat.initial = {};
		const blocs = (etat.data.blocs || []).map((b, i) => {
			const cols = colonnes(b);
			const modifiable = b.modifiable && b.ouverte && !b.erreur;
			const entete = `<div class="sg-tete"><div><div class="titre">${esc(b.filiere_label)} — ${esc(b.niveau)}</div>
				<div class="meta">${esc(b.code)} — ${esc(b.intitule)} · ${(b.lignes || []).length} ${__("étudiant(s)")}</div></div>
				<div class="meta">${esc(b.message || "")}</div></div>`;
			if (b.erreur) return `<div class="sg-classe">${entete}<div class="sg-msg text-danger">${esc(b.erreur)}</div></div>`;
			const lignes = (b.lignes || []).map((l) => `<tr>
				${anonyme ? `<td><b>${esc(l.code_anonyme || "—")}</b></td>` : `<td>${esc(l.matricule)}</td><td>${esc(l.nom)} ${esc(l.prenom)}</td>`}
				${cols.map(([champ]) => {
					const v = valeur_initiale(b, l, champ);
					etat.initial[`${i}|${l.student}|${champ}`] = v == null ? "" : String(v);
					const motif = figee(l, champ);
					return `<td><input class="form-control input-sm sg-note" data-bloc="${i}" data-student="${esc(l.student)}"
						data-champ="${esc(champ)}" value="${v == null ? "" : esc(v)}" ${modifiable && !motif ? "" : "disabled"}
						${motif ? `title="${esc(motif)}"` : ""}></td>`;
				}).join("")}
				<td class="text-muted">${resultat(l)}</td></tr>`).join("");
			const avert = !b.modifiable ? `<div class="sg-msg text-muted">${__("Consultation seule : seul l'enseignant chargé de cette matière saisit ses notes.")}</div>`
				: !b.ouverte ? `<div class="sg-msg text-warning">${__("Saisie fermée pour cette classe.")}</div>` : "";
			return `<div class="sg-classe">${entete}${avert}<table><thead><tr>
				${anonyme ? `<th>${__("Code d'anonymat")}</th>` : `<th>${__("Matricule")}</th><th>${__("Étudiant")}</th>`}
				${cols.map(([, libelle]) => `<th>${libelle} /20</th>`).join("")}<th>${__("Note finale")}</th></tr></thead>
				<tbody>${lignes || `<tr><td colspan="6" class="text-muted">${__("Aucun étudiant")}</td></tr>`}</tbody></table></div>`;
		}).join("");
		$racine.html(`<p class="sg-aide">${__("Chaque note est enregistrée dans la matière de la classe de l'étudiant : crédits, résultats, délibérations et PV restent propres à chaque classe.")}</p>
			${blocs}<div class="sg-barre"><span class="sg-compte text-muted"></span>
			<button class="btn btn-primary btn-sm sg-enregistrer">${__("Enregistrer")}</button></div>`);
		$racine.find(".sg-note").on("input", function () {
			const cle = `${$(this).data("bloc")}|${$(this).data("student")}|${$(this).data("champ")}`;
			const v = String(this.value).trim().replace(",", ".");
			$(this).toggleClass("invalide", invalide(v));
			$(this).toggleClass("modifiee", v !== (etat.initial[cle] || ""));
			compter();
		}).on("keydown", function (e) {
			if (e.key !== "Enter") return;
			e.preventDefault();
			const champs = $racine.find(".sg-note:not([disabled])");
			champs.eq(champs.index(this) + 1).focus().select();
		});
		$racine.find(".sg-enregistrer").on("click", enregistrer);
		compter();
	}

	function compter() {
		const n = $racine.find(".sg-note.modifiee").length;
		$racine.find(".sg-compte").text(n ? __("{0} note(s) modifiée(s)", [n]) : "");
	}

	// Lignes à envoyer par classe, au format de la saisie classique.
	function collecter() {
		const parBloc = {};
		let invalides = 0;
		$racine.find(".sg-note.modifiee").each(function () {
			if ($(this).hasClass("invalide")) { invalides++; return; }
			const i = $(this).data("bloc"), s = $(this).data("student"), champ = $(this).data("champ");
			const v = String(this.value).trim().replace(",", ".");
			const n = v === "" ? null : /^abs(ent)?$/i.test(v) ? "ABS" : Number(v);
			const b = etat.data.blocs[i];
			parBloc[i] = parBloc[i] || { teaching_unit: b.teaching_unit, filiere: b.filiere, niveau: b.niveau, rows: {} };
			const row = parBloc[i].rows[s] = parBloc[i].rows[s] || { student: s };
			const ligne = (b.lignes || []).find((l) => l.student === s) || {};
			if (champ === "rattrapage") {
				row.note_examen_rattrapage = n;
				row.code_anonyme = ligne.code_anonyme_rattrapage || "";
			} else {
				row.valeurs = row.valeurs || {};
				row.valeurs[champ] = n;
				if (etat.evaluation === "examen") row.code_anonyme = ligne.code_anonyme || "";
			}
		});
		return { invalides, blocs: Object.values(parBloc).map((b) => ({ ...b, rows: Object.values(b.rows) })) };
	}

	function enregistrer() {
		const { invalides, blocs } = collecter();
		if (invalides) { frappe.msgprint(__("{0} note(s) invalide(s) : une note est comprise entre 0 et 20, ou ABS pour un absent.", [invalides])); return; }
		if (!blocs.length) { frappe.show_alert({ message: __("Aucune note modifiée."), indicator: "blue" }); return; }
		frappe.call({ method: API + "enregistrer", freeze: true, freeze_message: __("Enregistrement des notes…"),
					  args: { teaching_unit: etat.matiere, evaluation: etat.evaluation, blocs } }).then((r) => {
			const bilan = (r.message || {}).bilan || [];
			const erreurs = bilan.filter((b) => b.erreur);
			frappe.msgprint({
				title: __("Saisie groupée"), indicator: erreurs.length ? "orange" : "green",
				message: bilan.map((b) => b.erreur
					? `<div class="text-danger">✗ <b>${esc(b.classe)}</b> : ${esc(b.erreur)}</div>`
					: `<div>✓ <b>${esc(b.classe)}</b> : ${b.enregistrees} ${__("note(s) enregistrée(s)")}</div>`).join(""),
			});
			charger();
		});
	}

	charger_matieres();
};
