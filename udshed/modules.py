# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Registre des modules d'Udshed (document docs/udshed_admin/02-decoupage-modules.md).

Le socle académique est toujours actif. Les six modules optionnels s'activent avec la licence
(`udshed.licence`) ; `module_actif("finances")` répond à la question partout dans le code.

Pour chaque module, le registre décrit ce qui lui appartient : DocTypes, modules Python (préfixes),
pages du desk et pages web. Les briques partagées (périmètres du planning, types de séance, jours,
créneaux, bâtiments et salles, moteur des modèles, calcul des acquis) restent dans le socle : les
fichiers ne sont pas déplacés, ils sont seulement rattachés ici.

Couper un module ne supprime jamais de données.
"""

SOCLE = "socle"

MODULES = {
	"admission": dict(
		nom="Admission et concours",
		prerequis=(),
		doctypes=(
			"Avis Candidature", "Candidat Concours", "Candidat Concours Note", "Candidat Concours Resultat",
			"ChildTable Choise Formation Inscription Candidat", "Choise Formation Diplome Inscription Candidat",
			"Concours", "Concours Epreuve", "Concours Filiere", "Piece Candidat", "Piece Candidature Exigee",
			"Session Inscription", "Session Inscription Candidate", "Session Inscription Filiere",
		),
		python=(
			"udshed.api.admission_dossier", "udshed.api.candidature", "udshed.api.concours",
			"udshed.api.concours_deliberation", "udshed.api.concours_finalisation", "udshed.api.concours_gestion",
			"udshed.api.concours_resultats", "udshed.udshed.page.avis_candidatures",
			"udshed.udshed.page.consultation_candidatures", "udshed.udshed.page.gestion_concours",
			"udshed.udshed.web_form.candidature", "udshed.utils.campagne", "udshed.utils.pieces_candidature",
			# api/inscription.py sert aussi le socle (liste des inscriptions) : seules ses fonctions de
			# finalisation par l'admis appartiennent à l'admission.
			"udshed.api.inscription.authentifier_et_inscrire", "udshed.api.inscription.get_candidat_infos",
			"udshed.api.inscription.get_grille_enseignement", "udshed.api.inscription.enregistrer_inscription",
		),
		pages=("avis-candidatures", "consultation-candidatures", "gestion-concours", "saisie-notes-concours"),
		web=("candidature", "inscription-form", "mon-dossier", "candidature-success"),
		notifications=(
			"admission_finalisation", "candidature_a_etudier", "candidature_avis", "candidature_coordination",
			"candidature_decision", "candidature_deposee", "concours_convocation", "concours_resultat",
			"piece_candidature_rejetee",
		),
		reglages=("s_pieces_cand", "email_candidature_sender_name", "email_candidature_subject"),
	),
	"planning": dict(
		nom="Planning et salles",
		prerequis=(),
		doctypes=(
			"Appel Seance", "Evenement", "Evenement Intervenant", "Evenement Public", "Evenement Salle",
			"Materiel Pedagogique", "Participation Evenement", "Planning Item", "Planning Materiel",
			"Planning Period", "Presence Etudiant", "Suivi Materiel",
		),
		python=(
			"udshed.api.evenements", "udshed.api.evenements_gestion", "udshed.api.planning_calendar",
			"udshed.api.planning_calendar_email", "udshed.api.planning_calendar_pdf", "udshed.api.planning_duplication",
			"udshed.api.planning_period", "udshed.api.planning_realignement", "udshed.api.planning_saisie",
			"udshed.udshed.page.appel_en_seance",
			"udshed.udshed.page.evenements", "udshed.udshed.page.planning_academique", "udshed.utils.assiduite",
			"udshed.utils.cahier_texte", "udshed.utils.evenements", "udshed.utils.materiel", "udshed.utils.pointage",
			"udshed.utils.realignement",
			# Planning de l'étudiant (espace étudiant).
			"udshed.api.consultation.mon_planning", "udshed.api.consultation.telecharger_mon_planning",
		),
		pages=("appel-en-seance", "evenements", "planning-academique"),
		web=("planning_pdf",),
		notifications=("absences_seuil", "cahier_texte_manquant", "seance_modifiee", "seances_hors_planning"),
		reglages=("section_planning_affichage", "envoi_planning_automatique", "seuil_absences", "rappel_cahier_texte_jours"),
	),
	"finances": dict(
		nom="Finances étudiantes",
		prerequis=(),
		doctypes=(
			"Demande Moratoire", "Echeance Etudiant", "Frais Scolarite", "Moyen Paiement", "Paiement Etudiant",
			"Ticket Paiement",
		),
		python=("udshed.utils.frais", "udshed.utils.moratoire", "udshed.utils.tickets"),
		pages=(),
		web=(),
		notifications=(
			"frais_echeance", "frais_impaye", "moratoire_decision", "moratoire_demande", "moratoire_non_respecte",
			"moratoire_rappel", "paiement_recu", "ticket_encaisse",
		),
		reglages=("section_frais", "s_tickets"),
	),
	"stages": dict(
		nom="Stages et soutenances",
		prerequis=(),
		doctypes=(
			"Convention Stage", "Convention Stage Filiere", "Entreprise Partenaire", "Membre Jury Soutenance",
			"Periode Stage", "Soutenance", "Stage Etudiant",
		),
		python=("udshed.api.stages", "udshed.udshed.page.stages_de_la_classe", "udshed.utils.stages"),
		pages=("stages-de-la-classe",),
		web=(),
		notifications=("soutenance_programmee", "stage_a_valider", "stage_decision"),
		reglages=("section_stages",),
	),
	"partenariats": dict(
		nom="Partenariats enseignants",
		prerequis=("planning",),
		doctypes=(
			"Convention Vacation", "Document Enseignant", "Financial Payment Grade Config", "Piece Enseignant",
			"Piece Enseignant Exigee", "Teacher Academic Contract",
			"Bareme Vacation", "Bareme Vacation Taux", "Bareme Vacation Prestation", "Prestation Vacation",
			"Lot Paiement Vacation", "Etat Vacation", "Etat Vacation Ligne", "Etat Vacation Prestation",
			"Etat Vacation Verification", "Etat Vacation Versement", "Etat Vacation Etape", "Acompte Vacation",
			"Demande Attestation Enseignement",
		),
		python=(
			"udshed.api.documents_enseignant",
			"udshed.udshed.page.mes_documents_enseignant", "udshed.udshed.page.partenariats_enseignants",
			"udshed.utils.dossier_enseignant", "udshed.utils.vacations", "udshed.utils.bareme_vacations",
			"udshed.utils.paiement_vacations", "udshed.utils.attestations_enseignement",
		),
		pages=("mes-documents-enseignant", "partenariats-enseignants"),
		web=(),
		notifications=("convention_disponible", "piece_enseignant_rejetee", "vacation_renouvellement",
					   "vacation_sans_convention", "vacation_etat_a_traiter", "vacation_etat_rejete",
					   "vacation_bon_pour_paiement", "vacation_versement", "vacation_reclamation",
					   "vacation_reclamation_reponse", "attestation_enseignement_demande",
					   "attestation_enseignement_a_signer", "attestation_enseignement_decision"),
		reglages=("section_vacations", "section_grades_vacations", "s_dossier_ens"),
	),
	"pilotage": dict(
		nom="Pilotage",
		prerequis=("planning",),
		doctypes=(),
		python=(
			"udshed.api.direction", "udshed.insight", "udshed.udshed.page.direction_academique",
			"udshed.udshed.page.insight_academique", "udshed.udshed.page.insight_financier",
			"udshed.udshed.page.ma_faculte",
		),
		pages=("direction-academique", "insight-academique", "insight-financier", "ma-faculte"),
		web=(),
		notifications=("resume_etablissement", "resume_faculte"),
		reglages=(),
	),
}

# Éléments qui demandent en plus un autre module (l'Insight financier lit les finances).
EXIGENCES = {
	"insight-financier": ("finances",),
	"udshed.udshed.page.insight_financier": ("finances",),
}

TOUS = tuple(MODULES)


def nom(code):
	return "Socle académique" if code == SOCLE else MODULES[code]["nom"]


def normaliser(codes):
	"""Liste de codes connus, dans l'ordre du registre. Accepte « a,b » ou une liste ; « tous » = tous."""
	if isinstance(codes, str):
		codes = [c.strip().lower() for c in codes.split(",") if c.strip()]
	codes = set(codes or ())
	if "tous" in codes:
		return list(TOUS)
	inconnus = codes - set(TOUS) - {SOCLE}
	if inconnus:
		raise ValueError("Modules inconnus : " + ", ".join(sorted(inconnus)))
	return [c for c in TOUS if c in codes]


def prerequis_manquants(codes):
	"""{module: [prérequis absents]} pour une liste de modules."""
	codes = set(codes)
	return {c: [p for p in MODULES[c]["prerequis"] if p not in codes]
			for c in codes if c in MODULES and any(p not in codes for p in MODULES[c]["prerequis"])}


def modules_coupes_en_test():
	"""Modules retirés pour toute une suite de tests (variable UDSHED_MODULES_COUPES, ex.
	« finances,stages »). Sans effet hors des tests, et ne peut que retirer des modules."""
	import os

	import frappe

	if not frappe.flags.in_test:
		return set()
	return {c.strip() for c in os.environ.get("UDSHED_MODULES_COUPES", "").split(",") if c.strip()}


def modules_actifs():
	"""Modules optionnels actifs sur ce site, prérequis compris."""
	from udshed.licence import modules_autorises

	autorises = set(modules_autorises()) - modules_coupes_en_test()
	actifs = []
	for code in TOUS:
		if code in autorises and all(p in autorises for p in MODULES[code]["prerequis"]):
			actifs.append(code)
	return actifs


def module_actif(code):
	"""Vrai si le module est utilisable ici. Le socle l'est toujours."""
	if code == SOCLE:
		return True
	if code not in MODULES:
		raise ValueError(f"Module inconnu : {code}")
	return code in modules_actifs()


def module_du_doctype(doctype):
	for code, m in MODULES.items():
		if doctype in m["doctypes"]:
			return code
	return SOCLE


def module_du_python(chemin):
	"""Module propriétaire d'un chemin Python (« udshed.api.concours.lister » → « admission »)."""
	for code, m in MODULES.items():
		for prefixe in m["python"]:
			if chemin == prefixe or chemin.startswith(prefixe + "."):
				return code
	return SOCLE


def module_de_la_page(page):
	for code, m in MODULES.items():
		if page in m["pages"]:
			return code
	return SOCLE


def module_de_la_route(route):
	"""Module d'une page web (« /candidature/new » → « admission »)."""
	premier = (route or "").strip("/").split("/", 1)[0]
	for code, m in MODULES.items():
		if premier in m["web"]:
			return code
	return SOCLE


def module_de_la_notification(regle):
	for code, m in MODULES.items():
		if regle in m["notifications"]:
			return code
	return SOCLE


def disponible(module, element=None):
	"""Vrai si `module` est actif et, pour un `element` (page, chemin Python) qui exige d'autres
	modules, si ceux-ci le sont aussi."""
	actifs = [SOCLE, *modules_actifs()]
	if module not in actifs:
		return False
	exiges = EXIGENCES.get(element) or ()
	if element and not exiges:
		exiges = next((v for k, v in EXIGENCES.items() if element.startswith(k + ".")), ())
	return all(e in actifs for e in exiges)


def tous_actifs():
	return len(modules_actifs()) == len(TOUS)


def reglages_masques():
	"""Champs, sections et onglets d'Udshed Setting des modules coupés."""
	actifs = modules_actifs()
	return [f for code, m in MODULES.items() if code not in actifs for f in m["reglages"]]


def si_module(code, defaut=None):
	"""Décorateur d'un appel facultatif : sans le module `code`, la fonction ne fait rien et renvoie
	`defaut` (tâche planifiée, réaction à un enregistrement, contrôle venu d'un autre module)."""
	import functools

	def deco(fn):
		@functools.wraps(fn)
		def appel(*args, **kwargs):
			if not module_actif(code):
				return defaut() if callable(defaut) else defaut
			return fn(*args, **kwargs)

		appel.module_udshed = code
		return appel

	return deco
