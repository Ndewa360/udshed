# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Admission sur dossier — quotas de places et liste d'attente par filière/niveau.

Contrairement au concours, il n'y a pas de classement algorithmique : la scolarité
décide à la main qui est accepté (bouton « Accepter » de la page « Consultation des
candidatures »). Le quota ne fait qu'arbitrer le moment où la place est accordée :
- s'il reste de la place (ou qu'aucun quota n'est configuré pour cette filière/
  niveau sur la Session Inscription : admission libre, comportement inchangé),
  « Accepter » pose directement « Accepté » ;
- sinon le dossier est mis en liste d'attente (FIFO, par ordre d'arrivée dans la
  file, pas de classement) et rappelé automatiquement dès qu'une place se libère
  (désistement, délai de finalisation dépassé — voir concours_finalisation.desister)
  ou à la demande (« Appeler la liste d'attente »).
"""

import frappe
from frappe import _
from frappe.utils import now_datetime

from udshed.api.concours import STATUT_LISTE_ATTENTE
from udshed.api.concours_deliberation import _changer_statut
from udshed.udshed.doctype.session_inscription_candidate.session_inscription_candidate import ROLES_DECISION
from udshed.utils import securite


def _exiger_decision(doc):
	securite.exiger_personnel()
	securite.exiger_permission("Session Inscription Candidate", "write", doc=doc)
	if not (set(frappe.get_roles()) & set(ROLES_DECISION)):
		frappe.throw(_("Action réservée à la scolarité."), frappe.PermissionError)


# --------------------------------------------------------------------------- #
#  Places occupées / en attente
#
#  Session Inscription Filiere.niveau (comme Concours Filiere.niveau) référence
#  l'identifiant brut de Field of study Level. Session Inscription Candidate.niveau
#  stocke plutôt son libellé (ex. « Licence 1 ») — déduit une fois à la création
#  (voir _deduire_filiere_niveau_des_choix). Les fonctions ci-dessous prennent donc
#  `niveau` comme l'identifiant brut (celui de Session Inscription Filiere) et
#  résolvent le libellé pour interroger Session Inscription Candidate.
# --------------------------------------------------------------------------- #
def _niveau_label(niveau):
	return frappe.db.get_value("Field of study Level", niveau, "level") if niveau else None


def _niveau_id(filiere, niveau_label):
	"""Résout le libellé stocké sur une candidature vers l'identifiant brut utilisé
	par les quotas."""
	if not (filiere and niveau_label):
		return None
	return frappe.db.get_value("Field of study Level", {"parent": filiere, "level": niveau_label}, "name")


def _quota(session_inscription, filiere, niveau):
	"""Places configurées pour cette filière/niveau sur la session, ou None
	(aucune ligne : pas de limite)."""
	if not (session_inscription and filiere and niveau):
		return None
	return frappe.db.get_value(
		"Session Inscription Filiere",
		{"parent": session_inscription, "filiere": filiere, "niveau": niveau},
		"places",
	)


def _places_occupees(session_inscription, filiere, niveau):
	niveau_label = _niveau_label(niveau)
	if not niveau_label:
		return 0
	return frappe.db.count(
		"Session Inscription Candidate",
		{
			"session_inscription": session_inscription, "filiere": filiere, "niveau": niveau_label,
			"mode_admission": "Dossier", "candidature_status": ["in", ("Accepté", "Inscrit")],
		},
	)


def _prochain_en_attente(session_inscription, filiere, niveau):
	"""Le plus ancien dossier en liste d'attente de cette filière/niveau."""
	niveau_label = _niveau_label(niveau)
	if not niveau_label:
		return []
	return frappe.get_all(
		"Session Inscription Candidate",
		{
			"session_inscription": session_inscription, "filiere": filiere, "niveau": niveau_label,
			"mode_admission": "Dossier", "candidature_status": STATUT_LISTE_ATTENTE,
		},
		pluck="name", order_by="status_updated_on asc", limit=1,
	)


@frappe.whitelist()
def resume_places(session_inscription):
	"""Places par filière/niveau configurées pour l'admission sur dossier de cette
	session : places, occupées, en attente. Filières sans quota configuré absentes
	(admission libre, rien à afficher)."""
	securite.exiger_personnel()
	securite.exiger_permission("Session Inscription Candidate", "read")
	from udshed.utils import perimetre

	resultat = []
	for r in frappe.get_all("Session Inscription Filiere", {"parent": session_inscription},
							["filiere", "niveau", "places"], order_by="idx asc"):
		if not perimetre.autorisee(r.filiere):
			continue
		niveau_label = _niveau_label(r.niveau)
		resultat.append({
			"filiere": r.filiere,
			"filiere_label": frappe.db.get_value("Field of study", r.filiere, "name_of_field") or r.filiere,
			"niveau": r.niveau,
			"niveau_label": niveau_label or r.niveau,
			"places": r.places,
			"occupees": _places_occupees(session_inscription, r.filiere, r.niveau),
			"en_attente": frappe.db.count("Session Inscription Candidate", {
				"session_inscription": session_inscription, "filiere": r.filiere, "niveau": niveau_label or "∅",
				"mode_admission": "Dossier", "candidature_status": STATUT_LISTE_ATTENTE,
			}) if niveau_label else 0,
		})
	return resultat


# --------------------------------------------------------------------------- #
#  Décision
# --------------------------------------------------------------------------- #
@frappe.whitelist()
def decider_acceptation(candidature, commentaire=None):
	"""Bouton « Accepter » d'un dossier (hors concours) : accepte si une place est
	libre, sinon met en liste d'attente — jamais de rejet pour ce seul motif.
	Renvoie le statut réellement appliqué."""
	from udshed.utils import pieces_candidature

	doc = frappe.get_doc("Session Inscription Candidate", candidature)
	_exiger_decision(doc)
	if doc.mode_admission == "Concours":
		frappe.throw(_("Ce dossier passe par un concours : utilisez « Gestion des concours »."))
	pieces_candidature.exiger_complet(doc)

	niveau = _niveau_id(doc.filiere, doc.niveau)
	quota = _quota(doc.session_inscription, doc.filiere, niveau)
	if quota is None or _places_occupees(doc.session_inscription, doc.filiere, niveau) < quota:
		doc.candidature_status = "Accepté"
		if commentaire:
			doc.status_comment = commentaire
		doc.status_updated_on = now_datetime()
		doc.save()
		return {"statut": "Accepté"}

	_changer_statut(doc.name, STATUT_LISTE_ATTENTE,
					commentaire=commentaire or _("Admission approuvée ; places complètes pour le moment."))
	return {"statut": STATUT_LISTE_ATTENTE}


def _completer_dossier(session_inscription, filiere, niveau):
	"""Sans contrôle de rôle : appelé par la scolarité (bouton), ou par le
	désistement (lui-même déclenché par le candidat depuis le portail, par la
	scolarité, ou par la tâche quotidienne d'expiration du délai)."""
	quota = _quota(session_inscription, filiere, niveau)
	promus = []
	while quota is None or _places_occupees(session_inscription, filiere, niveau) < quota:
		suivants = _prochain_en_attente(session_inscription, filiere, niveau)
		if not suivants:
			break
		cand = _changer_statut(suivants[0], "Accepté")
		promus.append({"candidat": cand.full_name, "name": cand.name})
	return {"promus": promus}


@frappe.whitelist()
def completer_liste_attente_dossier(session_inscription, filiere, niveau):
	"""Bouton « Appeler la liste d'attente » : pourvoit les places libres d'une
	filière/niveau en rappelant, dans l'ordre d'arrivée, les candidats en liste
	d'attente (après un désistement, une hausse du quota, ou à la demande)."""
	securite.exiger_personnel()
	securite.exiger_permission("Session Inscription Candidate", "write")
	if not (set(frappe.get_roles()) & set(ROLES_DECISION)):
		frappe.throw(_("Action réservée à la scolarité."), frappe.PermissionError)
	return _completer_dossier(session_inscription, filiere, niveau)


# --------------------------------------------------------------------------- #
#  E-mail « mis en liste d'attente » (dossier, sans concours)
# --------------------------------------------------------------------------- #
def envoyer_liste_attente_dossier(candidature):
	from udshed.notifications import emettre
	from udshed.udshed.doctype.session_inscription_candidate.session_inscription_candidate import (
		_get_sender,
		_nom_etablissement,
	)

	cand = frappe.get_doc("Session Inscription Candidate", candidature)
	filiere_label = frappe.db.get_value("Field of study", cand.filiere, "name_of_field") if cand.filiere else ""
	return bool(emettre(
		"candidature_decision",
		[{"email": cand.email, "phone": cand.phone}],
		_("Votre dossier est en liste d'attente - {0}").format(_nom_etablissement()),
		sender=_get_sender(),
		reference=("Session Inscription Candidate", cand.name),
		lien="/mon-dossier",
		template="dossier_liste_attente",
		args={
			"first_name": cand.first_name, "last_name": cand.last_name, "doc_name": cand.name,
			"filiere": filiere_label, "niveau": cand.niveau or "",
			"lien_admission": frappe.utils.get_url("/mon-dossier"),
		},
		now=True,
	))
