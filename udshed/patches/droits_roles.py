"""Matrice des droits par rôle (udshed/utils/acces.py) : reprise des données existantes.

1. Rôle Coordonateur : ajouté aux coordonnateurs désignés dans les fiches filières, retiré aux enseignants qui ne
   coordonnent plus aucun niveau.
2. Membres des conseils de discipline : reliés à leur fiche enseignant quand le nom correspond exactement
   (l'enseignant membre voit alors le conseil dans « Requêtes et conseils »).
"""

import frappe


def execute():
	frappe.reload_doc("udshed", "doctype", "membre_conseil_discipline")
	frappe.reload_doc("udshed", "doctype", "requete_etudiant")
	from udshed.utils.acces import synchroniser_coordonnateurs

	synchroniser_coordonnateurs()

	enseignants = {}
	for t in frappe.get_all("Teacher", fields=["name", "full_name", "first_name", "last_name", "user"]):
		for cle in {t.name, t.full_name, " ".join(x for x in [t.first_name, t.last_name] if x),
					" ".join(x for x in [t.last_name, t.first_name] if x)}:
			if cle:
				enseignants.setdefault(" ".join(cle.lower().split()), t)
	for m in frappe.get_all("Membre Conseil Discipline", filters={"teacher": ["is", "not set"]}, fields=["name", "nom"]):
		t = enseignants.get(" ".join((m.nom or "").lower().split()))
		if t:
			frappe.db.set_value("Membre Conseil Discipline", m.name, {"teacher": t.name, "utilisateur": t.user},
								update_modified=False)
	frappe.clear_cache()
