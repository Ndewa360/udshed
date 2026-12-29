// Lot de paiement des vacations : génération des états, étapes groupées, état de paiement (PDF).
const API_PV = "udshed.utils.paiement_vacations.";
const SYMBOLES_PV = { XAF: "FCFA", XOF: "FCFA", EUR: "€", USD: "$" };

frappe.ui.form.on("Lot Paiement Vacation", {
	refresh(frm) {
		const champ = frm.get_field("synthese");
		if (frm.is_new()) {
			champ.$wrapper.html(`<div class="text-muted">${__("Enregistrez le lot, puis générez ses états de vacation.")}</div>`);
			return;
		}
		const roles = frappe.user_roles;
		const a = (r) => roles.includes(r) || roles.includes("System Manager");
		if (a("Responsable des partenariats")) {
			frm.add_custom_button(__("Générer / compléter les états"), () =>
				frappe.xcall(API_PV + "generer", { lot: frm.doc.name }).then((r) => {
					frappe.msgprint(__("États créés : {0} · recalculés : {1}{2}", [r.crees.length, r.mis_a_jour.length,
						r.reportes.length ? " · " + __("{0} enseignant(s) déjà en circuit : leurs nouvelles séances iront au lot suivant", [r.reportes.length]) : ""]));
					frm.reload_doc();
				}));
			frm.add_custom_button(__("Soumettre tous les brouillons"), () => groupee(frm, "soumettre"), __("Étapes"));
		}
		if (a("Coordonateur")) frm.add_custom_button(__("Confirmer les heures de mes classes"), () => groupee(frm, "confirmer_heures"), __("Étapes"));
		if (a("Doyen") || a("Vice-Doyen")) frm.add_custom_button(__("Valider (décanat)"), () => groupee(frm, "valider"), __("Étapes"));
		if (a("Comptable")) frm.add_custom_button(__("Viser (bon pour paiement)"), () => groupee(frm, "viser"), __("Étapes"));
		frm.add_custom_button(__("État de paiement (PDF)"), () =>
			window.open(`/api/method/${API_PV}etat_de_paiement?lot=${encodeURIComponent(frm.doc.name)}`));
		frappe.xcall(API_PV + "synthese_lot", { lot: frm.doc.name }).then((s) => champ.$wrapper.html(synthese_lot(s)));
	},
});

function groupee(frm, action) {
	frappe.xcall(API_PV + "action_groupee", { lot: frm.doc.name, action }).then((r) => {
		const refus = (r.refus || []).map((x) => `<li><b>${frappe.utils.escape_html(x.nom || x.etat)}</b> : ${frappe.utils.escape_html(x.message)}</li>`).join("");
		frappe.msgprint({ title: __("Étape appliquée"), indicator: refus ? "orange" : "green",
			message: __("{0} état(s) traité(s).", [r.faits.length]) + (refus ? `<br>${__("Non traités (à reprendre un par un)")} :<ul>${refus}</ul>` : "") });
		frm.reload_doc();
	});
}

function synthese_lot(s) {
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
	const argent = (v) => `${Math.round(Number(v) || 0).toLocaleString("fr-FR")} ${SYMBOLES_PV[s.devise] || s.devise || ""}`;
	const couleur = { "Brouillon": "gray", "Vérification pédagogique": "orange", "Validation du décanat": "orange",
		"Visa financier": "blue", "Bon pour paiement": "blue", "Payé partiellement": "yellow", "Payé": "green", "Annulé": "red" };
	const lignes = (s.etats || []).map((e) => `<tr>
		<td><a href="/app/etat-vacation/${encodeURIComponent(e.name)}">${esc(e.nom_enseignant || e.teacher)}</a>
			${e.depassement ? `<div class="pv-alerte">${__("Dépasse la convention")}</div>` : ""}
			${e.sans_convention ? `<div class="pv-alerte">${__("Sans convention signée")}</div>` : ""}
			${e.reclamation_statut === "Ouverte" ? `<div class="pv-alerte">${__("Réclamation ouverte")}</div>` : ""}</td>
		<td><span class="indicator-pill ${couleur[e.statut] || "gray"}">${esc(__(e.statut))}</span></td>
		<td class="n">${(Number(e.heures) || 0).toLocaleString("fr-FR")}</td><td class="n">${argent(e.brut)}</td>
		<td class="n">${argent(e.net_a_payer)}</td><td class="n">${argent(e.verse)}</td><td class="n">${argent(e.reste)}</td></tr>`).join("");
	return `<style>
		.pv table { width: 100%; border-collapse: collapse; border: 1px solid var(--border-color); font-size: 13px; }
		.pv th { text-align: left; color: var(--text-muted); padding: 8px 10px; background: var(--subtle-fg); }
		.pv td { padding: 8px 10px; border-top: 1px solid var(--border-color); vertical-align: top; }
		.pv .n { text-align: right; font-variant-numeric: tabular-nums; }
		.pv-alerte { color: var(--red-600, #b42318); font-size: 12px; }
	</style><div class="pv">${lignes ? `<table><thead><tr><th>${__("Enseignant")}</th><th>${__("Étape")}</th>
		<th class="n">${__("Heures")}</th><th class="n">${__("Brut")}</th><th class="n">${__("Net à payer")}</th>
		<th class="n">${__("Versé")}</th><th class="n">${__("Reste")}</th></tr></thead><tbody>${lignes}</tbody></table>`
		: `<div class="text-muted">${__("Aucun état : cliquez sur « Générer / compléter les états ».")}</div>`}</div>`;
}
