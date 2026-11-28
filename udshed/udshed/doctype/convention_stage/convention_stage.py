# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class ConventionStage(Document):
	def validate(self):
		from udshed.utils import stages

		stages.valider_convention(self)
