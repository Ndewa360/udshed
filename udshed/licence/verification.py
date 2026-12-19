# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Vérification hors ligne d'une clé de licence Udshed.

Ce fichier est compilé (Cython) dans les versions livrées aux clients : voir
`scripts/compiler_licence.sh`. Il ne dépend pas de Frappe.

Format d'une clé : « UDSHED1.<contenu>.<signature> », en base64url sans remplissage.
Le contenu est un JSON :

	{"v": 1, "numero": "UD-2027-001", "client": "Université X", "type": "production",
	 "domaines": ["scolarite.univ-x.cm", "*.univ-x.cm"], "modules": ["admission", "planning"],
	 "echeance": "2027-12-31" | null, "emise_le": "2026-12-17", "sans_filigrane": false}

La signature Ed25519 porte sur le texte base64 du contenu. Deux clés publiques :
- production : la clé secrète reste chez le propriétaire d'Udshed ;
- développement : clé secrète partagée avec l'équipe ; ses licences ne valent que sur
  `localhost`, `*.localhost` et `127.0.0.1`.

Avis de révocation : « UDSHEDREV1.<contenu>.<signature> », signé de la même façon par le centre de
licences. Contenu :

	{"v": 1, "type": "production", "numeros": ["UD-…", …], "revoquee_le": "2027-03-01"}

`numeros` couvre la licence révoquée et celles qu'elle avait remplacées : un site resté sur une
ancienne clé de la même lignée est aussi concerné.
"""

import base64
import datetime
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PREFIXE = "UDSHED1"
PREFIXE_REVOCATION = "UDSHEDREV1"
VERSION = 1
TYPES = ("production", "developpement")

# Clés publiques (32 octets, base64url). Celle de production est à coller ici après
# `bench udshed-licence-generer-cles --type production` ; tant qu'elle manque, aucune
# licence de production n'est acceptée.
CLES_PUBLIQUES = {
	"production": "pZC7chLuArMYHaE0Ri5wiUtGTZF80X5M4enjqeAt95M",
	"developpement": "jVGRTd_ViosEgVEizpSYN54mrt05w83ToNC2jABRS9A",
}

HOTES_DEVELOPPEMENT = ("localhost", "127.0.0.1")


class CleInvalide(Exception):
	"""Clé illisible, falsifiée, non signée par Udshed, ou mal formée."""


def b64_encoder(octets):
	return base64.urlsafe_b64encode(octets).decode().rstrip("=")


def b64_decoder(texte):
	try:
		return base64.urlsafe_b64decode(texte + "=" * (-len(texte) % 4))
	except Exception as e:
		raise CleInvalide("encodage illisible") from e


def _date(valeur, champ):
	if valeur in (None, ""):
		return None
	try:
		return datetime.date.fromisoformat(str(valeur))
	except ValueError as e:
		raise CleInvalide(f"date invalide : {champ}") from e


def _ouvrir(texte, prefixe, cles_publiques):
	"""Contenu signé (dict) d'un texte « <prefixe>.<contenu>.<signature> ». Lève CleInvalide."""
	texte = "".join(str(texte or "").split())
	morceaux = texte.split(".")
	if len(morceaux) != 3 or morceaux[0] != prefixe:
		raise CleInvalide("format inconnu")
	_, contenu_b64, signature_b64 = morceaux
	try:
		donnees = json.loads(b64_decoder(contenu_b64).decode("utf-8"))
	except (ValueError, UnicodeDecodeError) as e:
		raise CleInvalide("contenu illisible") from e
	if not isinstance(donnees, dict):
		raise CleInvalide("contenu illisible")

	type_cle = donnees.get("type")
	if type_cle not in TYPES:
		raise CleInvalide("type de clé inconnu")
	publique = (CLES_PUBLIQUES if cles_publiques is None else cles_publiques).get(type_cle)
	if not publique:
		raise CleInvalide(f"aucune clé publique de {type_cle} dans cette version d'Udshed")
	try:
		Ed25519PublicKey.from_public_bytes(b64_decoder(publique)).verify(
			b64_decoder(signature_b64), contenu_b64.encode("ascii"))
	except (InvalidSignature, ValueError) as e:
		raise CleInvalide("signature invalide") from e
	return donnees


def lire(cle, cles_publiques=None):
	"""Contenu vérifié d'une clé (dict, dates converties). Lève CleInvalide sinon."""
	donnees = _ouvrir(cle, PREFIXE, cles_publiques)
	if donnees.get("v") != VERSION:
		raise CleInvalide("version de clé non prise en charge")
	domaines = donnees.get("domaines")
	modules = donnees.get("modules")
	if not isinstance(domaines, list) or not domaines or not all(isinstance(d, str) and d for d in domaines):
		raise CleInvalide("domaines manquants")
	if not isinstance(modules, list) or not all(isinstance(m, str) for m in modules):
		raise CleInvalide("modules invalides")
	donnees["echeance"] = _date(donnees.get("echeance"), "échéance")
	donnees["emise_le"] = _date(donnees.get("emise_le"), "émise le")
	return donnees


def lire_revocation(avis, cles_publiques=None):
	"""Contenu vérifié d'un avis de révocation : {"type", "numeros" (liste), "revoquee_le" (date)}.
	Lève CleInvalide si l'avis est illisible, mal formé ou n'est pas signé par Udshed."""
	donnees = _ouvrir(avis, PREFIXE_REVOCATION, cles_publiques)
	if donnees.get("v") != VERSION:
		raise CleInvalide("version d'avis non prise en charge")
	numeros = donnees.get("numeros")
	if not isinstance(numeros, list) or not numeros or not all(isinstance(n, str) and n for n in numeros):
		raise CleInvalide("numéros de licence manquants")
	donnees["revoquee_le"] = _date(donnees.get("revoquee_le"), "révoquée le")
	if not donnees["revoquee_le"]:
		raise CleInvalide("date de révocation manquante")
	return donnees


def _hote(valeur):
	"""« https://Scolarite.Univ-X.cm:8000/x » → « scolarite.univ-x.cm »."""
	h = str(valeur or "").strip().lower()
	if "://" in h:
		h = h.split("://", 1)[1]
	h = h.split("/", 1)[0]
	if h.startswith("["):
		return h
	return h.rsplit(":", 1)[0] if h.count(":") == 1 else h


def est_hote_developpement(hote):
	h = _hote(hote)
	return h in HOTES_DEVELOPPEMENT or h.endswith(".localhost")


def _correspond(hote, motif):
	motif = _hote(motif)
	if motif.startswith("*."):
		return hote.endswith(motif[1:]) and hote != motif[2:]
	return hote == motif


def domaine_autorise(donnees, hotes):
	"""Vrai si l'un des `hotes` du site figure dans la clé (et, pour une clé de développement,
	si cet hôte est local)."""
	for hote in hotes:
		h = _hote(hote)
		if not h:
			continue
		if donnees.get("type") == "developpement" and not est_hote_developpement(h):
			continue
		if any(_correspond(h, motif) for motif in donnees.get("domaines") or ()):
			return True
	return False
