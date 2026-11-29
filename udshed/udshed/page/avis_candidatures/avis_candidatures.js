// Avis sur les candidatures : un enseignant PERMANENT consulte les candidatures des filières de sa faculté
// (informations, pièces du dossier) et donne un avis que la scolarité voit dans la consultation.
// Serveur : udshed/utils/dossier_enseignant.py.
frappe.pages["avis-candidatures"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Avis sur les candidatures"), single_column: true });
	const API = "udshed.utils.dossier_enseignant.";
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
	const COULEURS = { Favorable: "green", "Réservé": "orange", "Défavorable": "red" };
	$(`<style>
		.avc { max-width: 1100px; margin: 0 auto; padding: 4px 0 32px; font-size: 14px; }
		.avc table { width: 100%; border-collapse: collapse; background: var(--card-bg); border: 1px solid var(--border-color); }
		.avc th { text-align: left; font-weight: 600; color: var(--text-muted); font-size: 13px; padding: 9px 12px; background: var(--subtle-fg); }
		.avc td { padding: 9px 12px; border-top: 1px solid var(--border-color); }
		.avc .vide { padding: 28px; text-align: center; color: var(--text-muted); border: 1px dashed var(--border-color); border-radius: 10px; }
	</style>`).appendTo(page.main);
	const $racine = $(`<div class="avc"></div>`).appendTo(page.main);

	function charger() {
		frappe.xcall(API + "candidatures_a_aviser").then((d) => {
			page.set_indicator(d.faculte, "gray");
			const lignes = (d.candidatures || []).map((c) => `<tr><td>${esc(c.name)}</td><td>${esc(c.full_name)}</td>
				<td>${esc(c.filiere_label)} — ${esc(c.niveau || "")}</td><td>${esc(__(c.candidature_status))}</td>
				<td>${c.mon_avis ? `<span class="indicator-pill ${COULEURS[c.mon_avis] || "gray"}">${esc(__(c.mon_avis))}</span>` : ""}</td>
				<td><button class="btn btn-xs btn-default" data-c="${esc(c.name)}">${c.mon_avis ? __("Revoir") : __("Donner mon avis")}</button></td></tr>`).join("");
			$racine.html(lignes
				? `<p class="text-muted">${__("Candidatures en cours d'étude des filières de votre faculté. Votre avis éclaire la décision de la scolarité ; il ne la remplace pas.")}</p>
					<table><thead><tr><th>${__("Dossier")}</th><th>${__("Candidat")}</th><th>${__("Formation")}</th><th>${__("Statut")}</th>
					<th>${__("Mon avis")}</th><th></th></tr></thead><tbody>${lignes}</tbody></table>`
				: `<div class="vide">${__("Aucune candidature en cours d'étude dans votre faculté.")}</div>`);
		}).catch(() => $racine.html(`<div class="vide">${__("Les avis sont donnés par les enseignants permanents rattachés à une faculté (fiche enseignant).")}</div>`));
	}

	$racine.on("click", "button[data-c]", function () {
		const candidature = $(this).data("c");
		frappe.xcall(API + "detail_candidature", { candidature }).then((c) => {
			const choix = (c.choix || []).map((x) => `<li>${esc(x.choix)} : ${esc(x.filiere)} — ${esc(x.niveau || "")}</li>`).join("");
			const diplomes = (c.diplomes || []).map((x) => `<li>${esc(x.diplome)} ${esc(x.annee || "")} ${esc(x.serie || "")} ${esc(x.mention || "")}</li>`).join("");
			const pieces = (c.pieces || []).map((p) => `<li><a target="_blank"
				href="/api/method/${API}fichier_candidature?candidature=${encodeURIComponent(c.name)}&index=${p.index}">${esc(p.piece)}</a>
				<span class="text-muted small">(${esc(__(p.statut))})</span></li>`).join("");
			const d = new frappe.ui.Dialog({
				title: __("Candidature {0} — {1}", [c.name, c.nom]),
				size: "large",
				fields: [
					{ fieldtype: "HTML", options: `<p>${esc(c.filiere)} — ${esc(c.niveau || "")} · ${esc(__(c.statut))}${c.naissance ? " · " + __("né(e) le {0}", [esc(c.naissance)]) : ""}</p>
						${choix ? `<h6>${__("Choix de formation")}</h6><ul>${choix}</ul>` : ""}
						${diplomes ? `<h6>${__("Diplômes")}</h6><ul>${diplomes}</ul>` : ""}
						<h6>${__("Pièces du dossier")}</h6>${pieces ? `<ul>${pieces}</ul>` : `<p class="text-muted">${__("Aucune pièce déposée.")}</p>`}` },
					{ fieldtype: "Select", fieldname: "avis", label: __("Mon avis"), reqd: 1, options: ["Favorable", "Réservé", "Défavorable"],
					  default: c.mon_avis ? c.mon_avis.avis : null },
					{ fieldtype: "Small Text", fieldname: "commentaire", label: __("Commentaire"), default: c.mon_avis ? c.mon_avis.commentaire : "" },
				],
				primary_action_label: __("Enregistrer mon avis"),
				primary_action: (v) => frappe.xcall(API + "donner_avis_candidature", { candidature: c.name, ...v }).then(() => {
					d.hide();
					frappe.show_alert({ message: __("Avis enregistré."), indicator: "green" });
					charger();
				}),
			});
			d.show();
		});
	});

	charger();
};
