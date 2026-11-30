// Requêtes et conseils (enseignant) : requêtes que le doyen / vice-doyen lui a transférées pour avis, et conseils de
// discipline dont il est membre. Données : udshed.api.espace_enseignant.mes_sollicitations (compte connecté seulement).
frappe.pages["mes-sollicitations"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Requêtes et conseils"), single_column: true });
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
	const date = (v) => (v ? frappe.datetime.str_to_user(v) : "");
	const COULEUR = { "Soumise": "orange", "En traitement": "blue", "Répondue": "green", "Rejetée": "red", "Clôturée": "gray" };

	$(`<style>
		.ms { max-width: 1000px; margin: 0 auto; padding: 4px 0 32px; font-size: 14px; }
		.ms h5 { margin: 18px 0 10px; font-weight: 600; }
		.ms-item { border: 1px solid var(--border-color); border-radius: 10px; padding: 12px 16px; margin-bottom: 8px;
			background: var(--card-bg); display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; align-items: center; }
		.ms-item .titre { font-weight: 600; }
		.ms-item .meta { color: var(--text-muted); font-size: 13px; }
		.ms-vide { color: var(--text-muted); padding: 12px 0; }
		.ms-a-faire { border-left: 4px solid var(--orange-500, #f08000); }
	</style>`).appendTo(page.main);
	const $racine = $('<div class="ms"></div>').appendTo(page.main);

	function charger() {
		frappe.call("udshed.api.espace_enseignant.mes_sollicitations").then((r) => afficher(r.message || {}));
	}

	function afficher(d) {
		const reqs = d.requetes || [], conseils = d.conseils || [];
		$racine.html(`
			<h5>${__("Requêtes transférées pour avis")}</h5>
			${reqs.length ? reqs.map((q, i) => `
				<div class="ms-item ${q.a_repondre ? "ms-a-faire" : ""}">
					<div><div class="titre">${esc(q.objet)} <span class="indicator-pill ${COULEUR[q.statut] || "gray"}">${esc(q.statut)}</span></div>
						<div class="meta">${esc(q.type_requete)} · ${esc(q.etudiant)}${q.matiere ? " · " + esc(q.matiere) : ""} · ${date(q.creation)}</div>
						${q.reponse_enseignant ? `<div class="meta">${__("Votre réponse")} : ${esc(q.reponse_enseignant)}</div>` : ""}</div>
					<div>${q.a_repondre ? `<button class="btn btn-primary btn-sm ms-repondre" data-i="${i}">${__("Répondre")}</button>`
						: `<span class="meta">${__("Réponse envoyée au doyen / vice-doyen")}</span>`}</div>
				</div>`).join("") : `<div class="ms-vide">${__("Aucune requête ne vous a été transférée.")}</div>`}
			<h5>${__("Conseils de discipline dont vous êtes membre")}</h5>
			${conseils.length ? conseils.map((c, i) => `
				<div class="ms-item">
					<div><div class="titre">${esc(c.objet)}</div>
						<div class="meta">${date(c.date)}${c.lieu ? " · " + esc(c.lieu) : ""} · ${esc(c.statut)} · ${(c.cas || []).length} ${__("cas")}</div></div>
					<div><button class="btn btn-default btn-sm ms-conseil" data-i="${i}">${__("Voir les décisions")}</button></div>
				</div>`).join("") : `<div class="ms-vide">${__("Vous n'êtes membre d'aucun conseil de discipline.")}</div>`}`);
		$racine.find(".ms-repondre").on("click", function () { repondre(reqs[$(this).data("i")]); });
		$racine.find(".ms-conseil").on("click", function () { voir_conseil(conseils[$(this).data("i")]); });
	}

	function repondre(q) {
		frappe.call("udshed.api.requetes.droits_requete", { requete: q.name }).then((r) => {
			const d = r.message || {};
			const champs = [
				{ fieldtype: "HTML", fieldname: "rappel", options: `<p><b>${esc(q.objet)}</b></p><p class="text-muted">${esc(q.description || "")}</p>` },
				{ fieldname: "reponse", fieldtype: "Small Text", label: __("Votre réponse au doyen / vice-doyen"), reqd: 1 },
			];
			if ((d.composantes || []).length) {
				champs.push({ fieldtype: "HTML", fieldname: "aide", options: `<p class="text-muted small">${__("Pour corriger la note, indiquez la nouvelle valeur des composantes concernées (laissez vide sinon). La correction sera appliquée par le doyen / vice-doyen.")}</p>` });
				d.composantes.forEach((c, i) => champs.push({
					fieldname: "c" + i, fieldtype: "Data", label: `${c.composante} (${__("actuelle")} : ${c.valeur == null ? "—" : c.valeur})`,
				}));
			}
			const dlg = new frappe.ui.Dialog({
				title: __("Avis sur la requête"), fields: champs, primary_action_label: __("Envoyer"),
				primary_action(v) {
					const lignes = (d.composantes || [])
						.map((c, i) => ({ champ: c.champ, brut: String(v["c" + i] || "").trim().replace(",", ".") }))
						.filter((l) => l.brut !== "")
						.map((l) => ({ champ: l.champ, nouvelle_valeur: parseFloat(l.brut) }));
					if (lignes.some((l) => isNaN(l.nouvelle_valeur) || l.nouvelle_valeur < 0 || l.nouvelle_valeur > 20)) {
						frappe.msgprint(__("Une note doit être un nombre entre 0 et 20."));
						return;
					}
					frappe.call({ method: "udshed.api.requetes.repondre_enseignant", freeze: true,
								  args: { requete: q.name, reponse: v.reponse, lignes } }).then(() => {
						dlg.hide();
						frappe.show_alert({ message: __("Réponse envoyée au doyen / vice-doyen"), indicator: "green" });
						charger();
					});
				},
			});
			dlg.show();
		});
	}

	function voir_conseil(c) {
		const cas = (c.cas || []).map((x) => `<tr><td>${esc(x.nom || x.student)}</td><td>${esc(x.faits || "")}</td>
			<td>${esc(x.decision || "")}${x.duree_jours ? " (" + esc(x.duree_jours) + " j)" : ""}</td></tr>`).join("");
		frappe.msgprint({
			title: esc(c.objet), wide: true,
			message: `<p class="text-muted">${date(c.date)}${c.lieu ? " · " + esc(c.lieu) : ""}${c.president ? " · " + __("Président") + " : " + esc(c.president) : ""}</p>
				<table class="table table-bordered table-sm"><thead><tr><th>${__("Étudiant")}</th><th>${__("Faits")}</th><th>${__("Décision")}</th></tr></thead>
				<tbody>${cas || `<tr><td colspan="3" class="text-muted">${__("Aucun cas")}</td></tr>`}</tbody></table>
				${c.rapport ? `<h6>${__("Rapport")}</h6><div>${frappe.utils.html2text ? esc(frappe.utils.html2text(c.rapport)) : esc(c.rapport)}</div>` : ""}`,
		});
	}

	charger();
};
