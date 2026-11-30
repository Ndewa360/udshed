# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class TeachingUnitValue(Document):
	def validate(self):
		self._valider_code_par_annee()

	def _valider_code_par_annee(self):
		"""Une même année, deux UE ne partagent un code que si leurs intitulés diffèrent : ce sont alors les UE
		de classes différentes, liées (udshed/utils/liaisons.py). Même code et même intitulé = une seule UE commune.

		Le code peut être réutilisé d'une année sur l'autre (import de la grille de l'année suivante).
		"""
		if not (self.code and self.academic_year):
			return
		from udshed.utils.liaisons import norm

		filters = {"code": self.code, "academic_year": self.academic_year}
		if self.name:
			filters["name"] = ["!=", self.name]
		for autre in frappe.get_all("Teaching Unit Value", filters=filters, fields=["name", "intitule"]):
			if norm(autre.intitule) == norm(self.intitule):
				frappe.throw(
					_("L'UE {0} « {1} » existe déjà pour l'année académique {2}.").format(
						frappe.bold(self.code), self.intitule or "", frappe.bold(self.academic_year)
					)
				)
