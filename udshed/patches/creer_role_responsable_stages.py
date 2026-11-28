"""Rôle « Responsable des stages » (stages, entreprises, conventions, périodes et fiches d'une classe).

Créé avant la synchronisation des DocTypes : leurs permissions y font référence.
"""

import frappe


def execute():
	if not frappe.db.exists("Role", "Responsable des stages"):
		frappe.get_doc({"doctype": "Role", "role_name": "Responsable des stages", "desk_access": 1}).insert(
			ignore_permissions=True)
