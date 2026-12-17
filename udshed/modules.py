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
			"udshed.api.concours_resultats", "udshed.api.inscription", "udshed.udshed.page.avis_candidatures",
			"udshed.udshed.page.consultation_candidatures", "udshed.udshed.page.gestion_concours",
			"udshed.udshed.web_form.candidature", "udshed.utils.campagne", "udshed.utils.pieces_candidature",
		),
		pages=("avis-candidatures", "consultation-candidatures", "gestion-concours", "saisie-notes-concours"),
		web=("candidature", "inscription-form", "mon-dossier"),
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
			"udshed.api.planning_period", "udshed.api.planning_saisie", "udshed.udshed.page.appel_en_seance",
			"udshed.udshed.page.evenements", "udshed.udshed.page.planning_academique", "udshed.utils.assiduite",
			"udshed.utils.cahier_texte", "udshed.utils.evenements", "udshed.utils.materiel", "udshed.utils.pointage",
		),
		pages=("appel-en-seance", "evenements", "planning-academique"),
		web=("planning_pdf",),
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
	),
	"partenariats": dict(
		nom="Partenariats enseignants",
		prerequis=("planning",),
		doctypes=(
			"Convention Vacation", "Document Enseignant", "Financial Payment Grade Config", "Piece Enseignant",
			"Piece Enseignant Exigee", "Teacher Academic Contract",
		),
		python=(
			"udshed.api.documents_enseignant", "udshed.api.generate_teacher_doc",
			"udshed.udshed.page.mes_documents_enseignant", "udshed.udshed.page.partenariats_enseignants",
			"udshed.utils.dossier_enseignant", "udshed.utils.vacations",
		),
		pages=("mes-documents-enseignant", "partenariats-enseignants"),
		web=(),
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
	),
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


def modules_actifs():
	"""Modules optionnels actifs sur ce site, prérequis compris."""
	from udshed.licence import modules_autorises

	autorises = set(modules_autorises())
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
