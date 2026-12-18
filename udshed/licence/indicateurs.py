# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Indicateurs agrégés pour `udshed_admin` (docs/udshed_admin/03-preparation-udshed.md, étape 5).

Le site du propriétaire signe sa demande avec sa clé Ed25519 (celle qui signe les licences) ; le site
client la vérifie avec la clé publique qu'il contient déjà. Aucun secret partagé à distribuer.

Message signé : « UDSHED-INDICATEURS|<hôte>|<horodatage>|<nonce> ».
- l'horodatage (secondes UNIX) doit dater de moins de 5 minutes ;
- un nonce ne sert qu'une fois (mémorisé 10 minutes) ;
- une demande signée par la clé de développement n'est acceptée que par un site local.

La réponse ne contient que des chiffres : aucune donnée nominative ne sort du site.
"""

import time

import frappe
from frappe.utils import add_days, cint, now_datetime

import udshed.licence as licence
from udshed.licence import verification

PREFIXE = "UDSHED-INDICATEURS"
FENETRE = 300
CLE_NONCE = "udshed:indicateurs:nonce:"


def message(hote, horodatage, nonce):
	return f"{PREFIXE}|{hote}|{cint(horodatage)}|{nonce}".encode()


def verifier_demande(hote, horodatage, nonce, signature, cles_publiques=None, maintenant=None):
	"""Lève frappe.PermissionError si la demande n'est pas signée par le propriétaire."""
	from cryptography.exceptions import InvalidSignature
	from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

	maintenant = maintenant or time.time()
	if not (hote and nonce and signature) or abs(maintenant - cint(horodatage)) > FENETRE:
		frappe.throw("Demande expirée ou incomplète.", frappe.PermissionError)
	if len(str(nonce)) > 64:
		frappe.throw("Demande invalide.", frappe.PermissionError)
	cles = verification.CLES_PUBLIQUES if cles_publiques is None else cles_publiques
	types = ["production"]
	if verification.est_hote_developpement(hote):
		types.append("developpement")
	msg = message(hote, horodatage, nonce)
	for type_cle in types:
		publique = cles.get(type_cle)
		if not publique:
			continue
		try:
			Ed25519PublicKey.from_public_bytes(verification.b64_decoder(publique)).verify(
				verification.b64_decoder(signature), msg)
			break
		except (InvalidSignature, ValueError, verification.CleInvalide):
			continue
	else:
		frappe.throw("Signature invalide.", frappe.PermissionError)
	if frappe.cache.get_value(CLE_NONCE + str(nonce)):
		frappe.throw("Demande déjà utilisée.", frappe.PermissionError)
	frappe.cache.set_value(CLE_NONCE + str(nonce), 1, expires_in_sec=2 * FENETRE)


def calculer():
	"""Chiffres agrégés du site."""
	import udshed
	from udshed.modules import modules_actifs

	annee = frappe.db.get_single_value("Udshed Setting", "current_year")
	e = licence.etat()
	reinscriptions = frappe.db.sql(
		"select statut, count(*) as n from `tabAcademic Reregistration` where academic_year = %s group by statut",
		annee, as_dict=True) if annee else []
	utilisateurs = {"name": ["not in", ["Administrator", "Guest"]], "enabled": 1}
	il_y_a_30_jours = add_days(now_datetime(), -30)
	derniere = frappe.db.sql(
		"select max(last_login) as d from `tabUser` where enabled = 1 and name not in ('Administrator', 'Guest')",
		as_dict=True)
	return {
		"site": frappe.local.site,
		"version": udshed.__version__,
		"genere_le": now_datetime().isoformat(timespec="seconds"),
		"licence": {"numero": e.numero, "statut": e.statut, "cause": e.cause, "echeance": e.echeance,
					"type": e.type},
		"modules_actifs": modules_actifs(),
		"annee_academique": annee,
		"etudiants": frappe.db.count("Student"),
		"inscriptions_annee": {r.statut or "": r.n for r in reinscriptions},
		"enseignants": frappe.db.count("Teacher"),
		"comptes_actifs": frappe.db.count("User", utilisateurs),
		"comptes_connectes_30_jours": frappe.db.count("User", {**utilisateurs, "last_active": [">=", il_y_a_30_jours]}),
		"derniere_connexion": str(derniere[0].d) if derniere and derniere[0].d else None,
	}


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
def lire(horodatage=None, nonce=None, signature=None):
	"""Indicateurs agrégés, pour le seul site du propriétaire (demande signée)."""
	hote = frappe.local.site
	verifier_demande(hote, horodatage, nonce, signature)
	return calculer()


def signer_demande(secrete, hote, horodatage=None, nonce=None):
	"""Paramètres d'une demande (côté propriétaire : `udshed_admin` ou la commande bench)."""
	import secrets

	horodatage = cint(horodatage or time.time())
	nonce = nonce or secrets.token_urlsafe(16)
	sig = verification.b64_encoder(secrete.sign(message(hote, horodatage, nonce)))
	return {"horodatage": horodatage, "nonce": nonce, "signature": sig}
