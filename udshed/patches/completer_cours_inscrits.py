"""Inscriptions de l'année en cours (et suivantes) mises en conformité avec la règle unique des matières
(udshed/utils/grille_inscription.py) : dettes oubliées par la réinscription de la scolarité ou l'import, et
matières ajoutées à la grille d'une classe après les inscriptions. On AJOUTE seulement, rien n'est retiré.
"""

import frappe


def execute():
	from udshed.utils import grille_inscription

	annee = frappe.db.get_single_value("Udshed Setting", "current_year")
	if not annee:
		return
	bilan = {"inscriptions": 0, "lignes": 0}
	for a in frappe.get_all("Academic Year", filters={"name": [">=", annee]}, pluck="name"):
		b = grille_inscription.completer_inscriptions(a)
		bilan["inscriptions"] += b["inscriptions"]
		bilan["lignes"] += b["lignes"]
	if bilan["lignes"]:
		print(f"Matières des inscriptions complétées : {bilan['lignes']} ligne(s) sur {bilan['inscriptions']} inscription(s).")
