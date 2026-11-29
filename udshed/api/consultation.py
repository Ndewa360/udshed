# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Consultation, en lecture seule, de la grille d'enseignement et du planning de SA classe (espace étudiant).

Les données sont exactement celles des pages d'édition (udshed.api.teaching_grid.grille_classe et
udshed.api.planning_calendar.semaine_planning) : l'écran étudiant réutilise leurs composants d'affichage,
sans aucune action de modification. L'étudiant ne voit et ne télécharge que la classe à laquelle il est
inscrit pour l'année (réinscription de l'année, sinon inscription initiale).
"""

import io

import frappe
from frappe import _
from frappe.utils import getdate

SEMESTRES = ("Semestre 1", "Semestre 2")


def _etudiant():
	from udshed.api.etudiant import _mon_etudiant

	return _mon_etudiant()


def classe_etudiant(student, academic_year=None):
	"""{annee, filiere, filiere_label, faculte, niveau (ligne de la grille), niveau_label} de l'étudiant."""
	from udshed.api.etudiant import _annee_courante, _reinscription
	from udshed.api.inscription import _resolve_niveau_grid

	annee = academic_year or _annee_courante()
	r = _reinscription(student, annee)
	if r and r.academic_year == annee:
		filiere, niveau_label = r.filiere, r.niveau
	else:
		ia = frappe.db.get_value("Inscription Academique", {"matricule": student.matricule, "annee_academique": annee},
								 ["filiere", "classe"], as_dict=True) if student.matricule else None
		if ia:
			filiere, niveau_label = ia.filiere, ia.classe
		elif r:  # pas d'inscription pour l'année demandée : la plus récente
			annee, filiere, niveau_label = r.academic_year, r.filiere, r.niveau
		else:
			filiere, niveau_label = student.filiere, student.niveau_actuel
	niveau = _resolve_niveau_grid(filiere, niveau_label) if filiere else None
	return frappe._dict(annee=annee, filiere=filiere, niveau=niveau, niveau_label=niveau_label or "",
						filiere_label=frappe.db.get_value("Field of study", filiere, "name_of_field") or filiere or "",
						faculte=frappe.db.get_value("Field of study", filiere, "faculte") if filiere else None)


def _annees(student):
	annees = set(frappe.get_all("Academic Reregistration", filters={"student": student.name}, pluck="academic_year"))
	if student.matricule:
		annees.update(frappe.get_all("Inscription Academique", filters={"matricule": student.matricule},
									 pluck="annee_academique"))
	return sorted((a for a in annees if a), reverse=True)


# ---------------------------------------------------------------------- #
#  Grille d'enseignement
# ---------------------------------------------------------------------- #
def _grilles(classe):
	from udshed.api.teaching_grid import grille_classe

	return [{"semestre": s, **grille_classe(classe.annee, classe.faculte, classe.filiere, classe.niveau, s)}
			for s in SEMESTRES]


@frappe.whitelist()
def ma_grille(academic_year=None):
	"""Grilles des deux semestres de la classe de l'étudiant (format de la page d'édition)."""
	s = _etudiant()
	classe = classe_etudiant(s, academic_year)
	if not (classe.filiere and classe.niveau):
		return {"classe": classe, "annees": _annees(s), "semestres": []}
	return {"classe": classe, "annees": _annees(s), "semestres": _grilles(classe)}


@frappe.whitelist()
def exporter_ma_grille(academic_year=None):
	"""Excel de la grille de la classe : semestre 1 puis semestre 2, mêmes colonnes que la page d'édition."""
	s = _etudiant()
	classe = classe_etudiant(s, academic_year)
	if not (classe.filiere and classe.niveau):
		frappe.throw(_("Aucune classe n'est enregistrée pour vous cette année."))
	contenu = classeur_grille(classe, _grilles(classe))
	frappe.response["filename"] = "Grille-{0}-{1}-{2}.xlsx".format(
		frappe.db.get_value("Field of study", classe.filiere, "field_of_study_code") or classe.filiere,
		(classe.niveau_label or "").replace(" ", ""), classe.annee)
	frappe.response["filecontent"] = contenu
	frappe.response["type"] = "binary"


def classeur_grille(classe, grilles):
	"""Classeur Excel : en-tête de la classe, puis un bloc par semestre (UE surlignées, totaux)."""
	from openpyxl import Workbook
	from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

	from udshed.utils.etablissement import etablissement

	wb = Workbook()
	ws = wb.active
	ws.title = "Grille"
	colonnes = ["Code UE", "Code Cours", "Intitulés", "Crédits", "Type", "CM", "TD", "TP", "TPE", "Total", "Enseignants"]
	largeurs = [12, 14, 46, 9, 9, 7, 7, 7, 7, 8, 44]
	for i, l in enumerate(largeurs):
		ws.column_dimensions[chr(65 + i)].width = l
	fin = chr(64 + len(colonnes))
	bleu, ue_fond, entete_fond = "1F3C88", "AAC1D4", "F5F7FA"
	fin_trait = Side(style="thin", color="C9CED8")
	bord = Border(left=fin_trait, right=fin_trait, top=fin_trait, bottom=fin_trait)

	etab = etablissement()
	ws.append([etab.nom or ""])
	ws["A1"].font = Font(bold=True, size=14, color=bleu)
	ws.append([_("Grille d'enseignement — {0} {1} — Année académique {2}").format(
		classe.filiere_label, classe.niveau_label, classe.annee)])
	ws["A2"].font = Font(bold=True, size=11)
	ligne = 3
	for g in grilles:
		ligne += 1
		ws.cell(row=ligne, column=1, value=_("Grille d'enseignement — {0}").format(g["semestre"])).font = Font(
			bold=True, size=12, color=bleu)
		ws.merge_cells(f"A{ligne}:{fin}{ligne}")
		ligne += 1
		for j, titre in enumerate(colonnes, start=1):
			c = ws.cell(row=ligne, column=j, value=titre)
			c.font, c.fill, c.border = Font(bold=True, color="334455"), PatternFill("solid", fgColor=entete_fond), bord
			c.alignment = Alignment(horizontal="center")
		totaux = {"cm": 0, "td": 0, "tp": 0, "tpe": 0, "total": 0}
		for ue in g.get("grid") or []:
			if ue.get("ue_code") != "UNKNOW":
				ligne += 1
				valeurs = [ue.get("ue_code"), "", ue.get("ue_title"), ue.get("ue_credits"),
						   "UE OPT" if ue.get("ue_optionnelle") else "UE", "", "", "", "", "", ""]
				for j, v in enumerate(valeurs, start=1):
					c = ws.cell(row=ligne, column=j, value=v)
					c.font, c.fill, c.border = Font(bold=True), PatternFill("solid", fgColor=ue_fond), bord
			for co in ue.get("courses") or []:
				ligne += 1
				enseignants = ", ".join("{0} ({1})".format(t.get("teacher"), t.get("type_cours")) if t.get("type_cours")
										else t.get("teacher") for t in co.get("teacher") or [] if t.get("teacher"))
				valeurs = ["", co.get("code"), co.get("title"), co.get("credits"), co.get("type"),
						   co.get("nombre_dheure_cm"), co.get("nombre_dheure_td"), co.get("nombre_dheure_tp"),
						   co.get("nombre_dheure_tpe"), co.get("total_hours"), enseignants]
				for j, v in enumerate(valeurs, start=1):
					ws.cell(row=ligne, column=j, value=v).border = bord
				for cle, champ in (("cm", "nombre_dheure_cm"), ("td", "nombre_dheure_td"), ("tp", "nombre_dheure_tp"),
								   ("tpe", "nombre_dheure_tpe"), ("total", "total_hours")):
					totaux[cle] += co.get(champ) or 0
		stats = g.get("stats") or {}
		ligne += 1
		ws.cell(row=ligne, column=1, value=_("Totaux : {0} UE · {1} cours · {2} crédits").format(
			stats.get("ue_count", 0), stats.get("course_count", 0), stats.get("total_credits", 0))).font = Font(bold=True)
		ws.merge_cells(f"A{ligne}:E{ligne}")
		for j, cle in enumerate(("cm", "td", "tp", "tpe", "total"), start=6):
			ws.cell(row=ligne, column=j, value=totaux[cle]).font = Font(bold=True)
		ligne += 1
	flux = io.BytesIO()
	wb.save(flux)
	return flux.getvalue()


# ---------------------------------------------------------------------- #
#  Planning
# ---------------------------------------------------------------------- #
def _periodes(classe, week_start):
	from udshed.api import planning_period

	periodes = []
	if classe.niveau:
		try:
			periodes = planning_period._get_period_impl(classe.niveau, week_start, classe.annee) or []
		except Exception:
			periodes = []
	return periodes or planning_period.periodes_par_defaut() or []


@frappe.whitelist()
def mon_planning(week_start, academic_year=None):
	"""Planning de la semaine de la classe de l'étudiant, au format de la page Planning (lecture seule)."""
	from udshed.api.planning_calendar import semaine_planning
	from udshed.api.user_data import get_academic_year_months

	s = _etudiant()
	classe = classe_etudiant(s, academic_year)
	lundi = getdate(week_start)
	lundi = frappe.utils.add_days(lundi, -lundi.weekday())
	items = semaine_planning(classe.annee, str(lundi), filiere=classe.filiere, niveau=classe.niveau,
							 faculty=classe.faculte) if classe.filiere and classe.niveau else []
	from udshed.api.planning_calendar import type_planning as type_de_semaine

	# Semaine d'examen de la classe (même règle que la page Planning : session d'examen en cours).
	type_planning = type_de_semaine(classe.niveau, str(lundi), classe.annee)
	return {"classe": classe, "items": items or [], "periodes": _periodes(classe, str(lundi)),
			"mois": get_academic_year_months(classe.annee), "type": type_planning}


@frappe.whitelist()
def telecharger_mon_planning(week_start, academic_year=None):
	"""PDF du planning de la semaine de SA classe (même document que celui du personnel)."""
	from udshed.api import planning_calendar_pdf

	s = _etudiant()
	classe = classe_etudiant(s, academic_year)
	if not (classe.filiere and classe.niveau):
		frappe.throw(_("Aucune classe n'est enregistrée pour vous cette année."))
	pdf, nom, _items, _debut, _fin = planning_calendar_pdf.generate_planning_pdf(
		{"academic_year": classe.annee, "week_start": week_start, "faculty": classe.faculte, "filiere": classe.filiere,
		 "niveau": classe.niveau}, controle=False)
	frappe.local.response.filename = nom
	frappe.local.response.filecontent = pdf
	frappe.local.response.type = "pdf"
