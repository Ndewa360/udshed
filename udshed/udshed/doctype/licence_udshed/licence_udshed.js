// Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
// For license information, please see license.txt

// Écran de la licence : état, modules, échéance ; saisie et retrait de la clé.
(function () {
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
	const STATUTS = {
		valide: [__("Valide"), "green"],
		rappel: [__("Échéance proche"), "orange"],
		grace: [__("Délai de grâce"), "orange"],
		lecture_seule: [__("Lecture seule"), "red"],
	};
	const CAUSES = {
		absente: __("aucune clé"), invalide: __("clé non valide"), expiree: __("clé expirée"),
		revoquee: __("licence révoquée"),
	};
	const date_fr = (v) => v ? esc(frappe.datetime.str_to_user(v)) : "";

	function rendre(frm, d) {
		const [libelle, couleur] = STATUTS[d.statut] || [d.statut, "gray"];
		const ligne = (titre, valeur) => valeur ? `<tr><th style="width:35%">${esc(titre)}</th><td>${valeur}</td></tr>` : "";
		const modules = (d.modules_detail || []).map((m) => `<tr>
			<td>${esc(m.nom)}${m.prerequis.length ? `<div class="small text-muted">${__("Nécessite")} : ${esc(m.prerequis.join(", "))}</div>` : ""}</td>
			<td class="text-right"><span class="indicator-pill ${m.actif ? "green" : "gray"}">${m.actif ? __("Actif") : __("Non inclus")}</span></td>
		</tr>`).join("");
		const revocations = (d.revocations || []).map((r) => `<tr>
			<td>${esc(r.numero)}${r.numero === d.numero ? ` <span class="indicator-pill red">${__("installée ici")}</span>` : ""}</td>
			<td class="text-right">${date_fr(r.revoquee_le)}</td>
		</tr>`).join("");
		const html = `
			${d.message ? `<div class="alert alert-${d.statut === "lecture_seule" ? "danger" : "warning"}">${esc(d.message)}</div>` : ""}
			<table class="table table-bordered small">
				${ligne(__("État"), `<span class="indicator-pill ${couleur}">${esc(libelle)}</span>${d.cause ? ` <span class="text-muted">(${esc(CAUSES[d.cause] || d.cause)})</span>` : ""}`)}
				${ligne(__("Client"), esc(d.client))}
				${ligne(__("Type"), esc(d.type === "developpement" ? __("Développement (sites locaux seulement)") : d.type === "production" ? __("Production") : ""))}
				${ligne(__("Numéro"), esc(d.numero))}
				${ligne(__("Révoquée le"), d.cause === "revoquee" ? `<span class="text-danger">${date_fr(d.revoquee_le)}</span>` : "")}
				${ligne(__("Domaines"), esc((d.domaines || []).join(", ")))}
				${ligne(__("Échéance"), d.echeance ? esc(frappe.datetime.str_to_user(d.echeance)) : (d.client ? __("Illimitée") : ""))}
				${ligne(__("Lecture seule à partir du"), d.statut !== "valide" && d.fin_grace ? esc(frappe.datetime.str_to_user(d.fin_grace)) : "")}
				${ligne(__("Centre de licences"), d.centre ? esc(d.centre) : `<span class="text-muted">${__("aucun : la clé se renouvelle à la main")}</span>`)}
			</table>
			<h6 class="mt-4">${__("Modules")}</h6>
			<table class="table table-bordered small">
				<tr><td>${__("Socle académique")}</td><td class="text-right"><span class="indicator-pill green">${__("Toujours actif")}</span></td></tr>
				${modules}
			</table>
			${revocations ? `<h6 class="mt-4">${__("Licences révoquées par le centre")}</h6>
			<p class="small text-muted">${__("Ces licences ne peuvent plus être installées sur ce site : seule une nouvelle licence le rétablit.")}</p>
			<table class="table table-bordered small">
				<tr><th>${__("Numéro")}</th><th class="text-right">${__("Révoquée le")}</th></tr>
				${revocations}
			</table>` : ""}`;
		frm.get_field("apercu").$wrapper.html(html);
	}

	function charger(frm) {
		frappe.call("udshed.licence.api.detail").then((r) => {
			frm.udshed_licence = r.message || {};
			rendre(frm, frm.udshed_licence);
		});
	}

	function regler_centre(frm) {
		const d = new frappe.ui.Dialog({
			title: __("Centre de licences"),
			fields: [{ fieldname: "url", fieldtype: "Data", label: __("Adresse"),
				default: (frm.udshed_licence || {}).centre || "",
				description: __("Adresse du site d'administration d'Udshed (https://…). Chaque nuit, ce site y vérifie s'il existe une licence plus récente. Laissez vide pour un site hors ligne.") }],
			primary_action_label: __("Enregistrer"),
			primary_action(v) {
				frappe.call({ method: "udshed.licence.livraison.definir_centre", args: { url: v.url || "" } })
					.then(() => { d.hide(); charger(frm); });
			},
		});
		d.show();
	}

	function actualiser(frm) {
		frappe.call({ method: "udshed.licence.livraison.actualiser_maintenant", freeze: true }).then((r) => {
			const motif = (r.message || {}).motif;
			if (motif === "licence révoquée") {
				frappe.msgprint({ title: __("Licence révoquée"), indicator: "red",
					message: __("Le centre de licences a révoqué la licence de ce site. Udshed passe en délai de grâce, puis en lecture seule : saisissez une nouvelle clé valide.") });
				charger(frm);
			} else if (motif === "installée") {
				frappe.show_alert({ message: __("Nouvelle licence installée."), indicator: "green" });
				setTimeout(() => window.location.reload(), 1200);
			} else {
				frappe.show_alert({ message: __("Aucune licence plus récente ({0}).", [motif]), indicator: "blue" });
				charger(frm);
			}
		});
	}

	function saisir(frm) {
		const d = new frappe.ui.Dialog({
			title: __("Saisir une clé de licence"),
			fields: [{ fieldname: "cle", fieldtype: "Small Text", label: __("Clé"), reqd: 1,
				description: __("Collez la clé reçue (elle commence par UDSHED1.). Un avis de révocation transmis par Udshed (UDSHEDREV1.) se saisit ici aussi.") }],
			primary_action_label: __("Vérifier et installer"),
			primary_action(v) {
				frappe.call({ method: "udshed.licence.api.installer", args: { cle: v.cle }, freeze: true })
					.then((r) => {
						d.hide();
						const m = r.message || {};
						rendre(frm, m);
						if (m.avis) {
							frappe.show_alert({ message: __("Avis de révocation enregistré ({0}).", [m.avis]), indicator: "red" });
							return;
						}
						frappe.show_alert({ message: __("Licence installée."), indicator: "green" });
						setTimeout(() => window.location.reload(), 1200);
					});
			},
		});
		d.show();
	}

	frappe.ui.form.on("Licence Udshed", {
		refresh(frm) {
			frm.disable_save();
			charger(frm);
			frm.add_custom_button(__("Saisir une clé"), () => saisir(frm)).addClass("btn-primary");
			frm.add_custom_button(__("Retirer la clé"), () => {
				frappe.confirm(__("Retirer la clé ? Le site passera en délai de grâce, puis en lecture seule."), () => {
					frappe.call({ method: "udshed.licence.api.retirer", freeze: true })
						.then((r) => rendre(frm, r.message || {}));
				});
			});
			frm.add_custom_button(__("Centre de licences"), () => regler_centre(frm));
			frm.add_custom_button(__("Rechercher une mise à jour"), () => actualiser(frm));
		},
	});
})();
