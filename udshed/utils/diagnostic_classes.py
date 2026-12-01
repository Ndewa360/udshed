"""Diagnostic : notes saisies dans une classe qui n'est pas celle de l'étudiant.

Avant le correctif du 2026-12-01, les lignes de cours des inscriptions créées par l'import (et par
l'inscription annuelle) recevaient par défaut la source « dette » : l'écran de saisie affichait alors
chaque étudiant dans toutes les classes de ses matières (autres filières au même niveau, matières
communes). Des notes ont pu être saisies pour un étudiant dans une classe qui n'est pas la sienne.

`notes_hors_classe()` les liste (rien n'est modifié) :
    bench --site <site> execute udshed.utils.diagnostic_classes.notes_hors_classe
"""

import frappe


def notes_hors_classe(academic_year=None):
	conditions = "and s.academic_year = %(annee)s" if academic_year else ""
	lignes = frappe.db.sql(f"""
		select n.name note, n.student, st.matricule, n.teaching_unit, n.filiere filiere_note,
			r.filiere filiere_etudiant, r.niveau niveau_etudiant, s.academic_year, s.name session, n.statut
		from `tabSession Examen Note` n
		join `tabSession Examen` s on s.name = n.session_examen
		join `tabAcademic Reregistration` r on r.student = n.student and r.academic_year = s.academic_year
			and r.statut = 'Validée'
		left join `tabStudent` st on st.name = n.student
		where ifnull(n.filiere, '') != ifnull(r.filiere, '') {conditions}
		and not exists (select 1 from `tabReregistration Course Item` c where c.parent = r.name
			and c.teaching_unit = n.teaching_unit and c.source = 'dette' and c.verrouille = 1)
		order by s.academic_year, n.teaching_unit, st.matricule""", {"annee": academic_year}, as_dict=True)
	return lignes
