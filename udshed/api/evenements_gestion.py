# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Gestion des événements côté personnel : calendrier, participants, inscription
d'une classe et pointage des présences (page « Événements »)."""

import frappe
from frappe import _
from frappe.utils import getdate, now_datetime, nowdate

from udshed.api.evenements import STATUTS_PARTICIPATION_ACTIFS, _places_prises
from udshed.utils.stages import libelle_niveau

STATUTS = ("Inscrit", "Présent", "Absent", "Désisté")


def _verifier_lecture():
	if not frappe.has_permission("Evenement", "read"):
		frappe.throw(_("Accès réservé au personnel."), frappe.PermissionError)


def _verifier_gestion():
	if not frappe.has_permission("Evenement", "write"):
		frappe.throw(_("Vous n'avez pas le droit de modifier les événements."), frappe.PermissionError)


def _compteurs(noms):
	compteurs = {nom: {"inscrits": 0, "presents": 0, "absents": 0, "desistes": 0} for nom in noms}
	if not noms:
		return compteurs
	for ligne in frappe.get_all(
		"Participation Evenement",
		filters={"evenement": ["in", noms]},
		fields=["evenement", "statut"],
	):
		c = compteurs[ligne.evenement]
		if ligne.statut in STATUTS_PARTICIPATION_ACTIFS:
			c["inscrits"] += 1
		if ligne.statut == "Présent":
			c["presents"] += 1
		elif ligne.statut == "Absent":
			c["absents"] += 1
		elif ligne.statut == "Désisté":
			c["desistes"] += 1
	return compteurs


def _enrichi(ev, compteur):
	capacite = ev.get("capacite") or 0
	return {
		**ev,
		"filiere_label": frappe.db.get_value("Field of study", ev.get("filiere"), "name_of_field") if ev.get("filiere") else "",
		"niveau_label": libelle_niveau(ev.get("niveau")) if ev.get("niveau") else "",
		**compteur,
		"places_restantes": max(capacite - compteur["inscrits"], 0) if capacite else None,
		"complet": bool(capacite and compteur["inscrits"] >= capacite),
	}


@frappe.whitelist()
def liste(annee=None, type_evenement=None, statut=None, periode=None):
	_verifier_lecture()
	annees = frappe.get_all("Academic Year", pluck="name", order_by="name desc")
	courante = frappe.db.get_single_value("Udshed Setting", "current_year") or (annees[0] if annees else "")
	# annee=None : année courante par défaut ; annee="" : toutes les années.
	if annee is None:
		annee = courante
	filtres = {}
	if annee:
		filtres["academic_year"] = annee
	if type_evenement:
		filtres["type_evenement"] = type_evenement
	if statut:
		filtres["statut"] = statut
	evenements = frappe.get_all(
		"Evenement",
		filters=filtres,
		fields=["name", "academic_year", "type_evenement", "titre", "date_debut", "date_fin", "lieu",
				"filiere", "niveau", "inscription_requise", "capacite", "statut", "description"],
		order_by="date_debut asc, name asc",
	)
	aujourdhui = getdate(nowdate())
	if periode == "avenir":
		evenements = [e for e in evenements if getdate(e.date_fin or e.date_debut) >= aujourdhui]
	elif periode == "passes":
		evenements = [e for e in evenements if getdate(e.date_fin or e.date_debut) < aujourdhui]
	compteurs = _compteurs([e.name for e in evenements])
	return {
		"evenements": [_enrichi(e, compteurs[e.name]) for e in evenements],
		"annees": annees,
		"annee_courante": annee or "",
		"peut_gerer": bool(frappe.has_permission("Evenement", "write")),
		"aujourdhui": str(aujourdhui),
	}


@frappe.whitelist()
def detail(evenement):
	_verifier_lecture()
	ev = frappe.get_doc("Evenement", evenement)
	participations = frappe.get_all(
		"Participation Evenement",
		filters={"evenement": evenement},
		fields=["name", "student", "statut", "date_inscription"],
	)
	students = {}
	if participations:
		for s in frappe.get_all(
			"Student",
			filters={"name": ["in", [p.student for p in participations]]},
			fields=["name", "nom", "prenom", "matricule", "email", "filiere", "niveau_actuel"],
		):
			students[s.name] = s
	lignes = []
	for p in participations:
		s = students.get(p.student) or {}
		lignes.append({
			"name": p.name,
			"student": p.student,
			"matricule": s.get("matricule") or "",
			"nom_complet": " ".join(x for x in (s.get("nom"), s.get("prenom")) if x) or p.student,
			"email": s.get("email") or "",
			"filiere": s.get("filiere") or "",
			"niveau": s.get("niveau_actuel") or "",
			"statut": p.statut,
			"date_inscription": p.date_inscription,
		})
	lignes.sort(key=lambda ligne: (ligne["nom_complet"] or "").lower())
	return {
		"evenement": _enrichi(ev.as_dict(), _compteurs([ev.name])[ev.name]),
		"participants": lignes,
		"peut_gerer": bool(frappe.has_permission("Evenement", "write")),
	}


def _etudiants_de_classe(ev, filiere, niveau):
	filiere, niveau = str(filiere or ""), str(niveau or "")
	libelle = libelle_niveau(niveau)
	if not libelle:
		return []
	regs = frappe.get_all(
		"Academic Reregistration",
		filters={"academic_year": ev.academic_year, "filiere": filiere, "niveau": libelle},
		pluck="student",
	)
	if regs:
		return sorted(set(regs))
	return frappe.get_all("Student", filters={"filiere": filiere, "niveau_actuel": libelle}, pluck="name")


@frappe.whitelist(methods=["POST"])
def inscrire_classe(evenement, filiere, niveau):
	_verifier_gestion()
	ev = frappe.get_doc("Evenement", evenement)
	if ev.statut != "Planifié":
		frappe.throw(_("Cet événement est annulé."))
	if not ev.inscription_requise:
		frappe.throw(_("Cet événement ne demande pas d'inscription."))
	filiere, niveau = str(filiere or ""), str(niveau or "")
	if ev.filiere and str(ev.filiere) != filiere:
		frappe.throw(_("Cet événement ne concerne pas cette filière."))
	if ev.niveau and str(ev.niveau) != niveau:
		frappe.throw(_("Cet événement ne concerne pas ce niveau."))
	etudiants = _etudiants_de_classe(ev, filiere, niveau)
	if not etudiants:
		frappe.throw(_("Aucun étudiant dans cette classe pour l'année {0}.").format(ev.academic_year))

	frappe.db.get_value("Evenement", evenement, "name", for_update=True)
	existantes = {
		p.student: p
		for p in frappe.get_all(
			"Participation Evenement",
			filters={"evenement": evenement},
			fields=["name", "student", "statut"],
		)
	}
	a_inscrire = []
	for student in etudiants:
		existante = existantes.get(student)
		if existante and existante.statut in STATUTS_PARTICIPATION_ACTIFS:
			continue
		a_inscrire.append((student, existante))

	if ev.capacite:
		places = ev.capacite - _places_prises(evenement)
		if len(a_inscrire) > places:
			frappe.throw(_("Capacité insuffisante : {0} place(s) pour {1} étudiant(s).")
						 .format(max(places, 0), len(a_inscrire)))

	for student, existante in a_inscrire:
		if existante:
			doc = frappe.get_doc("Participation Evenement", existante.name)
		else:
			doc = frappe.get_doc({"doctype": "Participation Evenement", "evenement": evenement, "student": student})
		doc.statut = "Inscrit"
		doc.date_inscription = now_datetime()
		if doc.is_new():
			doc.insert(ignore_permissions=True)
		else:
			doc.save(ignore_permissions=True)
	return {"inscrits": len(a_inscrire), "deja": len(etudiants) - len(a_inscrire)}


@frappe.whitelist(methods=["POST"])
def marquer_presences(evenement, statuts):
	_verifier_gestion()
	donnees = frappe.parse_json(statuts) if isinstance(statuts, str) else statuts
	existantes = {
		p.student: p.name
		for p in frappe.get_all(
			"Participation Evenement",
			filters={"evenement": evenement},
			fields=["name", "student"],
		)
	}
	for ligne in donnees or []:
		statut = ligne.get("statut")
		if statut not in STATUTS:
			frappe.throw(_("Statut de présence invalide : {0}").format(statut))
		nom = existantes.get(ligne.get("student"))
		if not nom:
			frappe.throw(_("L'étudiant {0} n'est pas inscrit à cet événement.").format(ligne.get("student")))
		frappe.db.set_value("Participation Evenement", nom, "statut", statut)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def basculer_annulation(evenement):
	_verifier_gestion()
	doc = frappe.get_doc("Evenement", evenement)
	doc.statut = "Planifié" if doc.statut == "Annulé" else "Annulé"
	doc.save()
	return {"statut": doc.statut}


@frappe.whitelist()
def exporter(evenement):
	_verifier_lecture()
	donnees = detail(evenement)
	lignes = [["Matricule", "Étudiant", "Statut", "Inscrit le", "Email"]]
	for p in donnees["participants"]:
		lignes.append([p["matricule"], p["nom_complet"], p["statut"], p["date_inscription"] or "", p["email"]])
	from frappe.utils.csvutils import to_csv

	frappe.response["filename"] = f"participants_{evenement}.csv"
	frappe.response["filecontent"] = to_csv(lignes)
	frappe.response["type"] = "download"
