# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class DemandeMoratoire(Document):
	def validate(self):
		from udshed.utils import moratoire

		moratoire.valider(self)
