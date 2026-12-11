// Confirmation avant qu'un événement ne prenne la place de cours déjà programmés.
// Udshed.Evenements.confirmer(doc) → Promise : liste des séances à supprimer (vide si rien ne gêne),
// ou null si l'utilisateur renonce. Utilisé par le formulaire Evenement et la page « Événements ».
(function () {
	if (typeof frappe === "undefined") return;
	window.Udshed = window.Udshed || {};
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));

	function tableau(lignes) {
		const corps = lignes.map((s) => `<tr>
			<td>${esc(s.jour)}<div class="text-muted small">${esc(s.horaire)}</div></td>
			<td>${esc((s.classes || []).join(", "))}</td>
			<td><b>${esc(s.cours)}</b> <span class="text-muted">${esc(s.type)}</span>
				${s.enseignant ? `<div class="text-muted small">${esc(s.enseignant)}${s.motif === "enseignant" ? ` — ${__("intervient dans l'événement")}` : ""}</div>` : ""}</td>
			<td>${esc(s.salle)}${s.motif === "salle" ? `<div class="small text-muted">${__("salle demandée")}</div>` : ""}</td>
		</tr>`).join("");
		return `<div style="max-height:320px;overflow:auto"><table class="table table-bordered table-sm" style="margin:0">
			<thead><tr><th>${__("Date")}</th><th>${__("Classes")}</th><th>${__("Cours")}</th><th>${__("Salle")}</th></tr></thead>
			<tbody>${corps}</tbody></table></div>`;
	}

	function demander(titre, impact) {
		const n = impact.a_supprimer.length;
		return new Promise((resolve) => {
			let reponse = null;
			const d = new frappe.ui.Dialog({
				title: __("Cours déjà programmés sur cette plage"),
				size: "large",
				fields: [{ fieldtype: "HTML", fieldname: "recap" }],
				primary_action_label: __("Supprimer {0} séance(s) et enregistrer", [n]),
				primary_action() {
					reponse = impact.a_supprimer.map((s) => s.name);
					d.hide();
				},
				secondary_action_label: __("Ne pas enregistrer"),
				secondary_action() { d.hide(); },
			});
			d.fields_dict.recap.$wrapper.html(`
				<p>${__("L'événement « {0} » occupe un espace où {1} séance(s) sont déjà programmées, pour {2} classe(s).",
					[esc(titre || ""), n, impact.nb_classes])}</p>
				${tableau(impact.a_supprimer)}
				${impact.conservees.length ? `<p class="text-muted small" style="margin-top:10px">${
					__("{0} séance(s) déjà effectuée(s) sur cette plage sont conservées (heures et présences).",
						[impact.conservees.length])}</p>` : ""}
				<p style="margin-top:10px">${__("Si vous confirmez, ces séances sont supprimées du planning. Sinon, l'événement n'est pas enregistré.")}</p>`);
			d.get_primary_btn().removeClass("btn-primary").addClass("btn-danger");
			d.on_hide = () => resolve(reponse);
			d.show();
		});
	}

	Udshed.Evenements = {
		confirmer(doc) {
			return frappe.call({
				method: "udshed.api.evenements_gestion.impact",
				args: { doc: JSON.stringify(doc) },
				type: "POST",
			}).then((r) => {
				const impact = r.message || { a_supprimer: [] };
				return impact.a_supprimer.length ? demander(doc.titre, impact) : [];
			});
		},
	};
})();
