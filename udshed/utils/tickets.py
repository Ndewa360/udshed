# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Tickets de paiement (DocType « Ticket Paiement ») — sans paiement en ligne.

Un ticket est un bordereau émis AVANT le paiement : payeur (étudiant, candidat, enseignant…), numéro
ou matricule, raison, montant, moyen choisi (Orange Money, MTN Mobile Money, banque, microfinance,
espèces) et un CODE unique que le payeur donne comme référence à l'opérateur ou à la banque. Les
instructions de chaque moyen (numéro marchand, compte…) viennent des réglages et sont imprimées sur
le ticket (modèle « Ticket de paiement » de l'éditeur de modèles).

Le service financier ENCAISSE le ticket à réception de la preuve (référence de la transaction) :
pour des frais de scolarité, un « Paiement Etudiant » est créé sur l'échéance (reçu, mise à jour du
reste à payer, levée des retards). Un ticket non payé expire après sa date de validité.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

from udshed.notifications import emettre
from udshed.modules import si_module

DAA = "Directeur des Affaires Académiques"
MOYENS = ("Orange Money", "MTN Mobile Money", "Banque", "Microfinance", "Espèces")
ROLES_FINANCES = {"System Manager", "Comptable"}
ROLES_LECTURE = ROLES_FINANCES | {"Registration Manager", DAA}


def _roles():
	return set(frappe.get_roles())


def moyens_disponibles():
	"""[{moyen, instructions}] : moyens proposés dans les réglages (tous à défaut)."""
	lignes = []
	try:
		lignes = [r for r in frappe.get_single("Udshed Setting").get("moyens_paiement") or [] if cint(r.actif)]
	except Exception:
		pass
	if not lignes:
		return [{"moyen": m, "instructions": ""} for m in MOYENS]
	return [{"moyen": r.moyen, "instructions": r.instructions or ""} for r in lignes]


def instructions(moyen):
	return next((m["instructions"] for m in moyens_disponibles() if m["moyen"] == moyen), "")


def _nouveau_code():
	while True:
		code = frappe.generate_hash(length=8).upper()
		if not frappe.db.exists("Ticket Paiement", {"code": code}):
			return code


def valider(doc):
	if flt(doc.montant) <= 0:
		frappe.throw(_("Le montant doit être positif."))
	if doc.moyen not in MOYENS:
		frappe.throw(_("Moyen de paiement inconnu."))
	if not doc.code:
		doc.code = _nouveau_code()
	if not doc.date_limite:
		jours = cint(frappe.db.get_single_value("Udshed Setting", "validite_ticket_jours")) or 7
		doc.date_limite = add_days(doc.date_emission or nowdate(), jours)
	if doc.type_payeur == "Étudiant":
		if not doc.student:
			frappe.throw(_("Choisissez l'étudiant."))
		s = frappe.db.get_value("Student", doc.student, ["nom", "prenom", "matricule", "phone"], as_dict=True) or {}
		doc.nom_payeur = doc.nom_payeur or " ".join(x for x in [s.get("nom"), s.get("prenom")] if x)
		doc.numero_payeur = doc.numero_payeur or s.get("matricule") or doc.student
		doc.telephone = doc.telephone or s.get("phone")
		if doc.echeance:
			e = frappe.db.get_value("Echeance Etudiant", doc.echeance, ["student", "reste", "academic_year", "libelle"],
									as_dict=True)
			if not e or e.student != doc.student:
				frappe.throw(_("Cette échéance n'appartient pas à cet étudiant."))
			if doc.statut == "Émis" and flt(doc.montant) - flt(e.reste) > 0.005:
				frappe.throw(_("Le montant dépasse le reste à payer ({0}).").format(
					frappe.format(e.reste, {"fieldtype": "Currency"})))
			doc.academic_year = doc.academic_year or e.academic_year
			doc.libelle = doc.libelle or e.libelle
	elif doc.type_payeur == "Candidat":
		if not doc.candidat:
			frappe.throw(_("Choisissez le dossier de candidature."))
		c = frappe.db.get_value("Session Inscription Candidate", doc.candidat, ["full_name", "phone"], as_dict=True) or {}
		doc.nom_payeur = doc.nom_payeur or c.get("full_name")
		doc.numero_payeur = doc.numero_payeur or doc.candidat
		doc.telephone = doc.telephone or c.get("phone")
	elif doc.type_payeur == "Enseignant":
		if not doc.teacher:
			frappe.throw(_("Choisissez l'enseignant."))
		t = frappe.db.get_value("Teacher", doc.teacher, ["full_name", "phone"], as_dict=True) or {}
		doc.nom_payeur = doc.nom_payeur or t.get("full_name") or doc.teacher
		doc.numero_payeur = doc.numero_payeur or doc.teacher
		doc.telephone = doc.telephone or t.get("phone")
	if not doc.nom_payeur:
		frappe.throw(_("Indiquez le nom du payeur."))


def _creer(**valeurs):
	doc = frappe.get_doc({"doctype": "Ticket Paiement", "statut": "Émis", "date_emission": nowdate(), **valeurs})
	doc.insert(ignore_permissions=True)
	return doc


def _verifier_moyen(moyen):
	if moyen not in [m["moyen"] for m in moyens_disponibles()]:
		frappe.throw(_("Ce moyen de paiement n'est pas proposé."))


# ---------------------------------------------------------------------- #
#  Étudiant, enseignant, candidat
# ---------------------------------------------------------------------- #
@frappe.whitelist()
def options():
	return {"moyens": moyens_disponibles()}


@frappe.whitelist()
def generer_ticket(echeance, moyen, montant=None, etablissement_financier=None):
	"""Étudiant connecté : ticket pour une de ses échéances (par défaut, le reste à payer)."""
	from udshed.api.etudiant import _mon_etudiant

	s = _mon_etudiant()
	e = frappe.db.get_value("Echeance Etudiant", echeance, ["student", "reste", "academic_year"], as_dict=True)
	if not e or e.student != s.name:
		frappe.throw(_("Échéance introuvable."), frappe.PermissionError)
	if flt(e.reste) <= 0:
		frappe.throw(_("Cette échéance est déjà soldée."))
	_verifier_moyen(moyen)
	raison = "Pénalité disciplinaire" if frappe.db.exists("Mesure Disciplinaire", {"echeance": echeance}) else "Frais de scolarité"
	doc = _creer(type_payeur="Étudiant", student=s.name, echeance=echeance, academic_year=e.academic_year,
				 raison=raison, montant=flt(montant) or flt(e.reste), moyen=moyen,
				 etablissement_financier=etablissement_financier or None)
	return {"name": doc.name, "code": doc.code}


@frappe.whitelist()
def mes_tickets():
	from udshed import perimetre_hooks

	cond = {"student": frappe.db.get_value("Student", {"utilisateur": frappe.session.user}, "name") or "∅"}
	teacher = perimetre_hooks._teacher_de(frappe.session.user)
	tickets = frappe.get_all("Ticket Paiement", filters=cond,
							 fields=["name", "code", "raison", "libelle", "montant", "moyen", "statut", "date_emission",
									 "date_limite"], order_by="creation desc", limit=50)
	if teacher:
		tickets += frappe.get_all("Ticket Paiement", filters={"teacher": teacher},
								  fields=["name", "code", "raison", "libelle", "montant", "moyen", "statut",
										  "date_emission", "date_limite"], order_by="creation desc", limit=50)
	return {"tickets": tickets, "moyens": moyens_disponibles()}


@frappe.whitelist()
def generer_ticket_enseignant(raison, montant, moyen, libelle=None, etablissement_financier=None):
	from udshed import perimetre_hooks

	teacher = perimetre_hooks._teacher_de(frappe.session.user)
	if not teacher:
		frappe.throw(_("Aucune fiche enseignant n'est liée à votre compte."), frappe.PermissionError)
	_verifier_moyen(moyen)
	doc = _creer(type_payeur="Enseignant", teacher=teacher, raison=raison or "Autre", libelle=libelle,
				 montant=flt(montant), moyen=moyen, etablissement_financier=etablissement_financier or None)
	return {"name": doc.name, "code": doc.code}


def _jeton_ticket(ticket):
	from udshed.utils import securite

	return securite.signer("ticket", ticket)


@frappe.whitelist(allow_guest=True)
def generer_ticket_candidat(numero_dossier, nom_candidat, moyen, jeton=None):
	"""Candidat (page « Mon dossier », sans compte) : ticket des frais de dossier de sa campagne."""
	from udshed.api.inscription import _get_dossier

	dossier = _get_dossier((numero_dossier or "").strip().upper(), nom_candidat)
	if not dossier:
		frappe.throw(_("Numéro de dossier ou nom incorrect."))
	from udshed.utils import pieces_candidature

	pieces_candidature.verifier_jeton(jeton, dossier.name)
	_verifier_moyen(moyen)
	existant = frappe.db.get_value("Ticket Paiement", {"candidat": dossier.name, "statut": "Émis",
													   "raison": "Frais de dossier de candidature", "moyen": moyen},
								   ["name", "code"], as_dict=True)
	if existant:
		return {"name": existant.name, "code": existant.code, "jeton": _jeton_ticket(existant.name)}
	campagne = frappe.db.get_value("Session Inscription Candidate", dossier.name, "session_inscription")
	frais = flt(frappe.db.get_value("Session Inscription", campagne, "frais_dossier")) if campagne else 0
	if frais <= 0:
		frappe.throw(_("Aucun frais de dossier n'est fixé pour cette campagne : contactez la scolarité."))
	doc = _creer(type_payeur="Candidat", candidat=dossier.name, raison="Frais de dossier de candidature",
				 montant=frais, moyen=moyen)
	return {"name": doc.name, "code": doc.code, "jeton": _jeton_ticket(doc.name)}


# ---------------------------------------------------------------------- #
#  Service financier
# ---------------------------------------------------------------------- #
MODE_PAIEMENT = {"Orange Money": "Orange Money", "MTN Mobile Money": "MTN Mobile Money", "Banque": "Banque",
				 "Microfinance": "Microfinance", "Espèces": "Espèces"}


@frappe.whitelist()
def encaisser(ticket, date_paiement=None, reference_transaction=None, montant=None):
	if frappe.session.user != "Administrator" and not (_roles() & ROLES_FINANCES):
		frappe.throw(_("L'encaissement est réservé au service financier."), frappe.PermissionError)
	doc = frappe.get_doc("Ticket Paiement", ticket)
	if doc.statut != "Émis":
		frappe.throw(_("Ce ticket est {0} : il ne peut plus être encaissé.").format(doc.statut))
	recu = flt(montant) or flt(doc.montant)
	if recu <= 0:
		frappe.throw(_("Le montant reçu doit être positif."))
	date_paiement = date_paiement or nowdate()
	paiement = None
	if doc.type_payeur == "Étudiant" and doc.echeance:
		p = frappe.get_doc({"doctype": "Paiement Etudiant", "student": doc.student, "echeance": doc.echeance,
							"academic_year": doc.academic_year, "montant": recu, "date_paiement": date_paiement,
							"mode": MODE_PAIEMENT.get(doc.moyen, "Autre"), "reference": reference_transaction or doc.code,
							"etablissement_financier": doc.etablissement_financier, "ticket": doc.name})
		p.insert(ignore_permissions=True)
		paiement = p.name
	doc.db_set({"statut": "Payé", "date_paiement": date_paiement, "reference_transaction": reference_transaction or "",
				"montant_recu": recu, "paiement": paiement, "encaisse_par": frappe.session.user})
	if doc.type_payeur == "Candidat" and doc.candidat:
		frappe.get_doc("Session Inscription Candidate", doc.candidat).add_comment(
			"Comment", _("Frais de dossier payés : ticket {0} ({1}).").format(doc.code, doc.moyen))
	if not paiement:  # le paiement d'un étudiant prévient déjà (paiement_recu)
		dest = _destinataire(doc)
		if dest:
			emettre("ticket_encaisse", [dest], _("Paiement reçu : ticket {0}").format(doc.code),
					_("{0} — {1}").format(doc.raison, frappe.format(recu, {"fieldtype": "Currency"})),
					reference=("Ticket Paiement", doc.name), cle=doc.name)
	return {"statut": "Payé", "paiement": paiement}


def _destinataire(doc):
	if doc.student:
		s = frappe.db.get_value("Student", doc.student, ["utilisateur", "email", "phone"], as_dict=True) or {}
		return {"user": s.get("utilisateur"), "email": s.get("email"), "phone": s.get("phone")}
	if doc.teacher:
		t = frappe.db.get_value("Teacher", doc.teacher, ["user", "email", "phone"], as_dict=True) or {}
		return {"user": t.get("user"), "email": t.get("email"), "phone": t.get("phone")}
	if doc.candidat:
		c = frappe.db.get_value("Session Inscription Candidate", doc.candidat, ["email", "phone"], as_dict=True) or {}
		return {"email": c.get("email"), "phone": c.get("phone")}
	return None


@frappe.whitelist()
def annuler(ticket):
	doc = frappe.get_doc("Ticket Paiement", ticket)
	proprietaire = perimetre_proprietaire(doc)
	if not (proprietaire or frappe.session.user == "Administrator" or _roles() & ROLES_FINANCES):
		frappe.throw(_("Accès refusé."), frappe.PermissionError)
	if doc.statut != "Émis":
		frappe.throw(_("Seul un ticket émis peut être annulé."))
	doc.db_set("statut", "Annulé")
	return {"statut": "Annulé"}


def perimetre_proprietaire(doc):
	from udshed import perimetre_hooks

	user = frappe.session.user
	return bool((doc.student and frappe.db.get_value("Student", doc.student, "utilisateur") == user)
				or (doc.teacher and doc.teacher == perimetre_hooks._teacher_de(user)))


@si_module("finances")
def expirer_tickets(jour=None):
	jour = getdate(jour or nowdate())
	noms = frappe.get_all("Ticket Paiement", filters={"statut": "Émis", "date_limite": ["<", jour]}, pluck="name")
	for nom in noms:
		frappe.db.set_value("Ticket Paiement", nom, "statut", "Expiré")
	return len(noms)


# ---------------------------------------------------------------------- #
#  Impression
# ---------------------------------------------------------------------- #
def contexte(doc):
	from udshed.utils.actes import date_longue, en_lettres, montant

	devise = frappe.db.get_single_value("Udshed Setting", "devise")
	return {
		"reference": doc.code,
		"annee": doc.academic_year or "",
		"payeur": frappe._dict(nom=doc.nom_payeur, numero=doc.numero_payeur or "", type=doc.type_payeur,
							   telephone=doc.telephone or ""),
		"ticket": frappe._dict(
			code=doc.code, numero=doc.name, raison=doc.raison, libelle=doc.libelle or "", montant=montant(doc.montant, devise),
			montant_lettres=en_lettres(doc.montant, devise), moyen=doc.moyen,
			etablissement_financier=doc.etablissement_financier or "", instructions=instructions(doc.moyen),
			date_emission=date_longue(doc.date_emission), date_limite=date_longue(doc.date_limite), statut=doc.statut,
			reference_transaction=doc.reference_transaction or "",
			date_paiement=date_longue(doc.date_paiement) if doc.date_paiement else ""),
	}


@frappe.whitelist(allow_guest=True)
def telecharger(ticket, jeton=None):
	from udshed.utils import documents, securite

	doc = frappe.get_doc("Ticket Paiement", ticket)
	autorise = (frappe.session.user == "Administrator" or _roles() & ROLES_LECTURE or perimetre_proprietaire(doc)
				or (jeton and doc.candidat and securite.verifier_signature(jeton, "ticket", doc.name)))
	if not autorise:
		frappe.throw(_("Accès refusé."), frappe.PermissionError)
	documents.imprimer("Ticket de paiement", contexte(doc), f"Ticket-{doc.code}.pdf")
