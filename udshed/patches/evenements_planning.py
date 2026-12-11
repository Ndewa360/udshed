"""Événements : public et salles en tableaux, plage horaire, affichage sur le planning imprimé.

- l'ancienne filière / l'ancien niveau d'un événement deviennent une ligne de « Public concerné » ;
- les événements existants, jusque-là sans horaire, occupent la journée entière ;
- les modèles « Planning hebdomadaire » déjà créés stockent leur propre CSS : on ajoute la couleur
  des événements sans toucher au reste.
"""

import frappe

REGLES = """
.event.evenement { border-left-color: #a16207; background: #fefce8; }
.event.evenement .event-kind { background: #a16207; }
.legend .box.evenement { border-left-color: #a16207; }
"""


def execute():
	if frappe.db.has_column("Evenement", "filiere"):
		for ev in frappe.db.sql(
			"select name, filiere, niveau from `tabEvenement` where ifnull(filiere, '') != ''", as_dict=True
		):
			if frappe.db.exists("Evenement Public", {"parent": ev.name, "parenttype": "Evenement"}):
				continue
			frappe.get_doc({
				"doctype": "Evenement Public", "parent": ev.name, "parenttype": "Evenement", "parentfield": "publics",
				"idx": 1, "faculte": frappe.db.get_value("Field of study", ev.filiere, "faculte"),
				"filiere": ev.filiere, "niveau": ev.niveau or None,
			}).db_insert()
			frappe.db.set_value("Evenement", ev.name, "portee", "Classes choisies", update_modified=False)
	frappe.db.sql("update `tabEvenement` set portee = 'Tout l\\'établissement' where ifnull(portee, '') = ''")
	frappe.db.sql("update `tabEvenement` set journee_entiere = 1 where heure_debut is null and heure_fin is null")

	for modele in frappe.get_all("Modele Acte", filters={"type_acte": "Planning hebdomadaire"}, fields=["name", "css"]):
		css = modele.get("css") or ""
		if ".event.evenement" not in css:
			frappe.db.set_value("Modele Acte", modele["name"], "css", css.rstrip() + "\n" + REGLES, update_modified=False)
