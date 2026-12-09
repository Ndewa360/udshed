"""Couleur du type « Stage » dans le planning imprimé.

Le CSS par défaut des documents (documents_themes.PLANNING) colore désormais les cartes de
stage (`.event.stage`, pastille et légende). Les modèles déjà créés stockent leur propre CSS :
on ajoute les règles manquantes aux modèles « Planning hebdomadaire », sans toucher au reste.
"""

import frappe

REGLES = """
.event.stage { border-left-color: #be185d; }
.event.stage .event-kind { background: #be185d; }
.legend .box.stage { border-left-color: #be185d; }
"""


def execute():
	for modele in frappe.get_all(
		"Modele Acte",
		filters={"type_acte": "Planning hebdomadaire"},
		fields=["name", "css"],
	):
		css = modele.get("css") or ""
		if ".event.stage" in css:
			continue
		frappe.db.set_value(
			"Modele Acte", modele["name"], "css", css.rstrip() + "\n" + REGLES, update_modified=False
		)
