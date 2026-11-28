// Stages de la classe (responsable des stages ; planning si le réglage le permet).
// Pour l'année de la session et une classe : période de stage, entreprise de chaque étudiant,
// convention en vigueur, demandes de fiches ; génération en masse des fiches (mise en stage,
// notation) à imprimer et signer, puis « fiches prêtes » : les demandeurs sont prévenus.
// Données : udshed.api.stages.
frappe.pages["stages-de-la-classe"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Stages de la classe"), single_column: true });
	const API = "udshed.api.stages.";
	const annee = (window.Udshed && Udshed.Session && Udshed.Session.annee()) || frappe.defaults.get_user_default("academic_year");
	if (annee) page.set_indicator(__("Année {0}", [annee]), "gray");
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
	const date = (v) => (v ? frappe.datetime.str_to_user(v) : "");
	const FICHES = ["Fiche de mise en stage", "Fiche de notation de stage"];
	let classe = null;
	let donnees = null;

	$(`<style>
		.stc { max-width: 1280px; margin: 0 auto; padding: 4px 0 40px; font-size: 14px; }
		.stc-periode { padding: 10px 14px; border-radius: 8px; border: 1px solid #fcd34d; border-left: 5px solid #b45309;
			background: #fffbeb; color: #78350f; margin-bottom: 14px; }
		.stc-periode.absente { border-color: var(--border-color); border-left-color: var(--gray-400); background: var(--subtle-fg); color: var(--text-muted); }
		.stc-actions { display: flex; gap: 8px; flex-wrap: wrap; margin: 10px 0 14px; align-items: center; }
		.stc table { width: 100%; border-collapse: collapse; background: var(--card-bg); border: 1px solid var(--border-color); }
		.stc th { text-align: left; font-weight: 600; color: var(--text-muted); font-size: 12.5px; padding: 8px 10px; background: var(--subtle-fg); }
		.stc td { padding: 8px 10px; border-top: 1px solid var(--border-color); vertical-align: top; }
		.stc .vide { padding: 22px; text-align: center; color: var(--text-muted); border: 1px dashed var(--border-color); border-radius: 10px; }
		.stc .pill { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 12px; background: var(--subtle-fg); margin: 1px 2px 1px 0; }
		.stc .pill.ok { background: var(--green-50, #eef6f0); color: var(--green-700, #2f6b46); }
		.stc .pill.att { background: var(--orange-50, #fff4e5); color: var(--orange-700, #b54708); }
		.stc .pill.ko { background: var(--red-50, #fef3f2); color: var(--red-700, #b42318); }
	</style>`).appendTo(page.main);
	const $racine = $(`<div class="stc"></div>`).appendTo(page.main);

	const champ_classe = page.add_field({
		fieldtype: "Select", fieldname: "classe", label: __("Classe"), options: [],
		change: () => {
			const v = champ_classe.get_value();
			classe = (champ_classe.__classes || []).find((c) => `${c.filiere}::${c.niveau}` === v) || null;
			charger();
		},
	});
	page.add_inner_button(__("Entreprises"), () => frappe.set_route("List", "Entreprise Partenaire"));
	page.add_inner_button(__("Conventions de stage"), () => frappe.set_route("List", "Convention Stage"));
	page.add_inner_button(__("Périodes de stage"), () => frappe.set_route("List", "Periode Stage", { academic_year: annee }));

	frappe.xcall(API + "classes").then((liste) => {
		champ_classe.__classes = liste || [];
		champ_classe.df.options = (liste || []).map((c) => ({ value: `${c.filiere}::${c.niveau}`, label: `${c.filiere_libelle} — ${c.niveau_libelle}` }));
		champ_classe.refresh();
		if (!liste || !liste.length) {
			$racine.html(`<div class="vide">${__("Aucune classe ne vous est confiée. L'administrateur vous désigne responsable des stages dans la fiche filière (tableau des niveaux).")}</div>`);
			return;
		}
		champ_classe.set_value(`${liste[0].filiere}::${liste[0].niveau}`);
	});

	function selection() {
		return $racine.find("input.stc-choix:checked").map(function () { return $(this).val(); }).get();
	}

	function charger() {
		if (!classe || !annee) return;
		$racine.html(`<div class="text-muted">${__("Chargement…")}</div>`);
		frappe.xcall(API + "tableau", { academic_year: annee, filiere: classe.filiere, niveau: classe.niveau }).then((d) => {
			donnees = d;
			rendre();
		});
	}

	function etat_demande(dem) {
		if (!dem) return "";
		const cls = { "Demandé": "att", "Prêt à retirer": "ok", "Retiré": "ok", "Disponible": "ok", "Refusé": "ko" }[dem.statut] || "";
		return `<span class="pill ${cls}">${esc(__(dem.statut))}${dem.par_etudiant && dem.statut === "Demandé" ? " · " + __("demande de l'étudiant") : ""}</span>`;
	}

	function rendre() {
		const d = donnees;
		const p = d.periode;
		const periode = p
			? `<div class="stc-periode"><b>${esc(p.libelle || __("Période de stage"))}</b> : ${__("du {0} au {1}", [date(p.date_debut), date(p.date_fin)])}</div>`
			: `<div class="stc-periode absente">${__("Aucune période de stage n'est fixée pour cette classe en {0}.", [esc(annee)])}
				<a href="#" class="stc-nouvelle-periode">${__("Fixer la période")}</a></div>`;
		const lignes = d.etudiants.map((e) => {
			const st = e.stage || {};
			const ent = st.entreprise_partenaire || st.entreprise || "";
			return `<tr>
				<td><input type="checkbox" class="stc-choix" value="${esc(e.name)}"></td>
				<td><b>${esc(e.nom)} ${esc(e.prenom)}</b><div class="text-muted small">${esc(e.matricule || e.name)}</div></td>
				<td>${ent ? esc(ent) : `<span class="pill ko">${__("Sans entreprise")}</span>`}
					${st.sujet ? `<div class="text-muted small">${esc(st.sujet)}</div>` : ""}</td>
				<td>${ent ? (e.convention_ok ? `<span class="pill ok">${esc(st.convention_stage)}</span>` : `<span class="pill ko">${__("Aucune convention en vigueur")}</span>`) : ""}</td>
				<td>${st.date_debut ? __("du {0} au {1}", [date(st.date_debut), date(st.date_fin)]) : ""}</td>
				<td>${FICHES.map((t) => e.demandes[t] ? `<div class="small">${esc(__(t))} : ${etat_demande(e.demandes[t])}</div>` : "").join("")}</td>
				<td><button class="btn btn-xs btn-default stc-affecter" data-student="${esc(e.name)}">${ent ? __("Modifier") : __("Affecter")}</button>
					${st.name ? `<a class="btn btn-xs btn-link" href="/desk/stage-etudiant/${encodeURIComponent(st.name)}">${__("Fiche")}</a>` : ""}</td>
			</tr>`;
		}).join("");
		$racine.html(`${periode}
			<div class="stc-actions">
				<label style="margin:0"><input type="checkbox" class="stc-tous"> ${__("Tout sélectionner")}</label>
				<button class="btn btn-sm btn-default stc-demandeurs">${__("Sélectionner les demandeurs")}</button>
				<select class="form-control input-sm stc-type" style="width:auto">${FICHES.map((t) => `<option value="${esc(t)}">${esc(__(t))}</option>`).join("")}</select>
				<button class="btn btn-sm btn-primary stc-generer">${__("Générer les fiches (PDF)")}</button>
				<button class="btn btn-sm btn-default stc-pretes">${__("Déclarer les fiches prêtes")}</button>
			</div>
			${lignes ? `<table><thead><tr><th></th><th>${__("Étudiant")}</th><th>${__("Entreprise")}</th><th>${__("Convention")}</th>
				<th>${__("Dates")}</th><th>${__("Fiches")}</th><th></th></tr></thead><tbody>${lignes}</tbody></table>`
				: `<div class="vide">${__("Aucun étudiant inscrit dans cette classe pour {0}.", [esc(annee)])}</div>`}`);
	}

	$racine.on("click", ".stc-nouvelle-periode", (e) => {
		e.preventDefault();
		frappe.new_doc("Periode Stage", { academic_year: annee, filiere: classe.filiere, niveau: classe.niveau });
	});
	$racine.on("change", ".stc-tous", function () { $racine.find(".stc-choix").prop("checked", $(this).is(":checked")); });
	$racine.on("click", ".stc-demandeurs", () => {
		const type = $racine.find(".stc-type").val();
		const demandeurs = new Set(donnees.etudiants.filter((e) => e.demandes[type] && e.demandes[type].statut === "Demandé" && e.demandes[type].par_etudiant).map((e) => e.name));
		$racine.find(".stc-choix").each(function () { $(this).prop("checked", demandeurs.has($(this).val())); });
		if (!demandeurs.size) frappe.show_alert({ message: __("Aucune demande en attente pour ce type de fiche."), indicator: "orange" });
	});
	$racine.on("click", ".stc-generer", () => {
		const type = $racine.find(".stc-type").val();
		const choix = selection();
		const lancer = () => {
			const params = new URLSearchParams({ academic_year: annee, filiere: classe.filiere, niveau: classe.niveau,
				type_acte: type, students: JSON.stringify(choix) });
			window.open(`/api/method/udshed.api.stages.generer_fiches?${params.toString()}`, "_blank");
			setTimeout(charger, 2500);
		};
		if (!choix.length) frappe.confirm(__("Aucun étudiant sélectionné : générer les fiches de toute la classe ?"), lancer);
		else lancer();
	});
	$racine.on("click", ".stc-pretes", () => {
		const type = $racine.find(".stc-type").val();
		const choix = selection();
		frappe.confirm(__("Les fiches imprimées sont-elles signées ? Elles passeront « Prêt à retirer » et les étudiants qui les ont demandées seront prévenus."), () =>
			frappe.xcall(API + "declarer_pretes", { academic_year: annee, filiere: classe.filiere, niveau: classe.niveau,
				type_acte: type, students: JSON.stringify(choix) }).then((r) => {
				frappe.show_alert({ message: __("{0} fiche(s) prête(s), {1} étudiant(s) prévenu(s).", [r.pretes, r.prevenus]), indicator: "green" });
				charger();
			}));
	});
	$racine.on("click", ".stc-affecter", function () {
		const student = $(this).data("student");
		const e = donnees.etudiants.find((x) => x.name === student) || {};
		const st = e.stage || {};
		const d = new frappe.ui.Dialog({
			title: __("Stage de {0} {1}", [e.nom || "", e.prenom || ""]),
			fields: [
				{ fieldtype: "Link", fieldname: "entreprise", label: __("Entreprise"), options: "Entreprise Partenaire", reqd: 1, default: st.entreprise_partenaire },
				{ fieldtype: "Data", fieldname: "sujet", label: __("Sujet / mission"), default: st.sujet },
				{ fieldtype: "Data", fieldname: "tuteur", label: __("Tuteur en entreprise"), default: st.encadrant_professionnel },
				{ fieldtype: "Data", fieldname: "tuteur_telephone", label: __("Téléphone du tuteur") },
				{ fieldtype: "Section Break", label: __("Dates (par défaut : période de la classe)") },
				{ fieldtype: "Date", fieldname: "date_debut", label: __("Début"), default: st.date_debut },
				{ fieldtype: "Column Break" },
				{ fieldtype: "Date", fieldname: "date_fin", label: __("Fin"), default: st.date_fin },
			],
			primary_action_label: __("Enregistrer"),
			primary_action: (v) => frappe.xcall(API + "affecter", { academic_year: annee, student, ...v }).then((r) => {
				d.hide();
				if (r.alerte) frappe.msgprint({ title: __("Convention manquante"), message: esc(r.alerte), indicator: "orange" });
				else frappe.show_alert({ message: __("Stage enregistré."), indicator: "green" });
				charger();
			}),
		});
		d.show();
	});
};
