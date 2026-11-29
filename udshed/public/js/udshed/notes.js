// Validation des notes d'une session : aperçu des notes non saisies avant de confirmer.
// Udshed.Notes.valider(session, onDone) — utilisé par le formulaire Session Examen et la page de saisie.
(function () {
	if (typeof frappe === "undefined") return;
	window.Udshed = window.Udshed || {};
	const API = "udshed.api.saisie_notes.";
	const esc = (v) => frappe.utils.escape_html(v === null || v === undefined ? "" : String(v));

	Udshed.Notes = {
		valider(session, onDone) {
			frappe.xcall(API + "apercu_validation", { session }).then((a) => {
				const manquantes = a.manquantes || [];
				const total = manquantes.reduce((s, m) => s + m.manquantes, 0);
				const liste = manquantes.map((m) => `<li>${esc(m.intitule)} : ${m.manquantes}</li>`).join("");
				const message = total
					? `${__("{0} note(s) à valider, dont {1} non saisie(s) :", [a.a_valider, total])}<ul>${liste}</ul>
						${__("Valider quand même ? Les étudiants concernés garderont une note vide (absence).")}`
					: __("Valider les {0} note(s) de la session ? Elles seront ensuite publiables.", [a.a_valider]);
				frappe.confirm(message, () =>
					frappe.xcall(API + "valider_notes", { session, forcer: total ? 1 : 0 }).then((r) => {
						frappe.show_alert({ message: __("Notes validées ({0}).", [r.validated]), indicator: "green" });
						if (onDone) onDone(r);
					})
				);
			});
		},
	};
})();
