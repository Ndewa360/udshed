# Copyright (c) 2026, Udshed and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class ColonneCC(Document):
	"""Colonne de contrôle continu d'une matière (CC1, CC2…) et son coefficient.

	Se règle depuis l'écran de saisie des notes (udshed.api.saisie_notes.definir_colonnes_cc).
	"""
