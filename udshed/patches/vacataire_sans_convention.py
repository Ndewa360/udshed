"""Réglage « Autoriser l'affectation et la programmation d'un vacataire sans convention signée » (décoché par défaut).

Il remplace « Un vacataire doit avoir renouvelé son dossier de l'année avant de recevoir des cours » (coché par
défaut) : un établissement qui avait décoché l'ancien réglage garde le même comportement (nouveau réglage coché).
"""

import frappe

ANCIEN, NOUVEAU = "exiger_convention_vacataire", "autoriser_vacataire_sans_convention"


def execute():
	ancien = frappe.db.sql("select value from `tabSingles` where doctype = 'Udshed Setting' and field = %s", ANCIEN)
	deja = frappe.db.sql("select 1 from `tabSingles` where doctype = 'Udshed Setting' and field = %s", NOUVEAU)
	if not deja:
		autoriser = 1 if ancien and str(ancien[0][0]) in ("0", "") else 0
		frappe.db.set_single_value("Udshed Setting", NOUVEAU, autoriser)
	frappe.db.sql("delete from `tabSingles` where doctype = 'Udshed Setting' and field = %s", ANCIEN)
