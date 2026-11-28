// Liste des équivalences : assistant « UE à faire correspondre » (UE de l'année précédente sans UE
// pour les reprendre dans la nouvelle grille ; les dettes y resteraient bloquées).
frappe.listview_settings["Equivalence UE"] = {
	onload(listview) {
		listview.page.add_inner_button(__("UE à faire correspondre"), () => assistant(listview));
	},
};

function assistant(listview) {
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
	const annee = (window.Udshed && Udshed.Session && Udshed.Session.annee()) || frappe.defaults.get_user_default("academic_year");
	const d = new frappe.ui.Dialog({
		title: __("UE à faire correspondre"),
		size: "large",
		fields: [
			{ fieldtype: "Link", fieldname: "filiere", label: __("Filière"), options: "Field of study", reqd: 1,
			  change: () => charger() },
			{ fieldtype: "Column Break" },
			{ fieldtype: "Link", fieldname: "annee_cible", label: __("Nouvelle grille (année)"), options: "Academic Year",
			  default: annee, reqd: 1, change: () => charger() },
			{ fieldtype: "Section Break" },
			{ fieldtype: "HTML", fieldname: "liste" },
		],
	});
	function charger() {
		const v = d.get_values(true);
		if (!v.filiere || !v.annee_cible) return;
		frappe.xcall("udshed.api.equivalences.ues_a_faire_correspondre", v).then((r) => {
			if (!r.ues.length) {
				d.fields_dict.liste.$wrapper.html(`<div class="alert alert-success">${__("Toutes les UE de {0} ont une UE qui les reprend en {1}.", [esc(r.annee_source), esc(r.annee_cible)])}</div>`);
				return;
			}
			const options = r.nouvelles.map((n) => `<option value="${esc(n.ue)}">${esc(n.code)} — ${esc(n.intitule)}</option>`).join("");
			d.fields_dict.liste.$wrapper.html(`<p class="text-muted small">${__("UE de la grille {0} sans UE de même code ni remplacement déclaré dans la grille {1}. Choisissez l'UE qui la remplace.", [esc(r.annee_source), esc(r.annee_cible)])}</p>
				<table class="table table-sm table-bordered"><thead><tr><th>${__("Ancienne UE")}</th><th>${__("Étudiants en dette")}</th><th>${__("Remplacée par")}</th><th></th></tr></thead><tbody>
				${r.ues.map((u) => `<tr data-ue="${esc(u.ue)}"><td><b>${esc(u.code)}</b> ${esc(u.intitule)}</td><td>${u.etudiants_en_dette}</td>
					<td><select class="form-control input-sm"><option value="">—</option>${options}</select></td>
					<td><button class="btn btn-xs btn-primary">${__("Enregistrer")}</button></td></tr>`).join("")}
				</tbody></table>`);
			d.fields_dict.liste.$wrapper.find("button").on("click", function () {
				const $tr = $(this).closest("tr");
				const nouvelle = $tr.find("select").val();
				if (!nouvelle) return frappe.show_alert({ message: __("Choisissez l'UE de remplacement."), indicator: "orange" });
				frappe.xcall("udshed.api.equivalences.declarer", { filiere: v.filiere, ancienne_ue: $tr.data("ue"), nouvelle_ue: nouvelle })
					.then(() => { frappe.show_alert({ message: __("Correspondance enregistrée."), indicator: "green" }); charger(); listview.refresh(); });
			});
		});
	}
	d.show();
}
