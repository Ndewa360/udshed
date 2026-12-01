"""Refonte de la saisie des notes.

1. Méthode CC : une formule restée sur la valeur par défaut (« Moyenne arithmétique ») suit désormais la méthode
   choisie dans les Paramètres (champ vidé).
2. CC unique : les notes de CC portées par une ancienne session « Contrôle continu » sont reportées sur la note de
   la session normale de l'étudiant (créée au besoin dans la session normale qui couvre sa classe).
3. Recalcul de toutes les notes (note complète / en attente, grade d'une note de 0, rattrapage resynchronisé).
4. Formules par défaut quand un cycle n'en a aucune (CC 40 / Examen 60 et Examen 100).
"""

import frappe

TYPE_CC = "Controlle Continue (CC)"
TYPE_NORMALE = "Examen de session normal"
TYPE_RATTRAPAGE = "Examen de rattrapage"


def execute():
	frappe.reload_doc("udshed", "doctype", "colonne_cc")
	frappe.reload_doc("udshed", "doctype", "note_cc_item")
	frappe.reload_doc("udshed", "doctype", "session_examen_note")
	frappe.reload_doc("udshed", "doctype", "grade_formula")

	frappe.db.sql("""update `tabGrade Formula` set methode_calcul_cc = ''
		where methode_calcul_cc = 'Moyenne arithmétique'""")

	_reporter_cc_sessions()
	_recalculer_notes()

	from udshed.utils.formules_defaut import creer

	creer()


def _session_normale(note_cc):
	session = frappe.db.get_value("Session Examen", note_cc.session_examen, ["academic_year", "semestre"], as_dict=True)
	if not session:
		return None
	return frappe.db.sql_list("""select s.name from `tabSession Examen` s
		join `tabSession Examen Field of study Level` c on c.parent = s.name
		where s.type_dexamen = %s and s.academic_year = %s and ifnull(s.semestre, '') = ifnull(%s, '')
		and c.filiere = %s and c.niveau = %s order by s.creation limit 1""",
		(TYPE_NORMALE, session.academic_year, session.semestre, note_cc.filiere, note_cc.niveau))


def _reporter_cc_sessions():
	notes = frappe.db.sql("""select n.name, n.student, n.teaching_unit, n.filiere, n.niveau, n.session_examen
		from `tabSession Examen Note` n join `tabSession Examen` s on s.name = n.session_examen
		where s.type_dexamen = %s""", TYPE_CC, as_dict=True)
	for n in notes:
		items = frappe.get_all("Note CC Item", filters={"parent": n.name, "parenttype": "Session Examen Note"},
							   fields=["cc_label", "cc_weight", "note_cc"], order_by="idx")
		if not items:
			continue
		sessions = _session_normale(n)
		if not sessions:
			continue
		cible = frappe.db.get_value("Session Examen Note", {"session_examen": sessions[0], "student": n.student,
															 "teaching_unit": n.teaching_unit}, "name")
		if cible:
			doc = frappe.get_doc("Session Examen Note", cible)
			if doc.notes_cc:
				continue
		else:
			doc = frappe.new_doc("Session Examen Note")
			doc.update({"session_examen": sessions[0], "student": n.student, "teaching_unit": n.teaching_unit,
						"filiere": n.filiere, "niveau": n.niveau, "statut": "Saisi"})
		for i in items:
			doc.append("notes_cc", {"cc_label": i.cc_label or "CC", "cc_weight": i.cc_weight or 1, "note_cc": i.note_cc})
		doc.flags.ignore_permissions = True
		doc.save() if not doc.is_new() else doc.insert()


def _recalculer_notes():
	# Session normale d'abord : la note de rattrapage se recalcule à partir d'elle.
	noms = frappe.db.sql_list("""select n.name from `tabSession Examen Note` n
		left join `tabSession Examen` s on s.name = n.session_examen
		order by (s.type_dexamen = %s), n.creation""", TYPE_RATTRAPAGE)
	for nom in noms:
		try:
			doc = frappe.get_doc("Session Examen Note", nom)
			doc.flags.ignore_permissions = True
			doc.flags.ignore_validate_update_after_submit = True
			doc.save()
		except Exception:
			frappe.log_error(frappe.get_traceback(), f"udshed: recalcul de la note {nom}")
