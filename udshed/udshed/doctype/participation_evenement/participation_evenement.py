# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class ParticipationEvenement(Document):
	def validate(self):
		existante = frappe.db.get_value(
			"Participation Evenement", {"evenement": self.evenement, "student": self.student, "name": ["!=", self.name or ""]}, "name"
		)
		if existante:
			frappe.throw(_("{0} a déjà une inscription à cet événement ({1}).").format(self.student, existante))
