"""Équivalences existantes : toutes étaient matière à matière (type « Matière »)."""

import frappe


def execute():
	if not frappe.db.has_column("Equivalence UE", "type_equivalence"):
		return
	frappe.db.sql("""
		UPDATE `tabEquivalence UE` SET type_equivalence = 'Matière'
		WHERE IFNULL(ancienne_matiere, '') != '' AND IFNULL(ancienne_ue, '') = ''
	""")
