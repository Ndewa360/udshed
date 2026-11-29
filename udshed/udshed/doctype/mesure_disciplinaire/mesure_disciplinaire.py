# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class MesureDisciplinaire(Document):
	def validate(self):
		from udshed.utils import discipline

		discipline.valider_mesure(self)

	def after_insert(self):
		from udshed.utils import discipline

		discipline.appliquer_mesure(self)
