# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Cours liés : mêmes enseignants partout. Les groupes existants reçoivent la réunion des enseignants de leurs
matières (personne n'est retiré) ; ils se corrigent ensuite sur n'importe quelle matière du groupe."""

import frappe

from udshed.utils import liaisons


def execute():
	if not frappe.db.has_column("Teaching Unit", liaisons.CHAMP_COURS):
		return
	groupes = frappe.db.sql_list(
		f"""SELECT DISTINCT `{liaisons.CHAMP_COURS}` FROM `tabTeaching Unit`
		    WHERE IFNULL(`{liaisons.CHAMP_COURS}`, '') != ''""")
	for groupe in groupes:
		try:
			liaisons.harmoniser_enseignants(groupe)
		except frappe.ValidationError:
			# Ex. vacataire sans dossier renouvelé : le groupe reste tel quel, à corriger dans la grille.
			frappe.db.rollback()
			frappe.log_error(title=f"Enseignants des cours liés non harmonisés ({groupe})")
		else:
			frappe.db.commit()
