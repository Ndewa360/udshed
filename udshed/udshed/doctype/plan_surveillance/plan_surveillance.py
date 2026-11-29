# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class PlanSurveillance(Document):
	def validate(self):
		from udshed.utils import surveillance

		surveillance.valider_plan(self)
