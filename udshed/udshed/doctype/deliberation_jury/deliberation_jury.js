// Délibération du jury : barème paramétrable, simulation (sans effet, même avant d'enregistrer),
// application réelle et annulation.
frappe.ui.form.on("Deliberation Jury", {
	setup(frm) {
		frm.set_query("niveau", () => ({
			filters: frm.doc.filiere ? { parent: frm.doc.filiere, parenttype: "Field of study" } : {},
		}));
		// Groupe de classes : filières de la faculté choisie.
		frm.set_query("filieres_groupe", () => ({ filters: frm.doc.faculte ? { faculte: frm.doc.faculte } : {} }));
	},

	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Simuler sur la classe"), () => simuler(frm));
		if (frm.doc.statut !== "Appliquée") {
			frm.add_custom_button(__("Appliquer la délibération"), () => {
				if (frm.is_dirty()) {
					frappe.msgprint(__("Enregistrez d'abord la délibération : seule la version enregistrée est appliquée."));
					return;
				}
				frappe.confirm(
					__("Appliquer réellement la délibération ? Les unités (y compris les dettes du niveau précédent) et la progression des étudiants de la classe seront recalculées. Vous pourrez annuler l'application."),
					() => frm.call("appliquer").then((r) => {
						frappe.msgprint((r.message || {}).bilan || __("Délibération appliquée."));
						frm.reload_doc();
					})
				);
			}).addClass("btn-primary");
		} else {
			frm.add_custom_button(__("Annuler l'application"), () => {
				frappe.confirm(__("Annuler l'application ? Les validations accordées par le jury seront retirées."), () =>
					frm.call("annuler_application").then(() => frm.reload_doc())
				);
			});
			frm.dashboard.set_headline(__("Délibération appliquée le {0}.", [frappe.datetime.str_to_user(frm.doc.appliquee_le)]));
		}
	},
});

function simuler(frm) {
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));
	const liste = (l) => (l && l.length ? l.map(esc).join("<br>") : "<span class='text-muted'>—</span>");
	const couleur = (d) => (d === "Admis" ? "green" : d === "Ajourné" ? "red" : "gray");
	// La simulation porte sur le formulaire tel qu'il est affiché (modifications non enregistrées comprises).
	frm.call({ method: "simuler", doc: frm.doc, freeze: true, freeze_message: __("Simulation sur la classe…") }).then((r) => {
		const res = r.message || {};
		const s = res.stats || {};
		const lignes = (res.etudiants || []).map((e) => {
			const unites = (e.unites_repechees || [])
				.map((u) => `${esc(u.intitule)} <span class="text-muted">(${esc(u.niveau)}, ${esc(u.note_20)}/20)</span><br><small class="text-muted">${esc(u.motif)}</small>`)
				.join("<br>");
			const change = e.decision_avant !== e.decision;
			return `<tr${change ? " style='background:var(--green-50,#eef6f0)'" : ""}>
				<td><b>${esc(e.nom)}</b><div class="small text-muted">${esc(e.student)} · ${esc(e.classe)}</div></td>
				<td class="small">${liste(e.ue_classe)}</td><td class="small">${liste(e.ue_precedent)}</td>
				<td class="small">${e.cas ? esc(e.cas) : "<span class='text-muted'>Aucun cas</span>"}
					${(e.non_retenues || []).length ? `<div class="text-muted">${__("Sous le seuil")} : ${e.non_retenues.map(esc).join(", ")}</div>` : ""}</td>
				<td class="small">${unites || "<span class='text-muted'>—</span>"}</td>
				<td><span class="indicator-pill ${couleur(e.decision_avant)}">${esc(e.decision_avant || "—")}</span></td>
				<td><span class="indicator-pill ${couleur(e.decision)}">${esc(e.decision || "—")}</span>
					<div class="small text-muted">${esc(e.motif)}</div></td>
				<td>${esc(e.credits)}</td></tr>`;
		}).join("");
		frappe.msgprint({
			title: __("Simulation de la délibération — aucune donnée modifiée"),
			wide: true,
			message: `<div class="alert alert-info small">
					${__("{0} classe(s) · {1} étudiant(s) · admis avant jury : {2} · admis après jury : {3} · {4} UE validée(s) par le jury pour {5} étudiant(s). Passage vers : {6}.",
						[s.classes || 0, s.etudiants || 0, s.admis_avant || 0, s.admis_apres || 0, s.unites_jury || 0, s.etudiants_repeches || 0, esc(res.niveau_suivant || "—")])}
					${(res.classes || []).length > 1 ? `<div class="text-muted">${__("Classes")} : ${res.classes.map(esc).join(" ; ")}</div>` : ""}
				</div>
				<div class="table-responsive" style="max-height:65vh;overflow:auto"><table class="table table-bordered table-sm">
				<thead><tr><th>${__("Étudiant")}</th><th>${__("UE non validées (classe)")}</th><th>${__("UE non validées (niveau précédent)")}</th>
				<th>${__("Cas du barème")}</th><th>${__("UE validées par le jury")}</th><th>${__("Avant jury")}</th>
				<th>${__("Après jury")}</th><th>${__("Crédits")}</th></tr></thead>
				<tbody>${lignes || `<tr><td colspan="8">${__("Aucun étudiant inscrit dans cette classe.")}</td></tr>`}</tbody></table></div>
				<p class="small text-muted">${__("Lignes en vert : la décision de passage change grâce au jury. Pour rendre ces décisions effectives : enregistrer puis « Appliquer la délibération ».")}</p>`,
		});
	});
}
