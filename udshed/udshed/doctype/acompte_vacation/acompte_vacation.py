# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class AcompteVacation(Document):
	def validate(self):
		from udshed.utils import paiement_vacations

		paiement_vacations.valider_acompte(self)

	def after_insert(self):
		from udshed.utils import paiement_vacations

		paiement_vacations.acompte_cree(self)

	def on_trash(self):
		import frappe
		from frappe import _

		from udshed.utils import paiement_vacations

		if paiement_vacations.solde_acomptes(self.teacher, self.academic_year) < (self.montant or 0) - 0.005:
			frappe.throw(_("Cet acompte est déjà déduit d'un état de vacation : il ne peut plus être supprimé."))
