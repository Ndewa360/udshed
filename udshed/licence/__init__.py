# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Licence d'Udshed : modules autorisés et échéance (docs/udshed_admin/03-preparation-udshed.md).

Calendrier autour de l'échéance :

	J-30 ........ J0 ........ J+30 ........
	|  rappel     |  grâce     |  lecture seule
	(tout marche) (tout marche, avertissements partout)

Sans clé (ou avec une clé devenue invalide : domaine changé, clé abîmée), l'échéance est la date de
la première absence constatée : le site garde tous ses modules 30 jours, puis passe en lecture seule.
Une nouvelle clé valide rétablit tout immédiatement.

Licence révoquée par le centre de licences (avis signé, voir `enregistrer_revocation`) : la clé
installée cesse d'être valable et le site suit le même calendrier que sans clé (30 jours de grâce à
partir du jour où il apprend la révocation, puis lecture seule). L'avis est conservé : la clé
révoquée ne peut plus être réinstallée, seule une nouvelle licence rétablit le site.

Le résultat est mis en cache (Redis, par jour) : aucun coût à chaque requête.
"""

import datetime

import frappe
from frappe.utils import formatdate, getdate

from udshed.licence import verification

DOCTYPE = "Licence Udshed"
DELAI_RAPPEL = 30
DELAI_GRACE = 30
CLE_CACHE = "udshed:licence:etat"
DUREE_CACHE = 3600

STATUTS = ("valide", "rappel", "grace", "lecture_seule")
# Causes qui font courir le délai de grâce depuis la « première absence » de clé valide.
CAUSES_SANS_LICENCE = ("absente", "invalide", "revoquee")


class LectureSeule(frappe.ValidationError):
	http_status_code = 403


class LicenceRevoquee(verification.CleInvalide):
	"""Clé bien signée, mais révoquée par le centre de licences."""

	def __init__(self, numero, revoquee_le):
		self.numero, self.revoquee_le = numero, revoquee_le
		super().__init__(f"licence {numero} révoquée le {formatdate(revoquee_le)}")


# ---------------------------------------------------------------------- #
#  Clé enregistrée (chiffrée avec la clé de chiffrement du site)
# ---------------------------------------------------------------------- #
def _fernet():
	from cryptography.fernet import Fernet
	from frappe.utils.password import get_encryption_key

	return Fernet(get_encryption_key().encode())


def chiffrer(cle):
	return _fernet().encrypt(cle.encode()).decode()


def cle_enregistree():
	"""(texte de la clé ou None, illisible: bool)."""
	valeur = frappe.db.get_single_value(DOCTYPE, "cle_chiffree")
	if not valeur:
		return None, False
	try:
		return _fernet().decrypt(valeur.encode()).decode(), False
	except Exception:
		# Clé de chiffrement du site changée (sauvegarde restaurée ailleurs, par exemple).
		return None, True


def premiere_absence_enregistree():
	"""Date de la première absence, ou None (Frappe renvoie le 01/01/0001 pour une date unique vide)."""
	valeur = frappe.db.get_single_value(DOCTYPE, "premiere_absence")
	if not valeur:
		return None
	valeur = getdate(valeur)
	return valeur if valeur.year > 1900 else None


def hotes_du_site():
	hotes = [frappe.local.site]
	if frappe.conf.get("host_name"):
		hotes.append(frappe.conf.host_name)
	return hotes


def analyser(cle, hotes=None):
	"""Contenu vérifié d'une clé pour ce site ; lève verification.CleInvalide sinon
	(LicenceRevoquee si le centre l'a révoquée)."""
	donnees = verification.lire(cle)
	if not verification.domaine_autorise(donnees, hotes or hotes_du_site()):
		if donnees.get("type") == "developpement":
			raise verification.CleInvalide("clé de développement : valable seulement sur un site local (*.localhost)")
		raise verification.CleInvalide("cette clé n'est pas prévue pour ce domaine")
	revoquee_le = revocations().get(donnees.get("numero"))
	if revoquee_le:
		raise LicenceRevoquee(donnees.get("numero"), revoquee_le)
	return donnees


# ---------------------------------------------------------------------- #
#  Révocations (avis signés par le centre de licences)
# ---------------------------------------------------------------------- #
def avis_enregistres():
	"""Avis de révocation conservés sur le site (un par ligne)."""
	valeur = frappe.db.get_single_value(DOCTYPE, "revocations") or ""
	return [a.strip() for a in valeur.splitlines() if a.strip()]


def lire_avis(avis, hotes=None):
	"""Contenu vérifié d'un avis pour ce site ; lève verification.CleInvalide sinon. Comme pour une clé,
	un avis signé par la clé de développement ne vaut que sur un site local."""
	donnees = verification.lire_revocation(avis)
	if donnees["type"] == "developpement" and not any(
			verification.est_hote_developpement(h) for h in (hotes or hotes_du_site())):
		raise verification.CleInvalide("avis de développement : valable seulement sur un site local (*.localhost)")
	return donnees


def revocations():
	"""{numéro de licence: date de révocation} d'après les avis conservés. Chaque avis est re-vérifié :
	une ligne ajoutée à la main dans la base ne révoque rien, une ligne abîmée est ignorée."""
	resultat = {}
	for avis in avis_enregistres():
		try:
			donnees = lire_avis(avis)
		except verification.CleInvalide:
			continue
		for numero in donnees["numeros"]:
			if numero not in resultat or donnees["revoquee_le"] < resultat[numero]:
				resultat[numero] = donnees["revoquee_le"]
	return resultat


def enregistrer_revocation(avis):
	"""Vérifie puis conserve un avis de révocation. Renvoie (nouveau ?, concerne la clé installée ?,
	contenu de l'avis). Lève verification.CleInvalide si l'avis n'est pas valable ici."""
	avis = "".join(str(avis or "").split())
	donnees = lire_avis(avis)
	existants = avis_enregistres()
	nouveau = avis not in existants
	if nouveau:
		frappe.db.set_single_value(DOCTYPE, "revocations", "\n".join([*existants, avis]))
	cle, _illisible = cle_enregistree()
	concerne = False
	if cle:
		try:
			concerne = verification.lire(cle).get("numero") in donnees["numeros"]
		except verification.CleInvalide:
			pass
	invalider()
	# La grâce commence le jour où le site apprend la révocation (comme sans clé).
	assurer_premiere_absence()
	return nouveau, concerne, donnees


# ---------------------------------------------------------------------- #
#  État
# ---------------------------------------------------------------------- #
def calculer(aujourdhui=None, cle=None, premiere_absence=None, lire_site=True):
	"""État de la licence (dict sérialisable). Sans argument : celui du site, à la date du jour."""
	from udshed.modules import TOUS

	aujourdhui = getdate(aujourdhui)  # date du jour dans le fuseau du système
	illisible = False
	if lire_site:
		cle, illisible = cle_enregistree()
		premiere_absence = premiere_absence_enregistree()

	donnees, raison, revoquee = None, None, None
	if cle:
		try:
			donnees = analyser(cle)
		except LicenceRevoquee as e:
			revoquee, raison = e, str(e)
		except verification.CleInvalide as e:
			raison = str(e)
	elif illisible:
		raison = "clé enregistrée illisible"

	if donnees:
		echeance = donnees.get("echeance")
		cause = "expiree" if echeance and aujourdhui >= echeance else None
		modules = [m for m in donnees.get("modules") or () if m in TOUS]
	else:
		cause = "revoquee" if revoquee else "invalide" if (cle or illisible) else "absente"
		# Pas encore constatée (avant la première tâche quotidienne) : la grâce commence aujourd'hui.
		echeance = getdate(premiere_absence) if premiere_absence else aujourdhui
		modules = list(TOUS)

	if echeance is None:
		statut = "valide"
	elif aujourdhui < echeance - datetime.timedelta(days=DELAI_RAPPEL):
		statut = "valide"
	elif aujourdhui < echeance:
		statut = "rappel"
	elif aujourdhui < echeance + datetime.timedelta(days=DELAI_GRACE):
		statut = "grace"
	else:
		statut = "lecture_seule"

	fin_grace = echeance + datetime.timedelta(days=DELAI_GRACE) if echeance else None
	e = frappe._dict(
		statut=statut,
		cause=cause,
		raison=raison,
		echeance=echeance.isoformat() if echeance else None,
		fin_grace=fin_grace.isoformat() if fin_grace else None,
		jours_restants=(echeance - aujourdhui).days if echeance else None,
		modules=modules,
		client=(donnees or {}).get("client"),
		numero=(donnees or {}).get("numero") or (revoquee.numero if revoquee else None),
		revoquee_le=revoquee.revoquee_le.isoformat() if revoquee else None,
		type=(donnees or {}).get("type"),
		domaines=(donnees or {}).get("domaines") or [],
		sans_filigrane=bool((donnees or {}).get("sans_filigrane")) and statut != "lecture_seule",
		date=aujourdhui.isoformat(),
	)
	e.message = message(e)
	return e


def message(e):
	"""Texte affiché dans le bandeau et les notifications ; vide si tout va bien."""
	if e.statut == "valide":
		return ""
	echeance = formatdate(e.echeance) if e.echeance else ""
	fin = formatdate(e.fin_grace) if e.fin_grace else ""
	if e.statut == "rappel":
		return (f"La licence d'Udshed arrive à échéance le {echeance} (dans {e.jours_restants} jour"
				f"{'s' if e.jours_restants > 1 else ''}). Pensez à la renouveler.")
	if e.cause == "expiree":
		debut = f"La licence d'Udshed a expiré le {echeance}."
	elif e.cause == "revoquee":
		le = f" le {formatdate(e.revoquee_le)}" if e.get("revoquee_le") else ""
		debut = (f"La licence d'Udshed de ce site a été révoquée{le} par le centre de licences : "
				 "une nouvelle licence valide est nécessaire.")
	elif e.cause == "invalide":
		debut = "La licence d'Udshed n'est pas valide sur ce site" + (f" ({e.raison})." if e.raison else ".")
	else:
		debut = "Aucune licence d'Udshed n'est installée sur ce site."
	if e.statut == "grace":
		return f"{debut} Udshed passera en lecture seule le {fin} sans nouvelle clé."
	return (f"{debut} Udshed est en lecture seule depuis le {fin} : tout reste consultable, mais plus rien ne "
			"peut être saisi. Un administrateur système doit saisir une nouvelle clé (Licence Udshed).")


def etat():
	"""État du site, mis en cache pour la journée (une heure au plus)."""
	local = getattr(frappe.local, "udshed_licence", None)
	if local is not None:
		return local
	cle_cache = f"{CLE_CACHE}:{getdate().isoformat()}"
	e = frappe.cache.get_value(cle_cache)
	if not e:
		e = calculer()
		frappe.cache.set_value(cle_cache, e, expires_in_sec=DUREE_CACHE)
	e = frappe._dict(e)
	frappe.local.udshed_licence = e
	return e


def _vider_cache():
	frappe.cache.delete_keys(CLE_CACHE)
	frappe.local.udshed_licence = None


def invalider():
	"""Vide le cache maintenant, et de nouveau après la validation de la transaction : une requête
	arrivée entre les deux aurait remis en cache l'état encore lu dans l'ancienne version."""
	_vider_cache()
	if getattr(frappe.local, "db", None):
		frappe.db.after_commit.add(_vider_cache)


def modules_autorises():
	return etat().modules


def lecture_seule():
	return etat().statut == "lecture_seule"


def filigrane_retire():
	return bool(etat().sans_filigrane)


def verifier_ecriture():
	"""À appeler avant une action d'écriture hors des tables d'Udshed (rare : la garde de
	`udshed.licence.garde` couvre déjà toutes les tables d'Udshed)."""
	if lecture_seule():
		frappe.throw(etat().message, LectureSeule, title="Udshed en lecture seule")


# ---------------------------------------------------------------------- #
#  Installation d'une clé
# ---------------------------------------------------------------------- #
def installer(cle):
	"""Vérifie puis enregistre une clé ; renvoie le nouvel état. Lève CleInvalide."""
	cle = "".join(str(cle or "").split())
	analyser(cle)
	frappe.db.set_single_value(DOCTYPE, {"cle_chiffree": chiffrer(cle), "premiere_absence": None})
	invalider()
	return etat()


def retirer():
	frappe.db.set_single_value(DOCTYPE, {"cle_chiffree": None})
	assurer_premiere_absence()
	invalider()
	return etat()


def assurer_premiere_absence():
	"""Note la date de la première absence de clé valide (début des 30 jours de grâce) ; l'efface dès
	qu'une clé valide est en place. Appelé après chaque migration et chaque jour."""
	if not frappe.db.exists("DocType", DOCTYPE):
		return
	e = calculer()
	actuelle = premiere_absence_enregistree()
	if e.cause in CAUSES_SANS_LICENCE and not actuelle:
		frappe.db.set_single_value(DOCTYPE, "premiere_absence", e.date)
		invalider()
	elif e.cause not in CAUSES_SANS_LICENCE and actuelle:
		frappe.db.set_single_value(DOCTYPE, "premiere_absence", None)
		invalider()
