# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Fabrication des clés (côté propriétaire d'Udshed et équipe de développement).

Ne contient aucun secret : la clé secrète est lue dans un fichier PEM hors du dépôt.
- production : chez le propriétaire seulement ;
- développement : `~/.config/udshed/cle_developpement.pem` (ou variable UDSHED_CLE_DEV).
"""

import datetime
import json
import os
import uuid

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from udshed.licence.verification import PREFIXE, PREFIXE_REVOCATION, TYPES, VERSION, b64_encoder

CHEMIN_CLE_DEV = os.path.join("~", ".config", "udshed", "cle_developpement.pem")


def generer_paire():
	"""(PEM secret, clé publique base64url) d'une nouvelle paire Ed25519."""
	secrete = Ed25519PrivateKey.generate()
	pem = secrete.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
								serialization.NoEncryption())
	return pem, publique_de(secrete)


def publique_de(secrete):
	brut = secrete.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
	return b64_encoder(brut)


def charger_secrete(pem_ou_chemin):
	"""Clé secrète depuis des octets PEM ou un chemin de fichier."""
	if isinstance(pem_ou_chemin, bytes):
		pem = pem_ou_chemin
	else:
		with open(os.path.expanduser(pem_ou_chemin), "rb") as f:
			pem = f.read()
	cle = serialization.load_pem_private_key(pem, password=None)
	if not isinstance(cle, Ed25519PrivateKey):
		raise ValueError("La clé secrète doit être une clé Ed25519.")
	return cle


def chemin_cle_dev():
	return os.path.expanduser(os.environ.get("UDSHED_CLE_DEV") or CHEMIN_CLE_DEV)


def signer(secrete, *, client, domaines, modules, type_cle="production", echeance=None, numero=None,
		   sans_filigrane=False, emise_le=None):
	"""Texte de la clé « UDSHED1.… ». `secrete` : clé Ed25519 (voir `charger_secrete`)."""
	if type_cle not in TYPES:
		raise ValueError(f"Type de clé inconnu : {type_cle}")
	if isinstance(domaines, str):
		domaines = [d.strip() for d in domaines.split(",") if d.strip()]
	if not domaines:
		raise ValueError("Au moins un domaine est nécessaire.")
	if isinstance(echeance, datetime.date):
		echeance = echeance.isoformat()
	contenu = {
		"v": VERSION,
		"numero": numero or f"UD-{uuid.uuid4().hex[:10].upper()}",
		"client": client,
		"type": type_cle,
		"domaines": list(domaines),
		"modules": list(modules),
		"echeance": echeance or None,
		"emise_le": (emise_le or datetime.date.today()).isoformat(),
		"sans_filigrane": bool(sans_filigrane),
	}
	return _sceller(secrete, PREFIXE, contenu)


def signer_revocation(secrete, *, numeros, type_cle="production", revoquee_le=None):
	"""Texte de l'avis de révocation « UDSHEDREV1.… » des licences `numeros` (même lignée)."""
	if type_cle not in TYPES:
		raise ValueError(f"Type de clé inconnu : {type_cle}")
	numeros = [n for n in dict.fromkeys(numeros or ()) if n]
	if not numeros:
		raise ValueError("Au moins un numéro de licence est nécessaire.")
	contenu = {
		"v": VERSION,
		"type": type_cle,
		"numeros": numeros,
		"revoquee_le": (revoquee_le or datetime.date.today()).isoformat(),
	}
	return _sceller(secrete, PREFIXE_REVOCATION, contenu)


def _sceller(secrete, prefixe, contenu):
	contenu_b64 = b64_encoder(json.dumps(contenu, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
	return f"{prefixe}.{contenu_b64}.{b64_encoder(secrete.sign(contenu_b64.encode('ascii')))}"
