# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class PieceEnseignant(Document):
	def validate(self):
		from udshed.utils import dossier_enseignant

		dossier_enseignant.valider_piece(self)
