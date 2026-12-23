// Mon espace étudiant : lecture seule (profil, grille, planning, résultats).
// Toutes les données viennent de udshed.api.etudiant, limité au compte connecté.
frappe.pages["mon-espace-etudiant"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Mon espace étudiant"), single_column: true });
	const API = "udshed.api.etudiant.";
	// Babillard public des résultats : lien de page (un lien URL dans la barre latérale
	// serait montré à tous les rôles, Frappe ne filtrant pas les URL).
	page.set_secondary_action(__("Babillard des résultats"), () => window.open("/babillard", "_blank"), "external-link");
	const $racine = $(`
		<div class="mee">
			<div class="mee-profil"></div>
			<div class="mee-onglets" role="tablist">
				<button class="mee-onglet actif" data-onglet="grille" role="tab">${__("Ma grille d'enseignement")}</button>
				<button class="mee-onglet" data-onglet="planning" role="tab">${__("Mon planning")}</button>
				<button class="mee-onglet" data-onglet="resultats" role="tab">${__("Mes résultats")}</button>
				<button class="mee-onglet" data-onglet="evenements" role="tab">${__("Événements")}</button>
				<button class="mee-onglet" data-onglet="documents" role="tab">${__("Mes documents")}</button>
				<button class="mee-onglet" data-onglet="requetes" role="tab">${__("Mes requêtes")}</button>
				<button class="mee-onglet" data-onglet="frais" role="tab">${__("Mes frais")}</button>
				<button class="mee-onglet" data-onglet="discipline" role="tab">${__("Mon dossier disciplinaire")}</button>
				<button class="mee-onglet" data-onglet="reinscription" role="tab">${__("Ma réinscription")}</button>
			</div>
			<div class="mee-zone"></div>
		</div>`).appendTo(page.main);

	$(`<style>
		.mee { max-width: 1100px; margin: 0 auto; padding: 8px 0 32px; }
		.mee-profil { display: flex; gap: 16px; align-items: center; padding: 16px 18px; border: 1px solid var(--border-color);
			border-radius: 12px; background: var(--card-bg); margin-bottom: 16px; flex-wrap: wrap; }
		.mee-photo { width: 64px; height: 64px; border-radius: 50%; object-fit: cover; background: var(--control-bg); }
		.mee-nom { font-size: 18px; font-weight: 700; }
		.mee-meta { color: var(--text-muted); font-size: 13px; }
		.mee-onglets { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 14px; }
		.mee-onglet { border: 1px solid var(--border-color); background: var(--card-bg); border-radius: 999px; padding: 6px 14px; font-size: 13px; }
		.mee-onglet.actif { background: var(--primary); color: #fff; border-color: var(--primary); }
		.mee-zone table { width: 100%; }
		.mee-vide { padding: 28px; text-align: center; color: var(--text-muted); border: 1px dashed var(--border-color); border-radius: 12px; }
		.mee-semaine { display: flex; gap: 8px; align-items: center; margin-bottom: 10px; flex-wrap: wrap; }
		.mee-jour { margin: 14px 0 6px; font-weight: 700; color: var(--primary); }
		.mee-seance { display: flex; gap: 14px; padding: 8px 12px; border: 1px solid var(--border-color); border-radius: 8px; margin-bottom: 6px; background: var(--card-bg); }
		.mee-heure { font-weight: 600; min-width: 110px; font-variant-numeric: tabular-nums; }
	</style>`).appendTo(page.main);

	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
	const $zone = $racine.find(".mee-zone");
	let profil = {};
	let lundi = moment().startOf("isoWeek").format("YYYY-MM-DD");

	frappe.call({ method: API + "profil" }).then((r) => {
		profil = r.message || {};
		$racine.find(".mee-profil").html(`
			${profil.photo ? `<img class="mee-photo" src="${esc(profil.photo)}" alt="">` : `<div class="mee-photo"></div>`}
			<div>
				<div class="mee-nom">${esc(profil.nom_complet)}</div>
				<div class="mee-meta">${__("Matricule")} <b>${esc(profil.matricule)}</b> · ${esc(profil.filiere)} ${esc(profil.niveau)}
					${profil.annee ? " · " + esc(profil.annee) : ""}</div>
				<div class="mee-meta">${esc(profil.email)}</div>
			</div>`);
		afficher("grille");
	});

	// Onglets des modules non inclus dans la licence.
	const actif = (code) => !window.Udshed || !Udshed.module_actif || Udshed.module_actif(code);
	Object.entries({ planning: "planning", evenements: "planning", frais: "finances" }).forEach(([onglet, module]) => {
		if (!actif(module)) $racine.find(`.mee-onglet[data-onglet="${onglet}"]`).remove();
	});

	$racine.on("click", ".mee-onglet", function () {
		$racine.find(".mee-onglet").removeClass("actif");
		$(this).addClass("actif");
		afficher($(this).data("onglet"));
	});

	function afficher(onglet) {
		if (onglet === "grille") return grille();
		if (onglet === "planning") return planning();
		if (onglet === "resultats") return resultats();
		if (onglet === "evenements") return evenements();
		if (onglet === "documents") return documents();
		if (onglet === "requetes") return requetes();
		if (onglet === "frais") return frais();
		if (onglet === "discipline") return discipline();
		$zone.html(`<div class="mee-vide">${__("La réinscription se fait chaque année pendant la session ouverte.")}<br><br>
			<a class="btn btn-primary btn-sm" href="/app/reinscription_etudiant">${__("Ouvrir ma réinscription")}</a></div>`);
	}

	// ---- Grille d'enseignement : même composant et même design que la page d'édition, en lecture seule.
	// Semestre 1 puis semestre 2, téléchargeables ensemble en Excel (udshed/api/consultation.py).
	const C = "udshed.api.consultation.";
	let annee_grille = null;
	function grille() {
		$zone.html(`<div class="text-muted">${__("Chargement...")}</div>`);
		Promise.all([
			frappe.require("/assets/udshed/js/teaching_grid/teaching_grid.js"),
			frappe.xcall(C + "ma_grille", annee_grille ? { academic_year: annee_grille } : {}),
		]).then(([, g]) => {
			const classe = g.classe || {};
			annee_grille = classe.annee;
			const annees = (g.annees || []).length ? g.annees : [classe.annee].filter(Boolean);
			$zone.html(`<div class="mee-barre-grille" style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:6px">
					<div class="mee-meta">${esc(classe.filiere_label || "")} — ${esc(classe.niveau_label || "")} · ${__("Année académique")}
						${annees.length > 1 ? `<select class="form-control input-sm mee-annee-grille" style="display:inline-block;width:auto;margin-left:6px">
							${annees.map((a) => `<option value="${esc(a)}" ${a === classe.annee ? "selected" : ""}>${esc(a)}</option>`).join("")}</select>`
							: `<b>${esc(classe.annee || "")}</b>`}</div>
					${(g.semestres || []).length ? `<button class="btn btn-default btn-sm mee-excel-grille">${frappe.utils.icon("download", "sm")} ${__("Télécharger la grille (Excel)")}</button>` : ""}
				</div><div class="mee-grilles"></div>`);
			$zone.find(".mee-annee-grille").on("change", function () { annee_grille = $(this).val(); grille(); });
			$zone.find(".mee-excel-grille").on("click", () => window.open(`/api/method/${C}exporter_ma_grille?academic_year=${encodeURIComponent(annee_grille || "")}`));
			if (!(g.semestres || []).length) {
				$zone.find(".mee-grilles").html(`<div class="mee-vide">${__("Aucune classe n'est encore enregistrée pour vous cette année.")}</div>`);
				return;
			}
			g.semestres.forEach((s) => {
				const $cont = $(`<div class="mee-grille-semestre"></div>`).appendTo($zone.find(".mee-grilles"));
				const grille_semestre = new Udshed.TeachingGrid.DataGrid({}, false, {
					container: $cont, titre: __("Grille d'enseignement - {0}", [s.semestre]),
				});
				grille_semestre.show_data(s);
			});
		}).catch(() => $zone.html(`<div class="mee-vide">${__("La grille n'a pas pu être chargée.")}</div>`));
	}

	// ---- Planning : même calendrier et même design que la page Planning, en lecture seule.
	// Navigation par semaine / mois ; téléchargement du planning de SA classe uniquement.
	const ASSETS_PLANNING = ["/assets/udshed/css/planning_academique.css", "/assets/udshed/js/utils/utils.js",
		"/assets/udshed/js/planning_calendar/date_utils.js", "/assets/udshed/js/planning_calendar/ui.js"];
	let semaine = null, mois_annee = [];
	function planning() {
		$zone.html(`<div class="text-muted">${__("Chargement...")}</div>`);
		frappe.require(ASSETS_PLANNING, () => {
			const DU = Udshed.DateUtils;
			semaine = semaine || DU.getMonday(new Date());
			$zone.html(`<div class="mee-barre-planning" style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:8px">
					<div class="mee-meta mee-classe-planning"></div>
					<button class="btn btn-default btn-sm mee-pdf-planning">${frappe.utils.icon("download", "sm")} ${__("Télécharger mon planning (PDF)")}</button>
				</div>
				<div id="planning-grid-wrapper" class="mee-planning">${Udshed.UI.show_calendar_hearder()}</div>`);
			const $cal = $zone.find(".mee-planning");
			const monthPicker = $cal.find("#month-picker")[0];
			const weekSelect = $cal.find("#week-select")[0];
			const charger = () => {
				const ws = frappe.datetime.obj_to_str(semaine);
				frappe.xcall(C + "mon_planning", { week_start: ws }).then((p) => {
					const classe = p.classe || {};
					if (!mois_annee.length && (p.mois || []).length) {
						mois_annee = p.mois;
						DU.initMonthPicker(monthPicker, mois_annee);
					}
					if (mois_annee.length) semaine = DU.syncSelectors(weekSelect, monthPicker, semaine, mois_annee);
					DU.updateWeekLabel(semaine);
					$zone.find(".mee-classe-planning").html(`${esc(classe.filiere_label || "")} — ${esc(classe.niveau_label || "")} · ${esc(classe.annee || "")}
						${p.type === "Examen" ? ` <span class="indicator-pill orange">${__("Session d'examen")}</span>` : ""}`);
					const zone = $cal.find(".planning-grid");
					// Créneaux complétés comme dans la page Planning : aucune séance n'est invisible.
					const creneaux = Udshed.UI.creneaux_affiches(p.items || [], p.periodes || [], false);
					Udshed.UI.show_calendar(zone, Udshed.UI.get_grid_calendar_item(p.items || [], { niveau: classe.niveau }, creneaux),
						creneaux, false, null, null, p.evenements || []);
				});
			};
			const aller = (date) => { semaine = mois_annee.length ? DU.clampWeekStart(date, mois_annee) : date; charger(); };
			$cal.on("click", "#prev-week", () => aller(DU.addDays(semaine, -7)));
			$cal.on("click", "#next-week", () => aller(DU.addDays(semaine, 7)));
			$cal.on("click", "#today-week", () => aller(DU.getMonday(new Date())));
			$cal.on("change", "#month-picker", function () {
				const m = DU.parseMonthValue(this.value);
				if (m) aller(DU.getFirstWeekInsideMonth(m.year, m.month));
			});
			$cal.on("change", "#week-select", function () {
				const v = Number(this.value);
				if (Number.isFinite(v)) aller(new Date(v));
			});
			$zone.find(".mee-pdf-planning").on("click", () =>
				window.open(`/api/method/${C}telecharger_mon_planning?week_start=${encodeURIComponent(frappe.datetime.obj_to_str(semaine))}`));
			charger();
		});
	}

	// ---- Documents : libre-service (certificat, carte, relevé) ou demande de signature ----
	function documents() {
		const A = "udshed.api.actes.";
		$zone.html(`<div class="text-muted">${__("Chargement...")}</div>`);
		frappe.call({ method: A + "mes_documents" }).then((r) => {
			const docs = r.message || [];
			if (!docs.length) {
				$zone.html(`<div class="mee-vide">${__("Aucun document n'est proposé pour le moment.")}</div>`);
				return;
			}
			const pastille = { "Disponible": "green", "Demandé": "orange", "Prêt à retirer": "blue", "Retiré": "gray", "Refusé": "red" };
			const lignes = docs.map((d) => {
				const derniers = (d.actes || []).map((a) =>
					`<div class="small"><span class="indicator-pill ${pastille[a.statut] || "gray"}">${esc(__(a.statut))}</span>
					 ${esc(a.name)} ${a.statut === "Disponible" ? `<a href="#" data-telecharger="${esc(a.name)}">${__("Télécharger")}</a>` : ""}
					 ${a.statut === "Prêt à retirer" ? (["Fiche de mise en stage", "Fiche de notation de stage"].includes(d.type_acte) ? __("— à retirer auprès du responsable des stages") : __("— à retirer à la scolarité")) : ""}
					 ${a.statut === "Refusé" && a.motif_refus ? "— " + esc(a.motif_refus) : ""}</div>`).join("");
				// Fiches de stage : télécharger soi-même (puis la faire signer au service) OU la demander
				// au responsable des stages, qui l'imprime et la signe ; l'étudiant est prévenu quand elle est prête.
				const stage = ["Fiche de mise en stage", "Fiche de notation de stage"].includes(d.type_acte);
				const action = !d.possible
					? `<div class="small text-muted">${esc(d.message)}</div>`
					: d.libre_service
						? `<button class="btn btn-primary btn-sm" data-obtenir="${esc(d.name)}">${stage ? __("Télécharger ma fiche") : __("Obtenir maintenant")}</button>`
							+ (stage ? ` <button class="btn btn-default btn-sm" data-demander="${esc(d.name)}" data-par-demande="1">${__("Demander au service")}</button>
								<div class="small text-muted" style="margin-top:4px">${__("Téléchargée : faites-la signer au service. Demandée : le responsable l'imprime et la signe, vous êtes prévenu(e).")}</div>` : "")
						: `<button class="btn btn-default btn-sm" data-demander="${esc(d.name)}">${__("Demander")}</button>`;
				return `<tr><td><b>${esc(d.titre)}</b><div class="small text-muted">${d.libre_service ? __("Immédiat")
					: (d.mode_signature === "Manuscrite" ? __("Sur demande — original signé à retirer") : __("Sur demande — signé électroniquement"))}</div></td>
					<td>${action}</td><td>${derniers}</td></tr>`;
			}).join("");
			$zone.html(`<div class="table-responsive"><table class="table table-bordered table-sm"><thead><tr>
				<th>${__("Document")}</th><th>${__("Action")}</th><th>${__("Mes demandes / documents")}</th></tr></thead>
				<tbody>${lignes}</tbody></table></div>`);
			const telecharger = (nom) => open_url_post("/api/method/" + A + "telecharger", { acte: nom }, true);
			$zone.find("[data-telecharger]").on("click", function (e) { e.preventDefault(); telecharger($(this).data("telecharger")); });
			$zone.find("[data-obtenir]").on("click", function () {
				frappe.call({ method: A + "obtenir", args: { modele: $(this).data("obtenir") }, freeze: true })
					.then((res) => { telecharger(res.message.name); documents(); });
			});
			$zone.find("[data-demander]").on("click", function () {
				const modele = $(this).data("demander");
				const par_demande = $(this).data("par-demande") ? 1 : 0;
				frappe.prompt({ fieldname: "motif", fieldtype: "Small Text", label: __("Motif de la demande (facultatif)") },
					(v) => frappe.call({ method: A + "obtenir", args: { modele, motif: v.motif, par_demande } }).then(() => {
						frappe.show_alert({ message: __("Demande envoyée : vous serez notifié(e)."), indicator: "green" });
						documents();
					}), __("Demander le document"));
			});
		});
	}

	// ---- Requêtes et réclamations ----
	function requetes() {
		const R = "udshed.api.requetes.";
		$zone.html(`<div class="text-muted">${__("Chargement...")}</div>`);
		frappe.call({ method: R + "mes_requetes" }).then((r) => {
			const data = r.message || {};
			const liste = (data.requetes || []).map((q) => `<tr><td>${esc(q.name)}</td><td>${esc(q.type_requete)}</td>
				<td>${esc(q.destinataire || "")}</td><td>${esc(q.objet)}</td><td>${esc(__(q.statut))}</td><td>${esc(q.reponse || "")}</td></tr>`).join("");
			$zone.html(`<div class="mb-2"><button class="btn btn-primary btn-sm mee-nouvelle">${__("Nouvelle requête")}</button></div>
				${liste ? `<div class="table-responsive"><table class="table table-bordered table-sm"><thead><tr><th>${__("N°")}</th>
				<th>${__("Type")}</th><th>${__("Adressée à")}</th><th>${__("Objet")}</th><th>${__("Statut")}</th><th>${__("Réponse")}</th></tr></thead><tbody>${liste}</tbody></table></div>`
				: `<div class="mee-vide">${__("Aucune requête.")}</div>`}`);
			$zone.find(".mee-nouvelle").on("click", () => {
				const defauts = data.defauts || {};
				const d = new frappe.ui.Dialog({
					title: __("Nouvelle requête"),
					fields: [
						// Le destinataire est prérempli selon le type ; l'étudiant peut en choisir un autre.
						{ fieldtype: "Select", fieldname: "type_requete", label: __("Type"), reqd: 1, options: data.types || [],
						  change() {
							const t = d.get_value("type_requete");
							if (t && defauts[t]) d.set_value("destinataire", defauts[t]);
						  } },
						{ fieldtype: "Select", fieldname: "destinataire", label: __("Adressée à"), reqd: 1,
						  options: data.destinataires || [], description: __("Prérempli selon le type de requête ; vous pouvez choisir un autre destinataire.") },
						{ fieldtype: "Select", fieldname: "matiere", label: __("Matière concernée (réclamation de note)"),
						  options: [""].concat((data.matieres || []).map((m) => ({ value: m.value, label: m.label }))),
						  depends_on: "eval:doc.type_requete=='Réclamation de note'" },
						{ fieldtype: "Data", fieldname: "objet", label: __("Objet"), reqd: 1 },
						{ fieldtype: "Small Text", fieldname: "description", label: __("Description"), reqd: 1 },
						{ fieldtype: "Attach", fieldname: "piece_jointe", label: __("Pièce justificative") },
					],
					primary_action_label: __("Envoyer"),
					primary_action: (v) => frappe.call({ method: R + "soumettre", args: v }).then(() => {
						d.hide();
						frappe.show_alert({ message: __("Requête envoyée."), indicator: "green" });
						requetes();
					}),
				});
				d.show();
			});
		});
	}

	// Dossier disciplinaire : absences par année et par niveau, sanctions et récompenses (udshed/utils/discipline.py).
	function discipline() {
		$zone.html(`<div class="text-muted">${__("Chargement...")}</div>`);
		frappe.call({ method: "udshed.utils.discipline.mon_dossier" }).then((r) => {
			const d = r.message || {};
			const abs = (d.absences || []).map((a) => `<tr><td>${esc(a.academic_year)}</td><td>${esc(a.niveau)}</td>
				<td class="text-right">${esc(a.absents)}</td><td class="text-right">${esc(a.retards)}</td><td class="text-right">${esc(a.excuses)}</td>
				<td>${(a.matieres || []).map((m) => esc(m.matiere) + " (" + esc(m.absents) + ")").join(", ")}</td></tr>`).join("");
			const mes = (d.mesures || []).map((m) => `<tr><td>${esc(frappe.datetime.str_to_user(m.date))}</td>
				<td><span class="indicator-pill ${m.nature === "Sanction" ? "red" : "green"}">${esc(__(m.nature))}</span></td>
				<td>${esc(m.type_mesure)}</td><td>${esc(m.motif || "")}</td>
				<td class="text-right">${m.montant ? esc(format_currency(m.montant)) : ""}</td><td>${esc(__(m.statut))}</td></tr>`).join("");
			$zone.html(`<div class="mb-2"><a class="btn btn-default btn-sm" target="_blank"
					href="/api/method/udshed.utils.discipline.telecharger_dossier?student=${encodeURIComponent(profil.name || "")}">${__("Télécharger mon dossier (PDF)")}</a></div>
				<h6>${__("Absences")}</h6>
				${abs ? `<div class="table-responsive"><table class="table table-bordered table-sm"><thead><tr><th>${__("Année")}</th><th>${__("Niveau")}</th>
				<th class="text-right">${__("Absences")}</th><th class="text-right">${__("Retards")}</th><th class="text-right">${__("Excusées")}</th><th>${__("Matières")}</th></tr></thead>
				<tbody>${abs}</tbody></table></div>` : `<div class="mee-vide">${__("Aucune absence enregistrée.")}</div>`}
				<h6 class="mt-3">${__("Sanctions et récompenses")}</h6>
				${mes ? `<div class="table-responsive"><table class="table table-bordered table-sm"><thead><tr><th>${__("Date")}</th><th>${__("Nature")}</th>
				<th>${__("Mesure")}</th><th>${__("Motif")}</th><th class="text-right">${__("Montant")}</th><th>${__("Statut")}</th></tr></thead>
				<tbody>${mes}</tbody></table></div>` : `<div class="mee-vide">${__("Aucune mesure.")}</div>`}`);
		});
	}

	function resultats() {
		$zone.html(`<div class="text-muted">${__("Chargement...")}</div>`);
		frappe.call({ method: API + "mes_resultats" }).then((r) => {
			const lignes = (r.message || {}).resultats || [];
			if (!lignes.length) {
				$zone.html(`<div class="mee-vide">${__("Aucun résultat publié pour le moment.")}</div>`);
				return;
			}
			const corps = lignes.map((l) => `<tr><td>${esc(l.academic_year)}</td><td>${esc(l.semestre)}</td><td>${esc(l.ue_name || l.teaching_unit)}</td>
				<td class="text-right">${l.note_finale === null || l.note_finale === undefined ? "" : esc(Number(l.note_finale).toFixed(2))}</td>
				<td>${esc(l.grade)}</td><td>${esc(l.statut)}${l.est_rattrapage ? " (" + __("rattrapage") + ")" : ""}</td></tr>`).join("");
			$zone.html(`<div class="table-responsive"><table class="table table-bordered table-sm">
				<thead><tr><th>${__("Année")}</th><th>${__("Semestre")}</th><th>${__("UE")}</th><th class="text-right">${__("Note /20")}</th>
				<th>${__("Grade")}</th><th>${__("Statut")}</th></tr></thead><tbody>${corps}</tbody></table></div>`);
		});
	}

	// ---- Événements : conférences, sorties scolaires, jours fériés — inscription si requise ----
	function evenements() {
		const EV = "udshed.api.evenements.";
		$zone.html(`<div class="text-muted">${__("Chargement...")}</div>`);
		frappe.call({ method: EV + "a_venir" }).then((r) => {
			const liste = r.message || [];
			if (!liste.length) {
				$zone.html(`<div class="mee-vide">${__("Aucun événement à venir.")}</div>`);
				return;
			}
			const pastille = { "Conférence": "blue", "Sortie scolaire": "green", "Jour férié": "gray", "Autre": "orange" };
			const lignes = liste.map((e) => {
				const periode = e.date_fin && e.date_fin !== e.date_debut
					? `${frappe.datetime.str_to_user(e.date_debut)} — ${frappe.datetime.str_to_user(e.date_fin)}`
					: frappe.datetime.str_to_user(e.date_debut);
				let action = "";
				if (e.inscription_requise) {
					if (e.mon_statut === "Inscrit" || e.mon_statut === "Présent") {
						action = `<span class="indicator-pill green">${__("Inscrit(e)")}</span>
							<button class="btn btn-default btn-sm mee-desister" data-ev="${esc(e.name)}">${__("Se désister")}</button>`;
					} else if (e.complet) {
						action = `<span class="indicator-pill red">${__("Complet")}</span>`;
					} else {
						action = `<button class="btn btn-primary btn-sm mee-sinscrire" data-ev="${esc(e.name)}">${__("S'inscrire")}</button>`;
					}
					if (e.places_restantes !== null && e.places_restantes !== undefined) {
						action += `<div class="small text-muted">${__("{0} place(s) restante(s)", [e.places_restantes])}</div>`;
					}
				}
				return `<tr><td><span class="indicator-pill ${pastille[e.type_evenement] || "gray"}">${esc(__(e.type_evenement))}</span></td>
					<td><b>${esc(e.titre)}</b>${(e.intervenants || []).length ? `<div class="small">${esc(__(e.titre_intervenants))} : ${esc(e.intervenants.join(", "))}</div>` : ""}${e.description ? `<div class="small text-muted">${esc(e.description)}</div>` : ""}</td>
					<td>${esc(periode)}<div class="small text-muted">${esc(e.horaire || "")}</div></td><td>${esc(e.lieu || "")}</td><td>${action}</td></tr>`;
			}).join("");
			$zone.html(`<div class="table-responsive"><table class="table table-bordered table-sm"><thead><tr>
				<th>${__("Type")}</th><th>${__("Événement")}</th><th>${__("Date")}</th><th>${__("Lieu")}</th><th></th></tr></thead>
				<tbody>${lignes}</tbody></table></div>`);
			$zone.find(".mee-sinscrire").on("click", function () {
				const ev = $(this).data("ev");
				frappe.call({ method: EV + "s_inscrire", args: { evenement: ev }, freeze: true }).then(() => {
					frappe.show_alert({ message: __("Inscription confirmée."), indicator: "green" });
					evenements();
				});
			});
			$zone.find(".mee-desister").on("click", function () {
				const ev = $(this).data("ev");
				frappe.confirm(__("Annuler votre inscription à cet événement ?"), () =>
					frappe.call({ method: EV + "se_desister", args: { evenement: ev } }).then(() => {
						frappe.show_alert({ message: __("Inscription annulée."), indicator: "orange" });
						evenements();
					}));
			});
		});
	}

	// Situation financière : échéances, paiements et reçus (udshed/utils/frais.py).
	// Frais par année académique : l'année en cours par défaut, les années précédentes au choix.
	function frais(annee) {
		$zone.html(`<div class="text-muted">${__("Chargement...")}</div>`);
		frappe.call({ method: "udshed.utils.frais.mes_frais", args: annee ? { academic_year: annee } : {} }).then((r) => {
			const s = r.message || {};
			const montant = (v) => esc(format_currency(v || 0));
			const annees = (s.annees || []).slice();
			if (s.academic_year && !annees.includes(s.academic_year)) annees.unshift(s.academic_year);
			const choix = annees.length
				? `<div style="margin-bottom:12px"><label class="text-muted small" style="margin-right:8px">${__("Année académique")}</label>
					<select class="form-control input-sm mee-annee-frais" style="display:inline-block;width:auto">
					${annees.map((a) => `<option value="${esc(a)}" ${a === s.academic_year ? "selected" : ""}>${esc(a)}</option>`).join("")}
					<option value="Toutes" ${!s.academic_year ? "selected" : ""}>${__("Toutes les années")}</option></select></div>`
				: "";
			$zone.off("change.frais").on("change.frais", ".mee-annee-frais", function () { frais($(this).val()); });
			if (!(s.echeances || []).length) {
				$zone.html(`${choix}<div class="mee-vide">${__("Aucun frais de scolarité enregistré pour cette année.")}</div>`);
				return;
			}
			const couleur = { "Payée": "green", "En retard": "red", "À payer": "orange", "Exonérée": "blue" };
			const bloque = (s.blocages || []).length
				? `<div class="alert alert-danger">${__("Des frais en retard suspendent vos demandes de documents et votre réinscription. Régularisez auprès du service financier.")}</div>` : "";
			// Ticket de paiement et demande de moratoire sur une échéance non soldée (utils/tickets.py, utils/moratoire.py).
			const actions = (e) => (e.reste > 0 && e.statut !== "Exonérée")
				? `<button class="btn btn-xs btn-default mee-ticket" data-e="${esc(e.name)}" data-reste="${esc(e.reste)}">${__("Ticket de paiement")}</button>
				   <button class="btn btn-xs btn-default mee-moratoire" data-e="${esc(e.name)}" data-reste="${esc(e.reste)}">${__("Moratoire")}</button>` : "";
			const ech = s.echeances.map((e) => `<tr><td>${esc(e.libelle)}<div class="text-muted small">${esc(e.academic_year)}</div></td>
				<td>${esc(frappe.datetime.str_to_user(e.date_echeance))}</td><td class="text-right">${montant(e.montant)}</td>
				<td class="text-right">${montant(e.montant_paye)}</td><td class="text-right">${montant(e.reste)}</td>
				<td><span class="indicator-pill ${couleur[e.statut] || "gray"}">${esc(__(e.statut))}</span></td><td>${actions(e)}</td></tr>`).join("");
			$zone.off("click.frais").on("click.frais", ".mee-ticket", function () {
				const echeance = $(this).data("e"), reste = $(this).data("reste");
				frappe.call({ method: "udshed.utils.tickets.options" }).then((o) => {
					const moyens = ((o.message || {}).moyens || []);
					const d = new frappe.ui.Dialog({
						title: __("Générer un ticket de paiement"),
						fields: [
							{ fieldtype: "Select", fieldname: "moyen", label: __("Moyen de paiement"), reqd: 1, options: moyens.map((m) => m.moyen),
							  change() {
								const m = moyens.find((x) => x.moyen === d.get_value("moyen"));
								d.fields_dict.aide.$wrapper.html(m && m.instructions ? `<p class="text-muted small">${esc(m.instructions)}</p>` : "");
							  } },
							{ fieldtype: "HTML", fieldname: "aide" },
							{ fieldtype: "Data", fieldname: "etablissement_financier", label: __("Banque / microfinance"),
							  depends_on: "eval:['Banque','Microfinance'].includes(doc.moyen)" },
							{ fieldtype: "Currency", fieldname: "montant", label: __("Montant"), default: reste, reqd: 1 },
						],
						primary_action_label: __("Générer"),
						primary_action: (v) => frappe.call({ method: "udshed.utils.tickets.generer_ticket", args: { echeance, ...v } })
							.then((t) => {
								d.hide();
								window.open(`/api/method/udshed.utils.tickets.telecharger?ticket=${encodeURIComponent(t.message.name)}`);
								frais(s.academic_year);
							}),
					});
					d.show();
				});
			}).on("click.frais", ".mee-moratoire", function () {
				const echeance = $(this).data("e"), reste = $(this).data("reste");
				const d = new frappe.ui.Dialog({
					title: __("Demander un moratoire"),
					fields: [
						{ fieldtype: "HTML", options: `<p class="text-muted small">${__("Votre demande est étudiée par le service financier puis décidée par le Rectorat. Accordé, le moratoire suspend le retard et les blocages jusqu'à la nouvelle échéance.")}</p>` },
						{ fieldtype: "Currency", fieldname: "montant", label: __("Montant concerné"), default: reste, reqd: 1 },
						{ fieldtype: "Date", fieldname: "date_souhaitee", label: __("Nouvelle échéance souhaitée"), reqd: 1 },
						{ fieldtype: "Small Text", fieldname: "motif", label: __("Motif"), reqd: 1 },
						{ fieldtype: "Attach", fieldname: "piece_justificative", label: __("Pièce justificative") },
					],
					primary_action_label: __("Envoyer la demande"),
					primary_action: (v) => frappe.call({ method: "udshed.utils.moratoire.demander", args: { echeance, ...v } }).then(() => {
						d.hide();
						frappe.show_alert({ message: __("Demande de moratoire envoyée."), indicator: "green" });
						frais(s.academic_year);
					}),
				});
				d.show();
			});
			// Tickets et moratoires déjà demandés (chargés après la situation).
			Promise.all([frappe.xcall("udshed.utils.tickets.mes_tickets"), frappe.xcall("udshed.utils.moratoire.mes_moratoires")])
				.then(([t, m]) => {
					const tickets = ((t || {}).tickets || []).map((x) => `<tr><td><b>${esc(x.code)}</b></td><td>${esc(x.raison)}${x.libelle ? " — " + esc(x.libelle) : ""}</td>
						<td class="text-right">${montant(x.montant)}</td><td>${esc(x.moyen)}</td><td>${esc(__(x.statut))}</td>
						<td><a href="/api/method/udshed.utils.tickets.telecharger?ticket=${encodeURIComponent(x.name)}" target="_blank">${__("Ticket")}</a></td></tr>`).join("");
					const mor = (m || []).map((x) => `<tr><td>${esc(frappe.datetime.str_to_user(x.date_demande))}</td><td class="text-right">${montant(x.montant)}</td>
						<td>${esc(frappe.datetime.str_to_user(x.date_souhaitee))}</td><td>${esc(__(x.statut))}${x.date_moratoire ? " — " + __("jusqu'au {0}", [esc(frappe.datetime.str_to_user(x.date_moratoire))]) : ""}
						${x.motif_decision ? `<div class="text-muted small">${esc(x.motif_decision)}</div>` : ""}</td>
						<td>${["Demandée", "En étude"].includes(x.statut) ? "" : `<a href="/api/method/udshed.utils.moratoire.telecharger_decision?demande=${encodeURIComponent(x.name)}" target="_blank">${__("Décision")}</a>`}</td></tr>`).join("");
					$zone.append(`${tickets ? `<h6 class="mt-3">${__("Mes tickets de paiement")}</h6><p class="text-muted small">${__("Payez avec le moyen choisi en donnant le code du ticket : le service financier confirme le paiement et vous délivre le reçu.")}</p>
						<div class="table-responsive"><table class="table table-bordered table-sm"><thead><tr><th>${__("Code")}</th><th>${__("Objet")}</th>
						<th class="text-right">${__("Montant")}</th><th>${__("Moyen")}</th><th>${__("Statut")}</th><th></th></tr></thead><tbody>${tickets}</tbody></table></div>` : ""}
						${mor ? `<h6 class="mt-3">${__("Mes demandes de moratoire")}</h6><div class="table-responsive"><table class="table table-bordered table-sm"><thead><tr>
						<th>${__("Demandée le")}</th><th class="text-right">${__("Montant")}</th><th>${__("Échéance souhaitée")}</th><th>${__("Décision")}</th><th></th></tr></thead>
						<tbody>${mor}</tbody></table></div>` : ""}`);
				});
			const pai = (s.paiements || []).map((p) => `<tr><td>${esc(frappe.datetime.str_to_user(p.date_paiement))}</td>
				<td class="text-right">${montant(p.montant)}</td><td>${esc(p.mode)}</td>
				<td><a href="/api/method/udshed.utils.frais.recu?paiement=${encodeURIComponent(p.name)}" target="_blank">${__("Reçu")}</a></td></tr>`).join("");
			$zone.html(`${choix}${bloque}<p><strong>${__("Reste à payer")} : ${montant(s.total_du)}</strong></p>
				<div class="table-responsive"><table class="table table-bordered table-sm"><thead><tr><th>${__("Échéance")}</th><th>${__("Date")}</th>
				<th class="text-right">${__("Montant")}</th><th class="text-right">${__("Payé")}</th><th class="text-right">${__("Reste")}</th><th>${__("Statut")}</th><th></th></tr></thead>
				<tbody>${ech}</tbody></table></div>
				${pai ? `<h6 class="mt-3">${__("Paiements")}</h6><div class="table-responsive"><table class="table table-bordered table-sm"><thead><tr>
				<th>${__("Date")}</th><th class="text-right">${__("Montant")}</th><th>${__("Mode")}</th><th></th></tr></thead><tbody>${pai}</tbody></table></div>` : ""}`);
		});
	}
};
