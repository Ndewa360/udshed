# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Écran de la licence (System Manager). La clé ne se saisit pas dans un champ : elle passe par
`udshed.licence.api.installer`, qui la vérifie avant de l'enregistrer chiffrée."""

import frappe
from frappe.model.document import Document


class LicenceUdshed(Document):
	def validate(self):
		# Les champs techniques ne se modifient jamais depuis le formulaire.
		if not self.is_new() and not frappe.flags.in_install:
			avant = self.get_doc_before_save()
			if avant:
				self.cle_chiffree = avant.cle_chiffree
				self.premiere_absence = avant.premiere_absence
