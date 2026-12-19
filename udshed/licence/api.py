# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Fonctions publiées de la licence."""

import frappe

import udshed.licence as licence
from udshed.licence import verification
from udshed.licence.verification import CleInvalide
from udshed.modules import MODULES, nom


def _bandeau(e):
	return {"statut": e.statut, "message": e.message}


def boot(bootinfo):
	"""`frappe.boot.udshed_licence` : bandeau du desk et modules actifs."""
	if frappe.session.user in ("Guest", None):
		return
	try:
		from udshed.modules import modules_actifs, reglages_masques

		e = licence.etat()
		bootinfo.udshed_licence = dict(_bandeau(e), modules=modules_actifs(), reglages_masques=reglages_masques(),
									   gestionnaire="System Manager" in frappe.get_roles())
	except Exception:
		frappe.log_error(title="udshed: licence au chargement du desk")


@frappe.whitelist(allow_guest=True)
def etat_public():
	"""Bandeau des pages publiques : statut et message seulement (ni client ni modules)."""
	try:
		e = licence.etat()
	except Exception:
		return {"statut": "valide", "message": ""}
	if e.statut in ("valide", "rappel"):
		# Le rappel ne concerne que les responsables : rien à montrer au public.
		return {"statut": "valide", "message": ""}
	return _bandeau(e)


def _detail(e):
	from udshed.licence.livraison import centre

	return {
		**e,
		"centre": centre(),
		"revocations": [{"numero": n, "revoquee_le": d.isoformat()}
						for n, d in sorted(licence.revocations().items(), key=lambda x: x[1])],
		"modules_detail": [{"code": c, "nom": nom(c), "actif": c in e.modules,
							"prerequis": [nom(p) for p in MODULES[c]["prerequis"]]} for c in MODULES],
	}


@frappe.whitelist()
def detail():
	frappe.only_for("System Manager")
	return _detail(licence.etat())


@frappe.whitelist(methods=["POST"])
def installer(cle):
	"""Clé de licence, ou avis de révocation transmis par Udshed (site hors ligne)."""
	frappe.only_for("System Manager")
	texte = "".join(str(cle or "").split())
	if texte.startswith(verification.PREFIXE_REVOCATION + "."):
		from udshed.licence.livraison import appliquer_revocation

		enregistre, motif = appliquer_revocation(texte)
		if not enregistre:
			frappe.throw(f"Avis refusé : {motif.removeprefix('avis refusé : ')}.", title="Licence")
		return {**_detail(licence.etat()), "avis": motif}
	try:
		e = licence.installer(cle)
	except CleInvalide as ex:
		frappe.throw(f"Clé refusée : {ex}.", title="Licence")
	return _detail(e)


@frappe.whitelist(methods=["POST"])
def retirer():
	frappe.only_for("System Manager")
	return _detail(licence.retirer())
