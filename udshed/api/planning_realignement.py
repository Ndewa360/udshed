# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Séances hors du planning horaire de leur classe : diagnostic et réalignement
(règles : udshed/utils/realignement.py)."""

import json

import frappe
from frappe import _

from udshed.api import planning_permission
from udshed.utils import realignement

ROLES_GESTION = ("System Manager", "Planning Manager")


def _gestionnaire():
	return bool(set(ROLES_GESTION) & set(frappe.get_roles()))


def exiger_droit(niveau):
	"""Gestion des niveaux, ou droit de planifier cette classe."""
	if _gestionnaire():
		return
	info = frappe.db.get_value("Field of study Level", niveau, ["parent"], as_dict=True)
	if not info:
		frappe.throw(_("Niveau introuvable : {0}").format(niveau))
	faculte = frappe.db.get_value("Field of study", info.parent, "faculte")
	planning_permission.assert_can_plan(None, faculte, info.parent, niveau, require_filters=False)


def _niveaux_visibles():
	"""None = toutes les classes (gestionnaires) ; sinon les classes que l'utilisateur planifie."""
	if _gestionnaire():
		return None
	scope = planning_permission.get_scope()
	if not scope.get("can_plan"):
		frappe.throw(_("Accès refusé."), frappe.PermissionError)
	return [str(n) for n in scope.get("niveaux") or []]


@frappe.whitelist()
def diagnostic():
	"""Classes qui ont des séances hors de leur planning horaire."""
	return realignement.diagnostic(_niveaux_visibles())


@frappe.whitelist()
def analyser(niveau, academic_year=None):
	exiger_droit(niveau)
	return realignement.analyser(niveau, academic_year or None)


@frappe.whitelist(methods=["POST"])
def appliquer(niveau, correspondance, academic_year=None):
	exiger_droit(niveau)
	if isinstance(correspondance, str):
		correspondance = json.loads(correspondance or "{}")
	bilan = realignement.appliquer(niveau, correspondance, academic_year or None)
	bilan["restantes"] = realignement.analyser(niveau, academic_year or None)["a_venir"]
	return bilan
