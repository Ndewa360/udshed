import frappe
from frappe import _
import json

import udshed.api.planning_permission as planning_permission


def _session_type(planning_type):
	planning_type = planning_type or ""
	if "CC" in planning_type or "Controlle Continue" in planning_type:
		return "Controlle Continue (CC)"
	if "rattrapage" in planning_type.lower():
		return "Examen de rattrapage"
	if "Examen de session normal" in planning_type:
		return "Examen de session normal"
	return None


def _find_session(planning_name):
	if not frappe.db.has_column("Session Examen", "planning"):
		return None
	return frappe.db.sql(
		"select name from `tabSession Examen` where planning = %s limit 1",
		(planning_name,),
		as_dict=True,
	)


def _link_session(planning_name, session_name):
	if frappe.db.has_column("Session Examen", "planning"):
		frappe.db.sql(
			"update `tabSession Examen` set planning = %s where name = %s",
			(planning_name, session_name),
		)


def _existing_cc(note):
	for row in note.get("notes_cc") or []:
		if row.note_cc is not None:
			return row.note_cc
	return None


@frappe.whitelist()
def get_students_for_grade_entry(planning_item_name):
	try:
		planning = frappe.get_doc("Planning Item", planning_item_name)
		tu = frappe.get_doc("Teaching Unit", planning.cours)
		planning_permission.assert_can_manage_notes(tu.name)
		students = frappe.db.sql(
			"""
			SELECT DISTINCT s.name AS student, s.matricule, s.nom, s.prenom
			FROM `tabAcademic Reregistration` ar
			INNER JOIN `tabReregistration Course Item` rci
				ON rci.parent = ar.name AND rci.parenttype = 'Academic Reregistration'
			INNER JOIN `tabStudent` s ON s.name = ar.student
			WHERE ar.academic_year = %(academic_year)s
				AND ar.statut = 'Validée'
				AND rci.teaching_unit = %(teaching_unit)s
			ORDER BY s.nom, s.prenom
			""",
			{"academic_year": planning.academic_year, "teaching_unit": tu.name},
			as_dict=True,
		)
		session_rows = _find_session(planning_item_name)
		session_name = session_rows[0].name if session_rows else None
		existing_notes = {}
		if session_name:
			for note in frappe.get_all(
				"Session Examen Note",
				{"session_examen": session_name, "teaching_unit": tu.name},
				["name", "student", "note_cc_moyenne", "note_examen", "note_examen_rattrapage"],
			):
				note["note_cc"] = _existing_cc(note)
				existing_notes[note.student] = note
		result = []
		for student in students:
			entry = {
				"student": student.student,
				"matricule": student.matricule,
				"nom": "{0} {1}".format(student.nom or "", student.prenom or "").strip(),
				"credits": tu.credits,
				"note_entry_name": None,
				"note_cc": None,
				"note_examen": None,
				"note_examen_rattrapage": None,
			}
			existing = existing_notes.get(student.student)
			if existing:
				entry.update({
					"note_entry_name": existing.name,
					"note_cc": existing.note_cc,
					"note_examen": existing.note_examen,
					"note_examen_rattrapage": existing.note_examen_rattrapage,
				})
			result.append(entry)
		return {
			"planning": {
				"name": planning.name,
				"type": planning.type,
				"teaching_unit": tu.name,
				"intitule_cours": tu.intitule_cours or tu.name,
				"academic_year": planning.academic_year,
				"credits": tu.credits,
				"semestre": tu.semestre,
				"session_type": _session_type(planning.type),
			},
			"students": result,
			"existing_session": session_name,
		}
	except (frappe.ValidationError, frappe.PermissionError):
		raise
	except Exception as exc:
		frappe.log_error(title="planning_grade_entry get_students", message=frappe.get_traceback())
		frappe.throw(_("Erreur lors du chargement des étudiants pour la saisie des notes : {0}").format(
			frappe.utils.strip_html(str(exc)) or exc.__class__.__name__))


@frappe.whitelist()
def save_bulk_grades(planning_item_name, grades):
	"""Saisie en bloc depuis une programmation : délègue à la saisie des notes (udshed.api.saisie_notes),
	classe par classe, avec les mêmes contrôles (enseignant de la matière, période, anonymat, admissibilité
	au rattrapage, notes validées) et le même calcul. Le CC est porté par la session normale."""
	from udshed.api import saisie_notes

	if isinstance(grades, str):
		grades = frappe.parse_json(grades)
	if not isinstance(grades, list):
		frappe.throw(_("Données de notes invalides."), frappe.ValidationError)
	planning = frappe.get_doc("Planning Item", planning_item_name)
	tu = frappe.get_doc("Teaching Unit", planning.cours)
	planning_permission.assert_can_manage_notes(tu.name)
	session_type = _session_type(planning.type)
	if not session_type:
		frappe.throw(
			_("Le type « {0} » ne correspond pas à une session de notes. Choisissez une CC ou un examen.").format(
				planning.type
			)
		)
	mode = {"Controlle Continue (CC)": "CC", "Examen de rattrapage": "Rattrapage"}.get(session_type, "Examen")

	par_classe = {}
	errors = []
	for grade in grades:
		student = grade.get("student")
		valeur = grade.get("note")
		if not student or valeur in (None, ""):
			continue
		classe = frappe.db.get_value("Academic Reregistration", {
			"student": student, "academic_year": planning.academic_year, "statut": "Validée"},
			["filiere", "niveau"], as_dict=True)
		if not classe:
			errors.append(_("{0} : aucune réinscription validée pour {1}.").format(student, planning.academic_year))
			continue
		if mode == "Rattrapage":
			row = {"student": student, "note_examen_rattrapage": valeur}
		elif mode == "CC":
			row = {"student": student, "cc": valeur}
		else:
			row = {"student": student, "note_examen": valeur, "code_anonyme": grade.get("code_anonyme") or ""}
		par_classe.setdefault((classe.filiere, classe.niveau), []).append(row)

	enregistrees = 0
	for (filiere, niveau), rows in par_classe.items():
		r = saisie_notes.enregistrer_evaluations(planning.academic_year, filiere, niveau, tu.semestre, tu.name, rows,
												 type_dexamen=mode)
		enregistrees += r.get("saved", 0)
	return {
		"status": "success" if not errors else "partial",
		"saved": enregistrees,
		"errors": errors,
	}


def _create_session_examen(planning, tu, session_type):
	calendar_name = None
	for row in tu.course_levels:
		if row.niveau:
			calendar_name = frappe.db.get_value("Field of study Level", row.niveau, "calendrier")
			if calendar_name:
				break
	if not calendar_name:
		calendar_name = frappe.db.get_value("Calendar Planing", {}, "name")
	session = frappe.new_doc("Session Examen")
	session.academic_year = planning.academic_year
	session.calendar = calendar_name
	session.type_dexamen = session_type
	session.date_debut = planning.date
	session.date_de_fin = planning.date
	session.semestre = tu.semestre
	session.statut = "Brouillon"
	seen = set()
	for row in tu.course_levels:
		key = (row.filiere, row.niveau)
		if key in seen:
			continue
		seen.add(key)
		session.append("classes_concernees", {"filiere": row.filiere, "niveau": row.niveau})
	session.insert(ignore_permissions=True)
	_link_session(planning.name, session.name)
	return session.name
