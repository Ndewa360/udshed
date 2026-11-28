# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Correspondance entre deux grilles d'années différentes (voir udshed/utils/acquis.py).

- UE : l'UE de l'ancienne grille est remplacée par une UE de la nouvelle. L'étudiant en dette sur
  l'ancienne UE refait TOUTES les matières de la nouvelle (dans sa classe d'origine) ; valider la
  nouvelle UE solde l'ancienne.
- Matière : une matière de l'ancienne grille correspond à une matière de la nouvelle.
"""

import frappe
from frappe import _
from frappe.model.document import Document

TYPE_UE, TYPE_MATIERE = "UE", "Matière"


def _debut(annee):
	try:
		return int(str(annee).split("-")[0])
	except (TypeError, ValueError):
		return 0


def _filieres_ue(ue):
	return set(frappe.get_all("Course Field of study level item",
							  filters={"parent": ["in", frappe.get_all("Teaching Unit", {"unite_de_valeur": ue},
																		  pluck="name") or ["∅"]],
									   "parenttype": "Teaching Unit"}, pluck="filiere"))


class EquivalenceUE(Document):
	def validate(self):
		# Type déduit des champs remplis quand il n'est pas cohérent (import, API).
		if self.ancienne_matiere and not self.ancienne_ue:
			self.type_equivalence = TYPE_MATIERE
		if (self.type_equivalence or TYPE_UE) == TYPE_UE:
			self.type_equivalence = TYPE_UE
			self.ancienne_matiere = self.nouvelle_matiere = None
			if not (self.ancienne_ue and self.nouvelle_ue):
				frappe.throw(_("Choisissez l'UE de l'ancienne grille et celle qui la remplace."))
			if self.ancienne_ue == self.nouvelle_ue:
				frappe.throw(_("Une UE ne peut pas se remplacer elle-même."))
			self.annee_source = frappe.db.get_value("Teaching Unit Value", self.ancienne_ue, "academic_year")
			self.annee_cible = frappe.db.get_value("Teaching Unit Value", self.nouvelle_ue, "academic_year")
			for ue in (self.ancienne_ue, self.nouvelle_ue):
				filieres = _filieres_ue(ue)
				if filieres and self.filiere not in filieres:
					frappe.throw(_("L'UE {0} n'a aucun cours dans la filière {1}.").format(
						frappe.db.get_value("Teaching Unit Value", ue, "code") or ue, self.filiere))
			doublon = frappe.db.get_value("Equivalence UE", {"ancienne_ue": self.ancienne_ue, "annee_cible": self.annee_cible,
															 "filiere": self.filiere, "name": ["!=", self.name or ""]}, "name")
			if doublon:
				frappe.throw(_("Cette UE a déjà une UE de remplacement en {0} ({1}).").format(self.annee_cible, doublon))
		else:
			self.ancienne_ue = self.nouvelle_ue = None
			if not (self.ancienne_matiere and self.nouvelle_matiere):
				frappe.throw(_("Choisissez la matière de l'ancienne grille et sa correspondante."))
			self.annee_source = frappe.db.get_value("Teaching Unit", self.ancienne_matiere, "academic_year")
			self.annee_cible = frappe.db.get_value("Teaching Unit", self.nouvelle_matiere, "academic_year")
		if _debut(self.annee_cible) <= _debut(self.annee_source):
			frappe.throw(_("La nouvelle grille ({0}) doit être postérieure à l'ancienne ({1}).").format(
				self.annee_cible, self.annee_source))
