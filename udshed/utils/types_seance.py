# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Types de séance du planning : source unique des libellés et normalisation.

L'application utilise deux vocabulaires, volontairement conservés : ce sont les
options des champs `Select` et ils sont comparés tels quels ailleurs.

- vocabulaire « planning » (`Planning Item.type`, `Session Examen`) :
  « Cours Magistral (CM) », « Traveaux Pratiques (TP) », « Traveaux Dirigés (TD) »,
  « Controlle Continue (CC) », « Examen de session normal », « Examen de rattrapage »,
  « Travail Personnel (TPE) ».
- vocabulaire « grille » (`Course Teacher Item.type_de_cours`) :
  « Cours Magistral (CM) », « Travaux Pratique (TP) », « Travaux Dirigés (TD) ».

Ne pas renommer les libellés officiels : `normaliser_planning` / `normaliser_grille`
ramènent seulement les variantes connues (données anciennes, saisies manuelles,
import) vers le libellé canonique de leur vocabulaire.
"""

CM = "Cours Magistral (CM)"
TP = "Traveaux Pratiques (TP)"
TD = "Traveaux Dirigés (TD)"
CC = "Controlle Continue (CC)"
EXAMEN_NORMAL = "Examen de session normal"
EXAMEN_RATTRAPAGE = "Examen de rattrapage"
TPE = "Travail Personnel (TPE)"
STAGE = "Stage"

CM_GRILLE = "Cours Magistral (CM)"
TP_GRILLE = "Travaux Pratique (TP)"
TD_GRILLE = "Travaux Dirigés (TD)"

# Libellés effectivement proposés / stockés par champ.
TYPES_PLANNING = (CM, TP, TD, CC, EXAMEN_NORMAL, EXAMEN_RATTRAPAGE, TPE, STAGE)
TYPES_GRILLE = (CM_GRILLE, TP_GRILLE, TD_GRILLE)
TYPES_EVALUATION = (CC, EXAMEN_NORMAL, EXAMEN_RATTRAPAGE)

# Types « de cours » (hors évaluations) : avancement horaire et duplication.
PROGRESS_TYPES = frozenset({CM, TP, TD, TP_GRILLE, TD_GRILLE})
TYPES_COURS = frozenset({CM, TP, TD, TPE, STAGE, TP_GRILLE, TD_GRILLE})

# Libellé -> code court (emails, récapitulatifs, listes).
TYPES_COURTS = {
	CM: "CM",
	"Cours": "CM",
	CM_GRILLE: "CM",
	TP: "TP",
	TP_GRILLE: "TP",
	TD: "TD",
	TD_GRILLE: "TD",
	CC: "CC",
	EXAMEN_NORMAL: "Examen",
	EXAMEN_RATTRAPAGE: "Rattrapage",
	TPE: "TPE",
	STAGE: "Stage",
}

# Libellé -> code CSS (PDF du planning, cartes de l'interface).
CSS_PAR_TYPE = {
	CM: "cm",
	"Cours": "cm",
	CM_GRILLE: "cm",
	TP: "tp",
	TP_GRILLE: "tp",
	TD: "td",
	TD_GRILLE: "td",
	CC: "cc",
	EXAMEN_NORMAL: "exam",
	EXAMEN_RATTRAPAGE: "exam",
	TPE: "tpe",
	STAGE: "stage",
}

# Variantes connues ramenées au libellé « planning ».
ALIASES_PLANNING = {
	"Travaux Pratique (TP)": TP,
	"Travaux Pratiques (TP)": TP,
	"Travaux Dirigés (TD)": TD,
	"Controle Continu (CC)": CC,
	"Contrôle Continu (CC)": CC,
	"CM": CM,
	"TD": TD,
	"TP": TP,
	"CC": CC,
	"Stage SMSB": STAGE,
}

# Variantes connues ramenées au libellé « grille ».
ALIASES_GRILLE = {
	"Traveaux Pratiques (TP)": TP_GRILLE,
	"Travaux Pratiques (TP)": TP_GRILLE,
	"Traveaux Dirigés (TD)": TD_GRILLE,
}


def normaliser_planning(type_seance):
	"""Renvoie le libellé « planning » canonique d'un type de séance."""
	if not type_seance:
		return type_seance
	valeur = str(type_seance).strip()
	return ALIASES_PLANNING.get(valeur, valeur)


def normaliser_grille(type_de_cours):
	"""Renvoie le libellé « grille » canonique d'un type de cours."""
	if not type_de_cours:
		return type_de_cours
	valeur = str(type_de_cours).strip()
	return ALIASES_GRILLE.get(valeur, valeur)


def est_tpe(type_seance):
	"""Séance de travail personnel : ni enseignant ni salle à réserver."""
	return bool(type_seance) and "TPE" in str(type_seance)


def est_stage(type_seance):
	"""Séance de stage : programmée sans enseignant (ni salle à réserver)."""
	return normaliser_planning(type_seance) == STAGE


def sans_enseignant(type_seance):
	"""Type de séance qui ne requiert aucun enseignant (TPE ou stage)."""
	return est_tpe(type_seance) or est_stage(type_seance)


def code_court(type_seance):
	"""Code court d'un type (« TP », « CC », « Examen »…), sinon le libellé tel quel."""
	return TYPES_COURTS.get(type_seance, type_seance or "")


def css(type_seance, defaut="cm"):
	"""Code CSS d'un type de séance pour le rendu (PDF, cartes)."""
	return CSS_PAR_TYPE.get(type_seance, defaut)
