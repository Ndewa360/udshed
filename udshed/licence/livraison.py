# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Livraison des licences par le centre de licences (`udshed_admin`) aux sites en ligne.

- Envoi : le centre pousse une clé (`recevoir`).
- Relève : chaque nuit, le site demande au centre la licence courante de son numéro (`actualiser`).
- Révocation : le centre pousse un avis de révocation signé (`recevoir_revocation`), ou le renvoie à
  la relève. Le site le vérifie, le conserve et passe en délai de grâce puis en lecture seule
  (voir `udshed.licence.enregistrer_revocation`). Un avis non signé par Udshed ne fait rien.

Une clé n'est pas un secret : signée et liée à des domaines, elle ne sert que sur ce site. Une clé
n'est acceptée que si elle est valable ici et **plus récente** que la clé installée : renvoyer une
ancienne clé (moins de modules, échéance passée) ne fait rien.
"""

from datetime import date

import frappe
from frappe.rate_limiter import rate_limit

import udshed.licence as licence
from udshed.licence.verification import CleInvalide, lire

DELAI_RESEAU = 20


def centre():
	"""Adresse du centre de licences (champ de « Licence Udshed »), sans « / » final."""
	return (frappe.db.get_single_value(licence.DOCTYPE, "centre_licences") or "").strip().rstrip("/")


def _installee():
	cle, _illisible = licence.cle_enregistree()
	if not cle:
		return None
	try:
		return lire(cle)
	except CleInvalide:
		return None


def accepter(cle):
	"""Installe `cle` si elle est valable ici et plus récente que la clé installée.
	Renvoie (installée ?, motif)."""
	cle = "".join(str(cle or "").split())
	try:
		nouvelle = licence.analyser(cle)
	except CleInvalide as ex:
		return False, f"clé refusée : {ex}"
	actuelle = _installee()
	if actuelle and nouvelle["numero"] == actuelle["numero"]:
		return False, "déjà installée"
	if actuelle and (nouvelle["emise_le"] or date.min) < (actuelle["emise_le"] or date.min):
		return False, "plus ancienne que la clé installée"
	licence.installer(cle)
	return True, "installée"


def appliquer_revocation(avis):
	"""Enregistre un avis de révocation et prévient aussitôt les administrateurs si la clé installée
	est concernée. Renvoie (enregistré ?, motif)."""
	try:
		nouveau, concerne, _donnees = licence.enregistrer_revocation(avis)
	except CleInvalide as ex:
		return False, f"avis refusé : {ex}"
	if concerne and nouveau:
		from udshed.licence.taches import quotidien

		quotidien()
	if not concerne:
		return True, "révocation enregistrée (licence non installée ici)"
	return True, "licence révoquée" if nouveau else "révocation déjà enregistrée"


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def recevoir_revocation(avis=None):
	"""Point d'entrée de l'avis de révocation envoyé par le centre (signé : sans risque en public)."""
	enregistre, motif = appliquer_revocation(avis)
	return {"enregistre": enregistre, "motif": motif, "statut": licence.etat().statut}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=3600)
def recevoir(cle=None):
	"""Point d'entrée de l'envoi par le centre de licences."""
	installee, motif = accepter(cle)
	return {"installee": installee, "motif": motif, "statut": licence.etat().statut}


def actualiser():
	"""Tâche quotidienne : demande au centre la licence courante. Ne fait rien sans centre configuré
	ou sans clé installée (la première clé s'installe à la main ou par envoi du centre)."""
	url = centre()
	actuelle = _installee()
	if not url or not actuelle:
		return None
	import requests

	try:
		r = requests.get(f"{url}/api/method/udshed_admin.api.licence_courante",
						 params={"numero": actuelle["numero"]}, timeout=DELAI_RESEAU)
		r.raise_for_status()
		reponse = r.json().get("message") or {}
	except Exception:
		# Hors ligne ou centre indisponible : on réessaiera demain, sans bruit.
		return None
	if reponse.get("statut") == "revoquee":
		if not reponse.get("avis"):
			# Centre d'une version antérieure : réponse non signée, on ne peut pas s'y fier.
			return "revoquee"
		enregistre, motif = appliquer_revocation(reponse["avis"])
		if not enregistre:
			frappe.log_error(title="udshed: avis de révocation reçu du centre refusé", message=motif)
		return motif
	if reponse.get("statut") != "active" or not reponse.get("cle"):
		return reponse.get("statut")
	installee, motif = accepter(reponse["cle"])
	if not installee and motif.startswith("clé refusée"):
		frappe.log_error(title="udshed: licence reçue du centre refusée", message=motif)
	return motif


@frappe.whitelist(methods=["POST"])
def definir_centre(url=None):
	frappe.only_for("System Manager")
	url = (url or "").strip().rstrip("/")
	if url and not url.startswith(("https://", "http://")):
		frappe.throw("L'adresse doit commencer par https://", title="Licence")
	frappe.db.set_single_value(licence.DOCTYPE, "centre_licences", url or None)
	return {"centre": url}


@frappe.whitelist(methods=["POST"])
def actualiser_maintenant():
	frappe.only_for("System Manager")
	if not centre():
		frappe.throw("Aucun centre de licences n'est configuré.", title="Licence")
	if not _installee():
		frappe.throw("Installez d'abord une clé : le centre la reconnaît par son numéro.", title="Licence")
	motif = actualiser()
	if motif is None:
		frappe.throw("Le centre de licences n'a pas pu être joint.", title="Licence")
	return {"motif": motif}
