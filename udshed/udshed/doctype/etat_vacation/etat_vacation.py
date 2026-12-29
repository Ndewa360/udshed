# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class EtatVacation(Document):
	def validate(self):
		from udshed.utils import paiement_vacations

		paiement_vacations.valider_etat(self)

	def on_trash(self):
		if self.statut not in ("Brouillon", "Annulé") and not self.flags.ignore_permissions:
			frappe.throw(_("Seul un état au brouillon ou annulé peut être supprimé."))
