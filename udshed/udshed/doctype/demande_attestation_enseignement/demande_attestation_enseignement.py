# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class DemandeAttestationEnseignement(Document):
	def validate(self):
		from udshed.utils import attestations_enseignement

		attestations_enseignement.valider(self)
