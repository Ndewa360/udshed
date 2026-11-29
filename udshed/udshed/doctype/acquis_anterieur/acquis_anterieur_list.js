// Liste des acquis antérieurs : le doyen / vice-doyen valide en une fois (ex. après l'import d'adoption).
frappe.listview_settings["Acquis Anterieur"] = {
	add_fields: ["statut", "type_admission"],
	get_indicator(doc) {
		const couleur = { "Proposé": "orange", "Validé": "green", "Rejeté": "red" }[doc.statut] || "gray";
		return [__(doc.statut), couleur, "statut,=," + doc.statut];
	},
	onload(listview) {
		const decideur = ["Doyen", "Vice-Doyen", "System Manager"].some(r => frappe.user_roles.includes(r));
		if (!decideur) return;
		listview.page.add_action_item(__("Valider la sélection"), () => {
			const noms = listview.get_checked_items().filter(d => d.statut === "Proposé").map(d => d.name);
			if (!noms.length) {
				frappe.msgprint(__("Cochez des acquis au statut « Proposé »."));
				return;
			}
			frappe.confirm(__("Valider {0} reconnaissance(s) d'acquis antérieurs ?", [noms.length]), () =>
				frappe.call({
					method: "udshed.utils.acquis_anterieurs.valider_selection",
					args: { names: noms }, freeze: true,
				}).then((r) => {
					const m = r.message || {};
					frappe.msgprint(__("{0} validée(s).", [m.valides || 0])
						+ ((m.erreurs || []).length ? "<br>" + m.erreurs.map(frappe.utils.escape_html).join("<br>") : ""));
					listview.refresh();
				}));
		});
	},
};
