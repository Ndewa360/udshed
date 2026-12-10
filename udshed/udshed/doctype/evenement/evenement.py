# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class Evenement(Document):
	def validate(self):
		if self.date_fin and self.date_fin < self.date_debut:
			frappe.throw(_("La date de fin ne peut pas être avant la date de début."))
		if self.niveau and not self.filiere:
			frappe.throw(_("Choisissez d'abord une filière pour restreindre à un niveau."))
