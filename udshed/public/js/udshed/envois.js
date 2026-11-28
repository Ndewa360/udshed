// Diagnostic des e-mails (administrateur) : udshed/notifications/envois.py.
// Udshed.Envois.diagnostic() ouvre une fenêtre qui dit pourquoi un e-mail ne part pas
// et permet d'envoyer un message de test ou de relancer les e-mails en erreur.
(function () {
	if (typeof frappe === "undefined") return;
	window.Udshed = window.Udshed || {};
	const API = "udshed.notifications.envois.";
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));

	function rendu(e) {
		const ligne = (ok, texte) =>
			`<li style="margin:4px 0">${ok ? "✅" : "⚠️"} ${esc(texte)}</li>`;
		const erreurs = (e.dernieres_erreurs || [])
			.map((x) => `<li><span class="text-muted">${esc(frappe.datetime.str_to_user(x.creation))}</span> — ${esc((x.error || "").slice(0, 300))}</li>`)
			.join("");
		return `<ul style="list-style:none;padding-left:0;font-size:14px">
			${ligne(!!e.compte, e.compte ? __("Compte d'envoi par défaut : {0}", [e.compte.email_id || e.compte.name]) : __("Aucun compte d'envoi par défaut"))}
			${ligne(e.planificateur, e.planificateur ? __("Planificateur actif") : __("Planificateur désactivé"))}
			${ligne(!e.file_bloquee, __("E-mails bloqués dans la file (plus de 15 min) : {0}", [e.file_bloquee]))}
			${ligne(!e.erreurs, __("E-mails refusés par le serveur (7 jours) : {0}", [e.erreurs]))}
			${ligne(!e.echecs_journal, __("Notifications par e-mail en échec (7 jours) : {0}", [e.echecs_journal]))}
		</ul>
		${(e.problemes || []).length ? `<div class="alert alert-warning" style="font-size:13px">${e.problemes.map(esc).join("<br>")}</div>` : `<div class="alert alert-success" style="font-size:13px">${__("Rien n'empêche les e-mails de partir.")}</div>`}
		${erreurs ? `<div style="font-size:13px"><b>${__("Dernières erreurs du serveur d'envoi")}</b><ul>${erreurs}</ul></div>` : ""}
		${e.dernier_echec && e.dernier_echec.erreur ? `<div style="font-size:13px"><b>${__("Dernier échec tracé")}</b> : ${esc(e.dernier_echec.erreur)}</div>` : ""}`;
	}

	Udshed.Envois = {
		diagnostic() {
			const d = new frappe.ui.Dialog({
				title: __("Diagnostic des e-mails"),
				size: "large",
				fields: [
					{ fieldtype: "HTML", fieldname: "etat" },
					{ fieldtype: "Section Break", label: __("Envoyer un e-mail de test") },
					{ fieldtype: "Data", fieldname: "email", label: __("Adresse"), options: "Email", default: frappe.session.user_email },
					{ fieldtype: "HTML", fieldname: "resultat" },
				],
				primary_action_label: __("Envoyer le test"),
				primary_action: (v) => {
					d.fields_dict.resultat.$wrapper.html(`<div class="text-muted">${__("Envoi…")}</div>`);
					frappe.xcall(API + "tester", { email: v.email }).then((r) => {
						d.fields_dict.resultat.$wrapper.html(
							r.ok
								? `<div class="alert alert-success">${__("E-mail envoyé à {0}. Vérifiez la boîte de réception (et les indésirables).", [esc(r.email)])}</div>`
								: `<div class="alert alert-danger">${__("Le serveur d'envoi a refusé le message")} : ${esc(r.erreur)}</div>`
						);
					});
				},
				secondary_action_label: __("Relancer les e-mails en erreur"),
				secondary_action: () =>
					frappe.xcall(API + "relancer_file").then((r) => {
						frappe.show_alert({ message: __("{0} e-mail(s) remis en envoi", [r.relances]), indicator: "green" });
						charger();
					}),
			});
			const charger = () =>
				frappe.xcall(API + "diagnostic").then((e) => d.fields_dict.etat.$wrapper.html(rendu(e)));
			d.show();
			charger();
		},
	};
})();
