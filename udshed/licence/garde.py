# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Lecture seule après la grâce : toute écriture dans une table d'Udshed est refusée.

Le contrôle est posé au plus bas niveau, sur la connexion à la base de la requête ou de la tâche
(`before_request`, `before_job`) : formulaire, écran, import, API ou tâche planifiée, tout passe par
là. Restent possibles : la connexion, les tables de Frappe (sessions, journaux, notifications) et les
réglages uniques (dont l'écran « Licence Udshed »), qui vivent dans `tabSingles`.
"""

import re

import frappe

from udshed.licence import LectureSeule, etat, lecture_seule

ECRITURES = frozenset(("insert", "update", "delete", "replace"))
_CIBLE = re.compile(
	r"^\s*(?:insert\s+(?:ignore\s+)?into|replace\s+into|update(?:\s+ignore)?|delete\s+from)\s+"
	r"(?:[`\"](tab[^`\"]+)[`\"]|(tab[^\s(]+))",
	re.IGNORECASE,
)
CLE_TABLES = "udshed:licence:tables"


def tables_udshed():
	"""Noms des tables (« tabStudent »…) des DocTypes non uniques d'Udshed."""
	tables = frappe.cache.get_value(CLE_TABLES)
	if tables is None:
		modules = frappe.get_all("Module Def", filters={"app_name": "udshed"}, pluck="name")
		tables = {"tab" + d for d in frappe.get_all(
			"DocType", filters={"module": ("in", modules), "issingle": 0, "is_virtual": 0}, pluck="name")}
		frappe.cache.set_value(CLE_TABLES, tables, expires_in_sec=86400)
	return tables


def table_cible(requete):
	m = _CIBLE.match(requete)
	return (m.group(1) or m.group(2)) if m else None


def poser(db=None):
	"""Installe la garde sur la connexion `db` (par défaut celle de la requête)."""
	db = db or frappe.db
	if getattr(db, "_udshed_garde", None):
		return
	origine = db.check_transaction_status
	tables = tables_udshed()

	def garde(requete, type_requete=None):
		if not frappe.flags.udshed_ecriture_autorisee:
			type_requete = type_requete or (requete.split(None, 1) or [""])[0].lower()
			if type_requete in ECRITURES:
				table = table_cible(requete)
				if table and table in tables:
					frappe.throw(etat().message, LectureSeule, title="Udshed en lecture seule")
		return origine(requete, type_requete)

	db.check_transaction_status = garde
	db._udshed_garde = origine


def retirer(db=None):
	db = db or frappe.db
	origine = getattr(db, "_udshed_garde", None)
	if origine:
		db.check_transaction_status = origine
		db._udshed_garde = None


def _concernee():
	if frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_patch:
		return False
	if frappe.flags.in_test and not frappe.flags.udshed_tester_garde:
		return False
	try:
		return lecture_seule()
	except Exception:
		# La licence ne doit jamais empêcher une page de s'ouvrir (table absente avant migration…).
		frappe.log_error(title="udshed: état de la licence")
		return False


def avant_requete():
	if getattr(frappe.local, "db", None) and _concernee():
		poser()


def avant_tache(*args, **kwargs):
	if getattr(frappe.local, "db", None) and _concernee():
		poser()
