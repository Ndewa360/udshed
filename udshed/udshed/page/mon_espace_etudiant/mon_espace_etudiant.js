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
				<button class="mee-onglet" data-onglet="documents" role="tab">${__("Mes documents")}</button>
				<button class="mee-onglet" data-onglet="requetes" role="tab">${__("Mes requêtes")}</button>
				<button class="mee-onglet" data-onglet="frais" role="tab">${__("Mes frais")}</button>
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

	$racine.on("click", ".mee-onglet", function () {
		$racine.find(".mee-onglet").removeClass("actif");
		$(this).addClass("actif");
		afficher($(this).data("onglet"));
	});

	function afficher(onglet) {
		if (onglet === "grille") return grille();
		if (onglet === "planning") return planning();
		if (onglet === "resultats") return resultats();
		if (onglet === "documents") return documents();
		if (onglet === "requetes") return requetes();
		if (onglet === "frais") return frais();
		$zone.html(`<div class="mee-vide">${__("La réinscription se fait chaque année pendant la session ouverte.")}<br><br>
			<a class="btn btn-primary btn-sm" href="/app/reinscription_etudiant">${__("Ouvrir ma réinscription")}</a></div>`);
	}

	function grille() {
		$zone.html(`<div class="text-muted">${__("Chargement...")}</div>`);
		frappe.call({ method: API + "ma_grille" }).then((r) => {
			const g = r.message || {};
			if (!(g.cours || []).length) {
				$zone.html(`<div class="mee-vide">${__("Aucune UE n'est encore enregistrée pour vous cette année.")}</div>`);
				return;
			}
			const lignes = g.cours.map((c) => `<tr><td>${esc(c.code)}</td><td>${esc(c.intitule)}</td><td>${esc(c.semestre)}</td>
				<td class="text-right">${esc(c.credits)}</td><td>${esc((c.enseignants || []).join(", "))}</td></tr>`).join("");
			$zone.html(`<div class="mee-meta" style="margin-bottom:8px">${esc(g.filiere)} ${esc(g.niveau)} · ${esc(g.annee)} ·
				${__("Total")} <b>${esc(g.total_credits)}</b> ${__("crédits")}</div>
				<div class="table-responsive"><table class="table table-bordered table-sm">
				<thead><tr><th>${__("Code")}</th><th>${__("Unité d'enseignement")}</th><th>${__("Semestre")}</th>
				<th class="text-right">${__("Crédits")}</th><th>${__("Enseignants")}</th></tr></thead><tbody>${lignes}</tbody></table></div>`);
		});
	}

	function planning() {
		$zone.html(`<div class="text-muted">${__("Chargement...")}</div>`);
		frappe.call({ method: API + "mon_planning", args: { week_start: lundi } }).then((r) => {
			const p = r.message || {};
			lundi = p.debut || lundi;
			let html = `<div class="mee-semaine">
				<button class="btn btn-default btn-xs mee-prec">&larr; ${__("Semaine précédente")}</button>
				<b>${__("Semaine du {0} au {1}", [frappe.datetime.str_to_user(p.debut), frappe.datetime.str_to_user(p.fin)])}</b>
				<button class="btn btn-default btn-xs mee-suiv">${__("Semaine suivante")} &rarr;</button></div>`;
			if (!(p.seances || []).length) {
				html += `<div class="mee-vide">${__("Aucune séance programmée cette semaine.")}</div>`;
			} else {
				let jour = "";
				p.seances.forEach((s) => {
					if (s.jour !== jour) {
						jour = s.jour;
						html += `<div class="mee-jour">${esc(moment(s.jour).format("dddd D MMMM"))}</div>`;
					}
					const lieu = s.mode === "En ligne" ? __("En ligne") : [s.batiment, s.salle].filter(Boolean).join(" · ") || __("Salle à préciser");
					html += `<div class="mee-seance"><div class="mee-heure">${esc(s.debut)} – ${esc(s.fin)}</div>
						<div><b>${esc(s.cours)}</b> <span class="text-muted">${esc(s.type)}</span><div class="mee-meta">${esc(lieu)}</div></div></div>`;
				});
			}
			$zone.html(html);
			$zone.find(".mee-prec").on("click", () => { lundi = frappe.datetime.add_days(lundi, -7); planning(); });
			$zone.find(".mee-suiv").on("click", () => { lundi = frappe.datetime.add_days(lundi, 7); planning(); });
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
				<td>${esc(q.objet)}</td><td>${esc(__(q.statut))}</td><td>${esc(q.reponse || "")}</td></tr>`).join("");
			$zone.html(`<div class="mb-2"><button class="btn btn-primary btn-sm mee-nouvelle">${__("Nouvelle requête")}</button></div>
				${liste ? `<div class="table-responsive"><table class="table table-bordered table-sm"><thead><tr><th>${__("N°")}</th>
				<th>${__("Type")}</th><th>${__("Objet")}</th><th>${__("Statut")}</th><th>${__("Réponse")}</th></tr></thead><tbody>${liste}</tbody></table></div>`
				: `<div class="mee-vide">${__("Aucune requête.")}</div>`}`);
			$zone.find(".mee-nouvelle").on("click", () => {
				const d = new frappe.ui.Dialog({
					title: __("Nouvelle requête"),
					fields: [
						{ fieldtype: "Select", fieldname: "type_requete", label: __("Type"), reqd: 1, options: data.types || [] },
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
			const ech = s.echeances.map((e) => `<tr><td>${esc(e.libelle)}<div class="text-muted small">${esc(e.academic_year)}</div></td>
				<td>${esc(frappe.datetime.str_to_user(e.date_echeance))}</td><td class="text-right">${montant(e.montant)}</td>
				<td class="text-right">${montant(e.montant_paye)}</td><td class="text-right">${montant(e.reste)}</td>
				<td><span class="indicator-pill ${couleur[e.statut] || "gray"}">${esc(__(e.statut))}</span></td></tr>`).join("");
			const pai = (s.paiements || []).map((p) => `<tr><td>${esc(frappe.datetime.str_to_user(p.date_paiement))}</td>
				<td class="text-right">${montant(p.montant)}</td><td>${esc(p.mode)}</td>
				<td><a href="/api/method/udshed.utils.frais.recu?paiement=${encodeURIComponent(p.name)}" target="_blank">${__("Reçu")}</a></td></tr>`).join("");
			$zone.html(`${choix}${bloque}<p><strong>${__("Reste à payer")} : ${montant(s.total_du)}</strong></p>
				<div class="table-responsive"><table class="table table-bordered table-sm"><thead><tr><th>${__("Échéance")}</th><th>${__("Date")}</th>
				<th class="text-right">${__("Montant")}</th><th class="text-right">${__("Payé")}</th><th class="text-right">${__("Reste")}</th><th>${__("Statut")}</th></tr></thead>
				<tbody>${ech}</tbody></table></div>
				${pai ? `<h6 class="mt-3">${__("Paiements")}</h6><div class="table-responsive"><table class="table table-bordered table-sm"><thead><tr>
				<th>${__("Date")}</th><th class="text-right">${__("Montant")}</th><th>${__("Mode")}</th><th></th></tr></thead><tbody>${pai}</tbody></table></div>` : ""}`);
		});
	}
};
