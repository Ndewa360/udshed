// État de vacation : étapes du circuit (vérification, décanat, visa, versements), réclamation, documents.
const API_EV = "udshed.utils.paiement_vacations.";
const ETAPES_EV = ["Brouillon", "Vérification pédagogique", "Validation du décanat", "Visa financier", "Bon pour paiement",
	"Payé partiellement", "Payé"];

frappe.ui.form.on("Etat Vacation", {
	refresh(frm) {
		frm.get_field("synthese").$wrapper.html(frise_ev(frm.doc));
		if (frm.is_new()) return;
		const roles = frappe.user_roles;
		const a = (r) => roles.includes(r) || roles.includes("System Manager");
		const appel = (methode, args, message) => frappe.xcall(API_EV + methode, { etat: frm.doc.name, ...(args || {}) })
			.then(() => { if (message) frappe.show_alert({ message, indicator: "green" }); frm.reload_doc(); });
		const motif = (titre, methode, libelle) => frappe.prompt([{ fieldname: "motif", fieldtype: "Small Text", label: libelle || __("Motif"), reqd: 1 }],
			(v) => appel(methode, { motif: v.motif }), titre);
		const s = frm.doc.statut;
		frm.disable_save();
		if (s === "Brouillon" && a("Responsable des partenariats")) {
			frm.enable_save();
			frm.add_custom_button(__("Soumettre"), () => appel("soumettre", null, __("État soumis."))).addClass("btn-primary");
			frm.add_custom_button(__("Recalculer"), () => appel("recalculer", null, __("État recalculé.")));
		}
		if (s === "Vérification pédagogique" && (frm.doc.verifications || []).some((v) => !v.confirme && (v.coordonnateur === frappe.session.user || roles.includes("System Manager")))) {
			frm.add_custom_button(__("Confirmer les heures"), () => appel("confirmer_heures", null, __("Heures confirmées."))).addClass("btn-primary");
			frm.add_custom_button(__("Rejeter"), () => motif(__("Rejeter l'état"), "rejeter"));
		}
		if (s === "Validation du décanat" && (a("Doyen") || a("Vice-Doyen"))) {
			frm.add_custom_button(__("Valider"), () => {
				if (frm.doc.depassement) {
					frappe.prompt([{ fieldname: "motif_derogation", fieldtype: "Small Text", reqd: 1,
						label: __("Dérogation : {0} h payées pour {1} h convenues. Motif", [frm.doc.heures_cumulees, frm.doc.heures_convention]) }],
						(v) => appel("valider", v, __("État validé.")), __("Valider avec dérogation"));
				} else appel("valider", null, __("État validé."));
			}).addClass("btn-primary");
			frm.add_custom_button(__("Rejeter"), () => motif(__("Rejeter l'état"), "rejeter"));
		}
		if (s === "Visa financier" && a("Comptable")) {
			frm.add_custom_button(__("Viser : bon pour paiement"), () => appel("viser", null, __("Bon pour paiement."))).addClass("btn-primary");
			frm.add_custom_button(__("Rejeter"), () => motif(__("Rejeter l'état"), "rejeter"));
		}
		if (["Bon pour paiement", "Payé partiellement"].includes(s) && a("Comptable")) {
			frappe.xcall("frappe.client.get_list", { doctype: "Moyen Paiement", fields: ["moyen"], filters: { actif: 1 }, limit_page_length: 50 })
				.catch(() => []).then((moyens) => {
					frm.add_custom_button(__("Enregistrer un versement"), () => frappe.prompt([
						{ fieldname: "montant", fieldtype: "Currency", label: __("Montant versé"), reqd: 1, default: frm.doc.reste },
						{ fieldname: "date", fieldtype: "Date", label: __("Date"), reqd: 1, default: frappe.datetime.get_today() },
						{ fieldname: "moyen", fieldtype: "Select", label: __("Moyen de paiement"),
						  options: [""].concat([...new Set((moyens || []).map((m) => m.moyen))]).concat(["Virement", "Chèque", "Espèces"]) },
						{ fieldname: "reference", fieldtype: "Data", label: __("Référence (virement, chèque…)") },
					], (v) => appel("verser", v, __("Versement enregistré.")), __("Versement"))).addClass("btn-primary");
				});
		}
		if (frm.doc.reclamation_statut === "Ouverte" && a("Responsable des partenariats")) {
			frm.add_custom_button(__("Répondre à la réclamation"), () => frappe.prompt([
				{ fieldname: "html", fieldtype: "HTML", options: `<p><b>${__("Réclamation")} :</b> ${frappe.utils.escape_html(frm.doc.reclamation || "")}</p>` },
				{ fieldname: "reponse", fieldtype: "Small Text", label: __("Réponse"), reqd: 1 },
			], (v) => appel("repondre_reclamation", { reponse: v.reponse }), __("Réclamation")));
		}
		if (!["Payé partiellement", "Payé", "Annulé"].includes(s) && !(frm.doc.versements || []).length && a("Responsable des partenariats")) {
			frm.add_custom_button(__("Annuler l'état"), () => motif(__("Annuler l'état"), "annuler"), __("Plus"));
		}
		const doc = (type) => open_url_post("/api/method/udshed.api.documents_enseignant.telecharger",
			{ type_acte: type, etat: frm.doc.name, format: "pdf" }, true);
		frm.add_custom_button(__("Fiche de règlement"), () => doc("Fiche de règlement des vacations"), __("Documents"));
		if (Number(frm.doc.verse) > 0) frm.add_custom_button(__("Attestation de paiement"), () => doc("Attestation de paiement des vacations"), __("Documents"));
	},
});

function frise_ev(d) {
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
	const i = ETAPES_EV.indexOf(d.statut);
	const pas = ETAPES_EV.map((e, k) => `<div class="ev-pas ${d.statut === "Annulé" ? "" : k < i ? "fait" : k === i ? "ici" : ""}">${esc(__(e))}</div>`).join("");
	const alertes = [];
	if (d.statut === "Annulé") alertes.push(__("État annulé : ses séances peuvent être réglées par un autre état."));
	if (d.depassement) alertes.push(__("Les heures payées dans l'année ({0} h) dépassent le volume de la convention ({1} h).", [d.heures_cumulees, d.heures_convention]));
	if (d.sans_convention) alertes.push(__("Aucune convention signée pour cette année."));
	if (d.reclamation_statut === "Ouverte") alertes.push(__("Réclamation de l'enseignant à traiter : {0}", [esc(d.reclamation)]));
	return `<style>
		.ev-frise { display: flex; gap: 4px; flex-wrap: wrap; margin-bottom: 10px; }
		.ev-pas { flex: 1; min-width: 110px; text-align: center; padding: 7px 6px; border-radius: 6px; font-size: 12px;
			background: var(--subtle-fg); color: var(--text-muted); }
		.ev-pas.fait { background: var(--green-50, #eef6f0); color: var(--green-700, #2f6b46); }
		.ev-pas.ici { background: var(--blue-100, #dbe7fb); color: var(--blue-800, #1f3c88); font-weight: 600; }
		.ev-alerte { color: var(--red-600, #b42318); font-size: 13px; margin-top: 4px; }
	</style><div class="ev-frise">${pas}</div>${alertes.map((a) => `<div class="ev-alerte">⚠ ${a}</div>`).join("")}`;
}
