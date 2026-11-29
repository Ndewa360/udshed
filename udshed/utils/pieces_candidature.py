# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Pièces du dossier de candidature selon le niveau d'entrée.

La liste des pièces exigées se règle dans Réglages › Scolarité et finances (pièce, niveaux concernés,
obligatoire). Une pièce peut correspondre à un champ du formulaire de candidature (acte de naissance,
photo, diplôme d'accès, reçu) : elle est alors déjà fournie au dépôt.

Le candidat complète son dossier depuis la page publique « Mon dossier » (numéro de dossier + nom, puis
jeton signé) ; la scolarité voit l'état du dossier dans la consultation des candidatures et valide ou
rejette chaque pièce. Si le réglage le demande, une candidature ne peut être acceptée (ou autorisée à
concourir) tant qu'une pièce obligatoire manque.
"""

import base64

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

TOUS = ""
# Valeurs par défaut (pièce, niveaux, obligatoire, champ du formulaire).
DEFAUTS = [
	("CNI ou acte de naissance", TOUS, 1, "birth_certificate"),
	("Photo d'identité", TOUS, 1, "id_photo"),
	("Bulletins de première", "BTS 1, Licence 1", 1, ""),
	("Bulletins de terminale", "BTS 1, Licence 1", 1, ""),
	("Attestation, relevé ou bordereau du baccalauréat", "BTS 1, BTS 2, Licence 1, Licence 2, Licence 3", 1,
	 "access_diploma_copy"),
	("Relevé et diplôme de BTS", "Licence 3", 1, ""),
	("Relevés de licence", "Licence 2, Licence 3, Master 1", 1, ""),
	("Diplôme de licence", "Master 1", 1, ""),
	("Relevés de master", "Master 2", 1, ""),
	("Reçu de paiement des frais de dossier", TOUS, 0, "remittance_receipt"),
]
EXTENSIONS = (".pdf", ".jpg", ".jpeg", ".png")
TAILLE_MAX = 10 * 1024 * 1024
DUREE_JETON = 2 * 3600


def _niveaux(texte):
	return {n.strip().lower() for n in (texte or "").split(",") if n.strip()}


def exigees(niveau):
	"""[{piece, obligatoire, champ}] exigées pour un niveau d'entrée (réglages, sinon valeurs par défaut)."""
	lignes = []
	try:
		lignes = [(r.piece, r.niveaux, cint(r.obligatoire), r.champ_formulaire or "")
				  for r in frappe.get_single("Udshed Setting").get("pieces_candidature") or []]
	except Exception:
		pass
	lignes = lignes or DEFAUTS
	niveau = (niveau or "").strip().lower()
	return [{"piece": p, "obligatoire": o, "champ": c} for p, n, o, c in lignes
			if not _niveaux(n) or niveau in _niveaux(n)]


def etat(doc):
	"""État du dossier : une ligne par pièce exigée (+ pièces libres déposées) et les obligatoires manquantes."""
	deposees = {r.piece: r for r in doc.get("pieces") or []}
	lignes = []
	for p in exigees(doc.niveau):
		row = deposees.pop(p["piece"], None)
		fichier = (row.fichier if row else None) or (doc.get(p["champ"]) if p["champ"] else None)
		statut = (row.statut if row else None) or ("Déposée" if fichier else "Manquante")
		lignes.append({"piece": p["piece"], "obligatoire": p["obligatoire"], "fichier": fichier or "", "statut": statut,
					   "commentaire": (row.commentaire if row else "") or ""})
	for nom, row in deposees.items():
		lignes.append({"piece": nom, "obligatoire": 0, "fichier": row.fichier or "", "statut": row.statut or "Déposée",
					   "commentaire": row.commentaire or ""})
	manquantes = [l["piece"] for l in lignes if l["obligatoire"] and (not l["fichier"] or l["statut"] == "Rejetée")]
	return {"pieces": lignes, "manquantes": manquantes}


def exiger_complet(doc):
	if not cint(frappe.db.get_single_value("Udshed Setting", "exiger_pieces_candidature")):
		return
	manquantes = etat(doc)["manquantes"]
	if manquantes:
		frappe.throw(_("Dossier incomplet : {0}. Le candidat peut les déposer depuis « Mon dossier ».").format(
			", ".join(manquantes)), title=_("Pièces manquantes"))


# ---------------------------------------------------------------------- #
#  Jeton du candidat (page publique « Mon dossier »)
# ---------------------------------------------------------------------- #
def creer_jeton(dossier):
	from udshed.utils import securite

	expiration = int(now_datetime().timestamp()) + DUREE_JETON
	return f"{expiration}.{securite.signer('pieces-candidat', dossier, expiration)}"


def verifier_jeton(jeton, dossier):
	from udshed.utils import securite

	try:
		expiration, signature = str(jeton or "").split(".", 1)
		expiration = int(expiration)
	except ValueError:
		expiration, signature = 0, ""
	if expiration < int(now_datetime().timestamp()) or not securite.verifier_signature(
			signature, "pieces-candidat", dossier, expiration):
		frappe.throw(_("Session expirée : consultez à nouveau votre dossier."), frappe.PermissionError)


def _dossier(numero_dossier, nom_candidat, jeton):
	from udshed.api.inscription import _get_dossier

	d = _get_dossier((numero_dossier or "").strip().upper(), nom_candidat)
	if not d:
		frappe.throw(_("Numéro de dossier ou nom incorrect."))
	verifier_jeton(jeton, d.name)
	return frappe.get_doc("Session Inscription Candidate", d.name)


@frappe.whitelist(allow_guest=True)
def mes_pieces(numero_dossier, nom_candidat, jeton):
	doc = _dossier(numero_dossier, nom_candidat, jeton)
	res = etat(doc)
	for l in res["pieces"]:
		l["fichier"] = bool(l["fichier"])  # le candidat voit l'état, pas le lien privé
	return res


@frappe.whitelist(allow_guest=True, methods=["POST"])
def deposer(numero_dossier, nom_candidat, jeton, piece, nom_fichier, contenu):
	doc = _dossier(numero_dossier, nom_candidat, jeton)
	if (doc.candidature_status or "En attente") in ("Refusé", "Désisté", "Inscrit"):
		frappe.throw(_("Ce dossier est clos."))
	if not (piece or "").strip() or len(piece) > 140:
		frappe.throw(_("Pièce invalide."))
	nom_fichier = (nom_fichier or "piece").strip()
	if not nom_fichier.lower().endswith(EXTENSIONS):
		frappe.throw(_("Formats acceptés : PDF, JPG, PNG."))
	try:
		donnees = base64.b64decode((contenu or "").split(",")[-1], validate=True)
	except Exception:
		frappe.throw(_("Fichier illisible."))
	if not donnees or len(donnees) > TAILLE_MAX:
		frappe.throw(_("Le fichier doit faire moins de 10 Mo."))
	fichier = frappe.get_doc({"doctype": "File", "file_name": nom_fichier, "content": donnees, "is_private": 1,
							  "attached_to_doctype": "Session Inscription Candidate", "attached_to_name": doc.name})
	fichier.insert(ignore_permissions=True)
	row = next((r for r in doc.pieces if r.piece == piece), None)
	if row:
		row.fichier, row.statut, row.commentaire = fichier.file_url, "Déposée", ""
	else:
		doc.append("pieces", {"piece": piece, "fichier": fichier.file_url, "statut": "Déposée"})
	doc.flags.ignore_permissions = True
	doc.save()
	return etat(doc)["manquantes"]


# ---------------------------------------------------------------------- #
#  Scolarité
# ---------------------------------------------------------------------- #
@frappe.whitelist()
def controler_piece(candidature, piece, statut, commentaire=None):
	if statut not in ("Validée", "Rejetée", "Déposée"):
		frappe.throw(_("Statut invalide."))
	doc = frappe.get_doc("Session Inscription Candidate", candidature)
	if not frappe.has_permission("Session Inscription Candidate", "write", doc=doc):
		frappe.throw(_("Accès refusé."), frappe.PermissionError)
	row = next((r for r in doc.pieces if r.piece == piece), None)
	if not row:
		champ = next((p["champ"] for p in exigees(doc.niveau) if p["piece"] == piece), "")
		if not (champ and doc.get(champ)):
			frappe.throw(_("Cette pièce n'a pas été déposée."))
		row = doc.append("pieces", {"piece": piece, "fichier": doc.get(champ)})
	row.statut, row.commentaire = statut, commentaire or ""
	doc.save()
	if statut == "Rejetée" and doc.email:
		from udshed.notifications import emettre

		emettre("piece_candidature_rejetee", [{"email": doc.email, "phone": doc.phone}],
				_("Pièce à fournir à nouveau : {0}").format(piece), frappe.utils.escape_html(commentaire or ""),
				lien="/mon-dossier", reference=("Session Inscription Candidate", doc.name), cle=f"{doc.name}:{piece}:{now_datetime()}")
	return etat(doc)
