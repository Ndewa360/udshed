# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Événements académiques : conférences, sorties scolaires, jours fériés, etc.

Un événement peut concerner toute l'école ou une filière/niveau donné, et peut demander
une inscription des étudiants (avec une capacité limitée ou non). Un jour férié bloque en
plus la programmation du planning ce jour-là (voir udshed.utils.planning_conflits).
"""

import frappe
from frappe import _
from frappe.utils import getdate, now_datetime, nowdate

STATUTS_PARTICIPATION_ACTIFS = ("Inscrit", "Présent")


def _mon_etudiant():
	from udshed.api.etudiant import _mon_etudiant as moi

	return moi()


def _concerne(evenement, filiere, niveau):
	return (not evenement.filiere or evenement.filiere == filiere) and (
		not evenement.niveau or evenement.niveau == niveau
	)


def _places_prises(evenement):
	return frappe.db.count(
		"Participation Evenement", {"evenement": evenement, "statut": ["in", list(STATUTS_PARTICIPATION_ACTIFS)]}
	)


def _ma_classe(student):
	from udshed.utils.stages import niveau_de

	return student.filiere, niveau_de(student.filiere, student.niveau_actuel)


@frappe.whitelist()
def a_venir():
	"""Événements non passés qui concernent l'étudiant connecté (sa filière/niveau, ou toute
	l'école), avec son statut d'inscription le cas échéant."""
	s = _mon_etudiant()
	filiere, niveau = _ma_classe(s)
	aujourdhui = getdate(nowdate())
	tous = frappe.get_all(
		"Evenement",
		filters={"statut": "Planifié"},
		fields=["name", "titre", "type_evenement", "date_debut", "date_fin", "lieu", "description",
				"inscription_requise", "capacite", "filiere", "niveau"],
		order_by="date_debut asc",
	)
	mes_participations = {
		p.evenement: p.statut
		for p in frappe.get_all("Participation Evenement", filters={"student": s.name}, fields=["evenement", "statut"])
	}
	resultat = []
	for ev in tous:
		fin = getdate(ev.date_fin or ev.date_debut)
		if fin < aujourdhui or not _concerne(ev, filiere, niveau):
			continue
		prises = _places_prises(ev.name) if ev.inscription_requise else 0
		resultat.append({
			"name": ev.name, "titre": ev.titre, "type_evenement": ev.type_evenement,
			"date_debut": ev.date_debut, "date_fin": ev.date_fin, "lieu": ev.lieu, "description": ev.description,
			"inscription_requise": ev.inscription_requise,
			"mon_statut": mes_participations.get(ev.name),
			"places_restantes": (ev.capacite - prises) if (ev.inscription_requise and ev.capacite) else None,
			"complet": bool(ev.inscription_requise and ev.capacite and prises >= ev.capacite),
		})
	return resultat


@frappe.whitelist()
def s_inscrire(evenement):
	"""Inscription de l'étudiant connecté à un événement qui le concerne."""
	s = _mon_etudiant()
	ev = frappe.get_doc("Evenement", evenement)
	if ev.statut != "Planifié":
		frappe.throw(_("Cet événement est annulé."))
	if not ev.inscription_requise:
		frappe.throw(_("Cet événement ne nécessite pas d'inscription."))
	fin = getdate(ev.date_fin or ev.date_debut)
	if fin < getdate(nowdate()):
		frappe.throw(_("Cet événement est déjà passé."))
	filiere, niveau = _ma_classe(s)
	if not _concerne(ev, filiere, niveau):
		frappe.throw(_("Cet événement ne concerne pas votre classe."))

	existante = frappe.db.get_value("Participation Evenement", {"evenement": evenement, "student": s.name}, "name")
	if existante:
		doc = frappe.get_doc("Participation Evenement", existante)
		if doc.statut in STATUTS_PARTICIPATION_ACTIFS:
			frappe.throw(_("Vous êtes déjà inscrit(e) à cet événement."))
	else:
		doc = frappe.get_doc({"doctype": "Participation Evenement", "evenement": evenement, "student": s.name})

	if ev.capacite and _places_prises(evenement) >= ev.capacite:
		frappe.throw(_("Cet événement est complet."))

	doc.statut = "Inscrit"
	doc.date_inscription = now_datetime()
	if doc.is_new():
		doc.insert(ignore_permissions=True)
	else:
		doc.save(ignore_permissions=True)
	return {"statut": doc.statut}


@frappe.whitelist()
def se_desister(evenement):
	"""Annule l'inscription de l'étudiant connecté : libère la place."""
	s = _mon_etudiant()
	nom = frappe.db.get_value("Participation Evenement", {"evenement": evenement, "student": s.name}, "name")
	if not nom:
		frappe.throw(_("Vous n'êtes pas inscrit(e) à cet événement."))
	frappe.db.set_value("Participation Evenement", nom, "statut", "Désisté")
	return {"statut": "Désisté"}
