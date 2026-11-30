# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Espace enseignant : requêtes transférées par le doyen / vice-doyen et conseils de discipline dont il est membre.

L'enseignant n'a aucun accès aux listes générales des requêtes ni de la discipline : il ne voit ici que ce qui le
concerne (udshed/utils/acces.py). Sa réponse à une requête passe par udshed.api.requetes.repondre_enseignant.
"""

import frappe
from frappe import _

from udshed.utils.etablissement import nom_etudiant


def _moi():
	from udshed.utils.acces import teacher_de

	teacher = teacher_de()
	if not teacher:
		frappe.throw(_("Aucune fiche enseignant n'est liée à votre compte."), frappe.PermissionError)
	return teacher


@frappe.whitelist()
def mes_sollicitations():
	from udshed.api.requetes import ENSEIGNANT, STATUTS_FINAUX

	teacher = _moi()
	requetes = []
	for r in frappe.get_all("Requete Etudiant", filters={"enseignant": teacher},
							fields=["name", "type_requete", "objet", "statut", "destinataire", "teaching_unit", "student",
									"description", "reponse_enseignant", "repondu_enseignant_le", "creation",
									"academic_year", "correction_note"],
							order_by="creation desc"):
		requetes.append({**r, "etudiant": nom_etudiant(r.student),
						 "matiere": frappe.db.get_value("Teaching Unit", r.teaching_unit, "intitule_cours") if r.teaching_unit else "",
						 "a_repondre": r.destinataire == ENSEIGNANT and r.statut not in STATUTS_FINAUX})
	conseils = []
	noms = sorted(set(frappe.get_all("Membre Conseil Discipline", filters={"utilisateur": frappe.session.user,
																		  "parenttype": "Conseil Discipline"},
									 pluck="parent")))
	for c in frappe.get_all("Conseil Discipline", filters={"name": ["in", noms or [""]]},
							fields=["name", "objet", "date", "lieu", "statut", "president", "rapport"], order_by="date desc"):
		cas = frappe.get_all("Cas Disciplinaire", filters={"parent": c.name, "parenttype": "Conseil Discipline"},
							 fields=["nom", "student", "faits", "decision", "duree_jours", "observation"], order_by="idx")
		conseils.append({**c, "cas": cas})
	return {"requetes": requetes, "conseils": conseils}
