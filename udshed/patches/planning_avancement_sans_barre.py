"""Planning imprimé : plus de barre de progression, l'avancement « 26 / 24 h » est une pastille stylée par le
moteur de documents (.seance-avancement).

Les modèles « Planning hebdomadaire » stockent leur propre CSS : les règles de l'ancienne barre, devenues sans
effet, en sont retirées ligne à ligne ; les retouches faites dans l'éditeur sont conservées."""

import frappe

ANCIENNES_REGLES = (
	".event-progress {", ".progress-track {", ".progress-fill {", ".progress-fill.done {", ".progress-fill.over {",
	".progress-label {", ".progress-label.over {", ".progress-badge {", ".progress-badge.done {",
	".progress-badge.over {",
)


def execute():
	for nom, css in frappe.get_all("Modele Acte", filters={"type_acte": "Planning hebdomadaire"},
								   fields=["name", "css"], as_list=True):
		lignes = (css or "").split("\n")
		gardees = [l for l in lignes if not l.strip().startswith(ANCIENNES_REGLES)]
		if len(gardees) != len(lignes):
			frappe.db.set_value("Modele Acte", nom, "css", "\n".join(gardees), update_modified=False)
