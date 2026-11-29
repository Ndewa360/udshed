# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Acquis antérieurs d'un étudiant (voir udshed/utils/acquis_anterieurs.py)."""

from frappe.model.document import Document


class AcquisAnterieur(Document):
	def validate(self):
		from udshed.utils.acquis_anterieurs import valider_document

		valider_document(self)
