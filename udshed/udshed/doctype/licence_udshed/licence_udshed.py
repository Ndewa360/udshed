# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Écran de la licence (System Manager). La clé ne se saisit pas dans un champ : elle passe par
`udshed.licence.api.installer`, qui la vérifie avant de l'enregistrer chiffrée."""

import frappe
from frappe.model.document import Document

# Ne changent que par `udshed.licence` (set_single_value), jamais par l'enregistrement du formulaire.
CHAMPS_TECHNIQUES = ("cle_chiffree", "premiere_absence", "revocations", "centre_licences")


class LicenceUdshed(Document):
	def validate(self):
		if frappe.flags.in_install:
			return
		# Pour un DocType unique, is_new() reste vrai et get_doc_before_save() vide : on relit la base.
		for champ in CHAMPS_TECHNIQUES:
			self.set(champ, frappe.db.get_single_value(self.doctype, champ))
