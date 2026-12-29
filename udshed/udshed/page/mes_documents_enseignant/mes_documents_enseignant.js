// Mes documents (enseignant) : résumé de l'année, fiches à télécharger (PDF / Word), convention.
// Données : udshed.api.documents_enseignant.mes_documents (limité au compte connecté).
frappe.pages["mes-documents-enseignant"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Mes documents"), single_column: true });
	const API = "udshed.api.documents_enseignant.";
	const etat = { periode: "Année complète", data: null };
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
	const nombre = (v) => (Number(v) || 0).toLocaleString("fr-FR", { maximumFractionDigits: 1 });
	const SYMBOLES = { XAF: "FCFA", XOF: "FCFA", EUR: "€", USD: "$" };
	// 6 500 FCFA : même présentation que sur les documents.
	const argent = (v, devise) => `${Math.round(Number(v) || 0).toLocaleString("fr-FR")} ${SYMBOLES[devise] || devise || ""}`.trim();
	const annee = (window.Udshed && Udshed.Session && Udshed.Session.annee()) || frappe.defaults.get_user_default("academic_year");
	if (annee) page.set_indicator(__("Année {0}", [annee]), "gray");
	page.add_field({
		fieldtype: "Select", fieldname: "periode", label: __("Période"),
		options: ["Année complète", "Semestre 1", "Semestre 2"], default: etat.periode,
		change() { etat.periode = this.get_value(); charger(); },
	});

	$(`<style>
		.md { max-width: 1100px; margin: 0 auto; padding: 4px 0 32px; font-size: 14px; }
		.md-cartes { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; margin-bottom: 18px; }
		.md-carte { border: 1px solid var(--border-color); border-radius: 10px; padding: 14px 16px; background: var(--card-bg); }
		.md-carte .v { font-size: 22px; font-weight: 600; }
		.md-carte .l { color: var(--text-muted); font-size: 13px; }
		.md h5 { margin: 20px 0 10px; font-weight: 600; }
		.md-doc { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 16px;
			border: 1px solid var(--border-color); border-radius: 10px; margin-bottom: 8px; background: var(--card-bg); flex-wrap: wrap; }
		.md-doc .titre { font-weight: 600; }
		.md-doc .msg { color: var(--text-muted); font-size: 13px; }
		.md table { width: 100%; border-collapse: collapse; background: var(--card-bg); border: 1px solid var(--border-color); }
		.md th { text-align: left; font-weight: 600; color: var(--text-muted); font-size: 13px; padding: 9px 12px; background: var(--subtle-fg); }
		.md td { padding: 9px 12px; border-top: 1px solid var(--border-color); }
		.md td.n, .md th.n { text-align: right; font-variant-numeric: tabular-nums; }
		.md .vide { padding: 28px; text-align: center; color: var(--text-muted); border: 1px dashed var(--border-color); border-radius: 10px; }
	</style>`).appendTo(page.main);
	const $racine = $(`<div class="md"></div>`).appendTo(page.main);

	function rendre() {
		const d = etat.data;
		const cartes = [
			[nombre(d.heures_prevues) + " h", __("Heures prévues")],
			[nombre(d.heures_faites) + " h", __("Heures faites ({0})", [d.periode])],
		];
		if (d.vacataire) cartes.push([argent(d.net, d.devise), __("Net à payer ({0})", [d.periode])]);
		if (d.convention) cartes.push([esc(__(d.convention.statut)), __("Convention de vacation")]);
		const docs = (d.documents || []).map((doc) => `<div class="md-doc">
			<div><div class="titre">${esc(__(doc.type_acte))}</div>${doc.possible ? "" : `<div class="msg">${esc(doc.message)}</div>`}</div>
			${doc.possible ? `<div><button class="btn btn-default btn-sm" data-type="${esc(doc.type_acte)}" data-format="pdf">PDF</button>
				<button class="btn btn-default btn-sm" data-type="${esc(doc.type_acte)}" data-format="docx">Word</button></div>`
				: (doc.sur_demande ? `<div><button class="btn btn-primary btn-sm md-demander">${__("Demander une attestation")}</button></div>` : "")}
		</div>`).join("");
		const lignes = (d.lignes || []).map((l) => `<tr><td>${esc(l.intitule)}</td><td>${esc(l.classes)}</td><td>${esc(l.type)}</td>
			<td class="n">${nombre(l.prevu)}</td><td class="n">${nombre(l.fait)}</td><td class="n">${nombre(l.avancement)} %</td></tr>`).join("");
		$racine.html(`
			<div class="md-cartes">${cartes.map(([v, l]) => `<div class="md-carte"><div class="v">${v}</div><div class="l">${esc(l)}</div></div>`).join("")}</div>
			<h5>${__("Documents")}</h5>${docs || `<div class="vide">${__("Aucun document disponible.")}</div>`}
			<h5>${__("Mes cours")}</h5>
			${lignes ? `<table><thead><tr><th>${__("Cours")}</th><th>${__("Classes")}</th><th>${__("Type")}</th>
				<th class="n">${__("Prévu (h)")}</th><th class="n">${__("Fait (h)")}</th><th class="n">${__("Avancement")}</th></tr></thead>
				<tbody>${lignes}</tbody></table>` : `<div class="vide">${__("Aucun cours ne vous est affecté pour cette année.")}</div>`}
			<div class="md-etats"></div><div class="md-attestations"></div>
			<div class="md-dossier"></div><div class="md-surveillances"></div><div class="md-tickets"></div>
		`);
		etats_vacation();
		attestations();
		dossier();
		surveillances();
		// Tickets de paiement : module Finances.
		if (!window.Udshed || !Udshed.module_actif || Udshed.module_actif("finances")) tickets();
	}

	// ---- Mes états de vacation : circuit de paiement (udshed/utils/paiement_vacations.py)
	const PV = "udshed.utils.paiement_vacations.";
	const couleur_etat = { "Brouillon": "gray", "Vérification pédagogique": "orange", "Validation du décanat": "orange",
		"Visa financier": "blue", "Bon pour paiement": "blue", "Payé partiellement": "yellow", "Payé": "green" };
	function etats_vacation() {
		frappe.xcall(PV + "mes_etats", { academic_year: annee }).then((d) => {
			const etats = d.etats || [];
			if (!etats.length) { $racine.find(".md-etats").empty(); return; }
			const lignes = etats.map((e) => `<tr>
				<td>${esc(e.semestre)} — ${esc(e.faculte_libelle)}<div class="text-muted small">${esc(e.name)}</div></td>
				<td><span class="indicator-pill ${couleur_etat[e.statut] || "gray"}">${esc(__(e.statut))}</span>
					${e.reclamation_statut ? `<div class="small ${e.reclamation_statut === "Ouverte" ? "text-warning" : "text-muted"}">${__("Réclamation")} : ${esc(__(e.reclamation_statut))}${e.reclamation_reponse ? " — " + esc(e.reclamation_reponse) : ""}</div>` : ""}</td>
				<td class="n">${nombre(e.heures)} h</td><td class="n">${argent(e.net_a_payer, d.devise)}</td>
				<td class="n">${argent(e.verse, d.devise)}</td><td class="n">${argent(e.reste, d.devise)}</td>
				<td><button class="btn btn-xs btn-default md-etat-doc" data-etat="${esc(e.name)}" data-type="Fiche de règlement des vacations">${__("Fiche")}</button>
					${e.attestation ? `<button class="btn btn-xs btn-default md-etat-doc" data-etat="${esc(e.name)}" data-type="Attestation de paiement des vacations">${__("Attestation de paiement")}</button>` : ""}
					${e.peut_reclamer ? `<button class="btn btn-xs btn-default md-reclamer" data-etat="${esc(e.name)}">${__("Réclamer")}</button>` : ""}</td></tr>`).join("");
			$racine.find(".md-etats").html(`<h5>${__("Mes états de vacation")}</h5>
				<p class="text-muted">${__("Chaque semestre, vos séances réglées sont arrêtées dans un état : vérifié par le coordonnateur, validé par le décanat, visé puis payé par le service financier.")}</p>
				<table><thead><tr><th>${__("Semestre")}</th><th>${__("Étape")}</th><th class="n">${__("Heures")}</th><th class="n">${__("Net à payer")}</th>
				<th class="n">${__("Versé")}</th><th class="n">${__("Reste")}</th><th></th></tr></thead><tbody>${lignes}</tbody></table>`);
			$racine.find(".md-etat-doc").on("click", function () {
				open_url_post("/api/method/" + API + "telecharger", { type_acte: $(this).data("type"), etat: $(this).data("etat"), format: "pdf" }, true);
			});
			$racine.find(".md-reclamer").on("click", function () {
				const etat = $(this).data("etat");
				frappe.prompt([{ fieldname: "texte", fieldtype: "Small Text", reqd: 1,
					label: __("Votre réclamation (séance manquante, heures, taux, prestation…)") }],
				(v) => frappe.xcall(PV + "reclamer", { etat, texte: v.texte }).then(() => {
					frappe.show_alert({ message: __("Réclamation envoyée au service des partenariats."), indicator: "green" });
					etats_vacation();
				}), __("Réclamation sur mes vacations"));
			});
		}).catch(() => {});
	}

	// ---- Attestations d'enseignement : demande, signature du vice-doyen (udshed/utils/attestations_enseignement.py)
	const AE = "udshed.utils.attestations_enseignement.";
	const couleur_dem = { "Demandée": "orange", "Transmise au vice-doyen": "blue", "Signée": "green", "Refusée": "red" };
	function attestations() {
		frappe.xcall(AE + "mes_demandes").then((liste) => {
			if (!(liste || []).length) { $racine.find(".md-attestations").empty(); return; }
			const lignes = liste.map((x) => `<tr><td>${esc(x.academic_year)} — ${esc(x.libelle)}${x.filiere_libelle ? " — " + esc(x.filiere_libelle) : ""}</td>
				<td><span class="indicator-pill ${couleur_dem[x.statut] || "gray"}">${esc(__(x.statut))}</span>
					${x.motif_refus ? `<div class="small text-muted">${esc(x.motif_refus)}</div>` : ""}</td>
				<td>${x.statut === "Signée" ? `<a class="btn btn-xs btn-default" target="_blank" href="/api/method/${AE}telecharger?demande=${encodeURIComponent(x.name)}&format=pdf">PDF</a>
					<a class="btn btn-xs btn-default" target="_blank" href="/api/method/${AE}telecharger?demande=${encodeURIComponent(x.name)}&format=docx">Word</a>` : ""}</td></tr>`).join("");
			$racine.find(".md-attestations").html(`<h5>${__("Mes demandes d'attestation d'enseignement")}</h5>
				<table><thead><tr><th>${__("Période")}</th><th>${__("Statut")}</th><th></th></tr></thead><tbody>${lignes}</tbody></table>`);
		}).catch(() => {});
	}

	function demander_attestation() {
		frappe.xcall(AE + "mes_filieres", { academic_year: annee }).then((filieres) => {
			const dlg = new frappe.ui.Dialog({
				title: __("Demander une attestation d'enseignement"),
				fields: [
					{ fieldtype: "HTML", options: `<p class="text-muted">${__("Le service des partenariats vérifie votre demande puis la transmet au vice-doyen, qui signe l'attestation.")}</p>` },
					{ fieldtype: "Select", fieldname: "portee", label: __("Période"), reqd: 1, default: "Année complète",
					  options: ["Année complète", "Semestre 1", "Semestre 2", "Période"] },
					{ fieldtype: "Date", fieldname: "date_debut", label: __("Du"), depends_on: "eval:doc.portee=='Période'", mandatory_depends_on: "eval:doc.portee=='Période'" },
					{ fieldtype: "Date", fieldname: "date_fin", label: __("Au"), depends_on: "eval:doc.portee=='Période'", mandatory_depends_on: "eval:doc.portee=='Période'" },
					{ fieldtype: "Select", fieldname: "filiere", label: __("Filière"),
					  options: [{ value: "", label: __("Toutes mes filières") }].concat(filieres || []) },
					{ fieldtype: "Small Text", fieldname: "motif", label: __("Motif (dossier de promotion, candidature…)") },
				],
				primary_action_label: __("Envoyer la demande"),
				primary_action: (v) => frappe.xcall(AE + "demander", { ...v, academic_year: annee }).then(() => {
					dlg.hide();
					frappe.show_alert({ message: __("Demande envoyée au service des partenariats."), indicator: "green" });
					attestations();
				}),
			});
			dlg.show();
		});
	}
	$racine.on("click", ".md-demander", demander_attestation);

	// ---- Mon dossier : pièces (CV, diplômes…) et renouvellement de la vacation (udshed/utils/dossier_enseignant.py)
	const DE = "udshed.utils.dossier_enseignant.";
	const couleur = { "Validée": "green", "Déposée": "blue", "Rejetée": "red", "Manquante": "orange" };
	function dossier() {
		frappe.xcall(DE + "mon_dossier", { academic_year: annee }).then((d) => {
			const exig = (d.exigences || []).map((e) => `<tr><td>${esc(e.piece)}${e.obligatoire ? " *" : ""}${e.annuelle ? ` <span class="text-muted small">(${__("chaque année")})</span>` : ""}</td>
				<td><span class="indicator-pill ${couleur[e.statut] || "gray"}">${esc(__(e.statut))}</span>${e.commentaire ? `<div class="text-muted small">${esc(e.commentaire)}</div>` : ""}</td></tr>`).join("");
			const pieces = (d.pieces || []).map((p) => `<tr><td>${esc(p.type_piece)}${p.libelle ? " — " + esc(p.libelle) : ""}</td><td>${esc(p.academic_year || "")}</td>
				<td><a href="${esc(p.fichier)}" target="_blank">${__("Ouvrir")}</a></td><td>${esc(__(p.statut))}</td>
				<td>${p.statut !== "Validée" ? `<button class="btn btn-xs btn-default md-retirer" data-p="${esc(p.name)}">${__("Retirer")}</button>` : ""}</td></tr>`).join("");
			const conv = d.convention ? __("Convention {0} : {1}", [d.annee, __(d.convention.statut)]) : "";
			const renouveler = d.statut === "Vacataire" && !d.convention
				? `<button class="btn btn-primary btn-sm md-renouveler">${__("Renouveler mon dossier de vacation {0}", [d.annee])}</button>` : "";
			$racine.find(".md-dossier").html(`<h5>${__("Mon dossier")}</h5>
				${d.statut === "Vacataire" ? `<p class="text-muted">${__("En début d'année, renouvelez votre dossier de vacation avant de recevoir vos enseignements.")} ${esc(conv)}</p>` : ""}
				<div class="mb-2"><button class="btn btn-default btn-sm md-deposer">${__("Déposer une pièce")}</button> ${renouveler}</div>
				${exig ? `<table class="mb-3"><thead><tr><th>${__("Pièce exigée")}</th><th>${__("État")}</th></tr></thead><tbody>${exig}</tbody></table>` : ""}
				${pieces ? `<table><thead><tr><th>${__("Pièce déposée")}</th><th>${__("Année")}</th><th></th><th>${__("Statut")}</th><th></th></tr></thead><tbody>${pieces}</tbody></table>` : ""}`);
			$racine.find(".md-deposer").on("click", () => {
				const dlg = new frappe.ui.Dialog({
					title: __("Déposer une pièce"),
					fields: [
						{ fieldtype: "Select", fieldname: "type_piece", label: __("Pièce"), options: d.types || [], reqd: 1 },
						{ fieldtype: "Data", fieldname: "libelle", label: __("Précision (ex. Doctorat en informatique)") },
						{ fieldtype: "Check", fieldname: "annuelle", label: __("Pièce de l'année {0}", [d.annee]), default: 1 },
						{ fieldtype: "Attach", fieldname: "fichier", label: __("Fichier"), reqd: 1 },
					],
					primary_action_label: __("Déposer"),
					primary_action: (v) => frappe.xcall(DE + "deposer_piece", { type_piece: v.type_piece, file_url: v.fichier, libelle: v.libelle,
						academic_year: v.annuelle ? d.annee : null }).then(() => { dlg.hide(); dossier(); }),
				});
				dlg.show();
			});
			$racine.find(".md-retirer").on("click", function () {
				frappe.xcall(DE + "retirer_piece", { piece: $(this).data("p") }).then(dossier);
			});
			$racine.find(".md-renouveler").on("click", () =>
				frappe.xcall(DE + "renouveler", { academic_year: d.annee }).then(() => {
					frappe.show_alert({ message: __("Dossier renouvelé : le responsable des partenariats prépare votre convention."), indicator: "green" });
					charger();
				}));
		}).catch(() => {});
	}

	// ---- Mes surveillances d'examens (udshed/utils/surveillance.py)
	function surveillances() {
		frappe.xcall("udshed.utils.surveillance.mes_surveillances").then((d) => {
			const hh = (t) => (t || "").slice(0, 5);
			const sv = (d.surveillances || []).map((s) => `<tr><td>${esc(frappe.datetime.str_to_user(s.date))} ${esc(hh(s.heure_debut))}</td>
				<td>${esc(s.type_epreuve)} — ${esc(s.intitule || "")}</td><td>${esc(s.salle || "")}</td><td>${esc(s.role || "")}</td>
				<td>${s.rapport_fait ? __("Rapport rédigé") : `<button class="btn btn-xs btn-default md-rapport" data-s="${esc(s.name)}">${__("Rédiger le rapport")}</button>`}</td></tr>`).join("");
			const plans = (d.plans || []).map((p) => `<tr><td>${esc(frappe.datetime.str_to_user(p.date))}</td><td>${esc(p.creneau || "")}</td>
				<td>${esc(p.groupe)}</td><td>${esc(p.plan)}</td></tr>`).join("");
			if (!sv && !plans) { $racine.find(".md-surveillances").empty(); return; }
			$racine.find(".md-surveillances").html(`<h5>${__("Mes surveillances")}</h5>
				${sv ? `<table class="mb-3"><thead><tr><th>${__("Date")}</th><th>${__("Épreuve")}</th><th>${__("Salle")}</th><th>${__("Rôle")}</th><th></th></tr></thead><tbody>${sv}</tbody></table>` : ""}
				${plans ? `<table><thead><tr><th>${__("Date")}</th><th>${__("Créneau")}</th><th>${__("Mon groupe")}</th><th>${__("Plan")}</th></tr></thead><tbody>${plans}</tbody></table>` : ""}`);
			$racine.find(".md-rapport").on("click", function () {
				const surveillance = $(this).data("s");
				frappe.prompt([
					{ fieldname: "nb_presents", fieldtype: "Int", label: __("Étudiants présents") },
					{ fieldname: "nb_copies", fieldtype: "Int", label: __("Copies remises") },
					{ fieldname: "incidents", fieldtype: "Small Text", label: __("Incidents (fraude, retard…)") },
					{ fieldname: "rapport", fieldtype: "Text", label: __("Rapport"), reqd: 1 },
				], (v) => frappe.xcall("udshed.utils.surveillance.rediger_rapport", { surveillance, ...v }).then(surveillances),
				__("Rapport de surveillance"));
			});
		}).catch(() => {});
	}

	// ---- Tickets de paiement (udshed/utils/tickets.py)
	function tickets() {
		frappe.xcall("udshed.utils.tickets.mes_tickets").then((d) => {
			const lignes = (d.tickets || []).map((t) => `<tr><td><b>${esc(t.code)}</b></td><td>${esc(t.raison)}${t.libelle ? " — " + esc(t.libelle) : ""}</td>
				<td class="n">${esc(format_currency(t.montant))}</td><td>${esc(t.moyen)}</td><td>${esc(__(t.statut))}</td>
				<td><a href="/api/method/udshed.utils.tickets.telecharger?ticket=${encodeURIComponent(t.name)}" target="_blank">${__("Ticket")}</a></td></tr>`).join("");
			$racine.find(".md-tickets").html(`<h5>${__("Tickets de paiement")}</h5>
				<div class="mb-2"><button class="btn btn-default btn-sm md-ticket">${__("Générer un ticket")}</button></div>
				${lignes ? `<table><thead><tr><th>${__("Code")}</th><th>${__("Objet")}</th><th class="n">${__("Montant")}</th><th>${__("Moyen")}</th><th>${__("Statut")}</th><th></th></tr></thead><tbody>${lignes}</tbody></table>` : ""}`);
			$racine.find(".md-ticket").on("click", () => {
				const dlg = new frappe.ui.Dialog({
					title: __("Générer un ticket de paiement"),
					fields: [
						{ fieldtype: "Select", fieldname: "raison", label: __("Raison"), reqd: 1,
						  options: ["Frais d'examen / rattrapage", "Délivrance d'acte", "Autre"] },
						{ fieldtype: "Data", fieldname: "libelle", label: __("Précision") },
						{ fieldtype: "Currency", fieldname: "montant", label: __("Montant"), reqd: 1 },
						{ fieldtype: "Select", fieldname: "moyen", label: __("Moyen de paiement"), reqd: 1, options: (d.moyens || []).map((m) => m.moyen) },
					],
					primary_action_label: __("Générer"),
					primary_action: (v) => frappe.xcall("udshed.utils.tickets.generer_ticket_enseignant", v).then((t) => {
						dlg.hide();
						window.open(`/api/method/udshed.utils.tickets.telecharger?ticket=${encodeURIComponent(t.name)}`);
						tickets();
					}),
				});
				dlg.show();
			});
		}).catch(() => {});
	}

	$racine.on("click", "button[data-type]", function () {
		open_url_post("/api/method/" + API + "telecharger", {
			type_acte: $(this).data("type"), format: $(this).data("format"), academic_year: annee, periode: etat.periode,
		}, true);
	});

	function charger() {
		frappe.xcall(API + "mes_documents", { academic_year: annee, periode: etat.periode })
			.then((r) => { etat.data = r; rendre(); })
			.catch(() => $racine.html(`<div class="vide">${__("Aucune fiche enseignant n'est liée à votre compte.")}</div>`));
	}
	charger();
};
