# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Événements académiques : conférences, sorties scolaires, jours fériés, etc.

Un événement peut concerner toute l'école ou une filière/niveau donné, et peut demander
une inscription des étudiants (avec une capacité limitée ou non). L'occupation du planning
(classes, salles, horaires) est définie dans udshed.utils.evenements.
"""

from collections import Counter

import frappe
from frappe import _
from frappe.utils import getdate, now_datetime, nowdate

from udshed.utils import evenements as occupation

STATUTS_PARTICIPATION_ACTIFS = ("Inscrit", "Présent")


def _mon_etudiant():
	from udshed.api.etudiant import _mon_etudiant as moi

	return moi()


def _places_prises(evenement):
	return frappe.db.count(
		"Participation Evenement", {"evenement": evenement, "statut": ["in", list(STATUTS_PARTICIPATION_ACTIFS)]}
	)


def _annee_de_reference(student):
	"""Année académique qui fait foi pour la fiche Student de l'étudiant.

	L'année courante du réglage si elle est renseignée ; sinon l'année marquée
	courante ; sinon sa réinscription la plus récente. None si aucune n'est connue.
	"""
	annee = frappe.db.get_single_value("Udshed Setting", "current_year")
	if annee:
		return annee
	lignes = frappe.get_all("Academic Year", filters={"is_current_year": 1}, pluck="name", limit=1)
	if lignes:
		return lignes[0]
	lignes = frappe.get_all(
		"Academic Reregistration",
		filters={"student": student.name},
		pluck="academic_year",
		order_by="academic_year desc",
		limit=1,
	)
	return lignes[0] if lignes else None


def _classe_pour_annee(student, academic_year):
	"""Filière/niveau de l'étudiant pour l'année de l'événement.

	La réinscription de cette année-là fait foi (l'étudiant peut changer de
	niveau). Sans réinscription, on ne se rabat sur la fiche Student que pour
	l'année de référence : projeter la classe actuelle sur une année future
	inscrirait l'étudiant à des événements qu'il ne suivra peut-être pas.
	"""
	from udshed.utils.stages import niveau_de

	reg = None
	if academic_year:
		reg = frappe.db.get_value(
			"Academic Reregistration",
			{"student": student.name, "academic_year": academic_year},
			["filiere", "niveau"],
			as_dict=True,
		)
	if reg and reg.filiere:
		return reg.filiere, niveau_de(reg.filiere, reg.niveau)

	reference = _annee_de_reference(student)
	if not academic_year or not reference or academic_year == reference:
		return student.filiere, niveau_de(student.filiere, student.niveau_actuel)
	return None, None


@frappe.whitelist()
def a_venir():
	"""Événements non passés qui concernent l'étudiant connecté (sa filière/niveau, ou toute
	l'école), avec son statut d'inscription le cas échéant."""
	s = _mon_etudiant()
	aujourdhui = getdate(nowdate())
	tous = frappe.get_all(
		"Evenement",
		filters={"statut": "Planifié"},
		fields=["name", "titre", "type_evenement", "date_debut", "date_fin", "lieu", "description",
				"academic_year", "inscription_requise", "capacite", "portee", "journee_entiere", "heure_debut", "heure_fin"],
		order_by="date_debut asc",
	)
	occupation.completer(tous)
	mes_participations = {
		p.evenement: p.statut
		for p in frappe.get_all("Participation Evenement", filters={"student": s.name}, fields=["evenement", "statut"])
	}
	prises = Counter()
	if tous:
		prises = Counter(
			p.evenement
			for p in frappe.get_all(
				"Participation Evenement",
				filters={"evenement": ["in", [ev.name for ev in tous]],
						 "statut": ["in", list(STATUTS_PARTICIPATION_ACTIFS)]},
				fields=["evenement"],
			)
		)
	classes = {}
	resultat = []
	for ev in tous:
		fin = getdate(ev.date_fin or ev.date_debut)
		if fin < aujourdhui:
			continue
		if ev.academic_year not in classes:
			classes[ev.academic_year] = _classe_pour_annee(s, ev.academic_year)
		filiere, niveau = classes[ev.academic_year]
		if not occupation.concerne(ev, filiere, niveau):
			continue
		occupations = prises.get(ev.name, 0) if ev.inscription_requise else 0
		resultat.append({
			"name": ev.name, "titre": ev.titre, "type_evenement": ev.type_evenement,
			"date_debut": ev.date_debut, "date_fin": ev.date_fin, "horaire": occupation.libelle_horaire(ev),
			"lieu": occupation.libelle_lieu(ev), "description": ev.description,
			"intervenants": occupation.noms_intervenants(ev),
			"titre_intervenants": occupation.INTERVENANTS.get(ev.type_evenement, ""),
			"inscription_requise": ev.inscription_requise,
			"mon_statut": mes_participations.get(ev.name),
			"places_restantes": (ev.capacite - occupations) if (ev.inscription_requise and ev.capacite) else None,
			"complet": bool(ev.inscription_requise and ev.capacite and occupations >= ev.capacite),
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
	filiere, niveau = _classe_pour_annee(s, ev.academic_year)
	if not occupation.concerne(ev, filiere, niveau):
		frappe.throw(_("Cet événement ne concerne pas votre classe."))

	# Sérialise les inscriptions concurrentes : la capacité ne peut pas être dépassée.
	frappe.db.get_value("Evenement", evenement, "name", for_update=True)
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
