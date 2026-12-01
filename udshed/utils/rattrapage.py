"""Admissibilité au rattrapage d'une matière.

Règle LMD (compensation par unité) : un étudiant passe le rattrapage d'une matière si, à l'issue de la
session NORMALE,
  - sa note de la matière est inférieure au seuil de validation de son cycle (ou incomplète : absent,
    note manquante), ET
  - l'unité (UE) qui contient la matière n'est pas validée (une unité validée par compensation ou par le
    jury rend toutes ses matières acquises).
Une matière rattachée à aucune unité suit seulement la première condition.
"""

import frappe

from udshed.grade_calculation import get_seuil_validation, get_student_cycle

TYPE_NORMALE = "Examen de session normal"


def _niveau_id(filiere, niveau):
	from udshed.api.resultat_ue import _niveau_name

	return _niveau_name(filiere, niveau)


def eligibilite(student, teaching_unit, academic_year, semestre, filiere=None, niveau=None, _cache=None):
	"""{eligible: bool, raison: str} pour un étudiant et une matière."""
	from udshed.api.resultat_ue import _meilleure_note, calculer_ue_etudiant, get_ues_de_matiere

	niveau_id = _niveau_id(filiere, niveau)
	semestre_matiere = frappe.db.get_value("Teaching Unit", teaching_unit, "semestre")
	note = _meilleure_note(student, teaching_unit, academic_year, semestre, filiere, niveau_id,
						   semestre_matiere=semestre_matiere, types=(TYPE_NORMALE,))
	seuil = get_seuil_validation(get_student_cycle(student))
	if note and note["note_pct"] >= seuil:
		return frappe._dict(eligible=False, raison="matiere_validee")

	unite = get_ues_de_matiere(teaching_unit)
	if unite:
		cle = (student, unite)
		cache = _cache if _cache is not None else {}
		if cle not in cache:
			res = calculer_ue_etudiant(student, unite, academic_year, semestre, filiere, niveau_id,
									   types=(TYPE_NORMALE,))
			cache[cle] = bool(res and res.get("statut") == "Validé")
		if cache[cle]:
			return frappe._dict(eligible=False, raison="unite_validee")
	return frappe._dict(eligible=True, raison="note_insuffisante" if note else "note_absente")


def eligibles(students, teaching_unit, academic_year, semestre, filiere=None, niveau=None):
	"""{student: bool} pour une liste d'étudiants."""
	cache = {}
	return {s: eligibilite(s, teaching_unit, academic_year, semestre, filiere, niveau, cache).eligible
			for s in students}


RAISONS = {
	"matiere_validee": "matière validée en session normale",
	"unite_validee": "unité validée (compensation ou jury)",
}
