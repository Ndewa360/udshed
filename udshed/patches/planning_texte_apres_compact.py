"""Planning imprimé : la ligne sous le tableau (« Coordonnateur du niveau : … ») perd sa marge basse de 18 mm,
qui la faisait passer seule sur une seconde page alors qu'il restait de la place sous le tableau.

Seule la règle d'origine est modifiée dans le style des modèles « Planning hebdomadaire » ; une règle retouchée
dans l'éditeur est conservée."""

import frappe

ANCIENNE = ".apres { text-align: right; padding-right: 12mm; padding-bottom: 18mm; font-weight: 700; }"
NOUVELLE = ".apres { text-align: right; padding-right: 12mm; font-weight: 700; }"


def execute():
	for nom, css in frappe.get_all("Modele Acte", filters={"type_acte": "Planning hebdomadaire"},
								   fields=["name", "css"], as_list=True):
		if ANCIENNE in (css or ""):
			frappe.db.set_value("Modele Acte", nom, "css", css.replace(ANCIENNE, NOUVELLE), update_modified=False)
