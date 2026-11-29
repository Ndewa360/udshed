"""Étudiants et inscriptions annuelles : reprise des données existantes.

1. Origine des inscriptions annuelles : celle de l'année d'entrée (Inscription Academique de la même année)
   devient « Inscription », les autres restent « Réinscription ».
2. Un étudiant entré par une Inscription Academique (matricule attribué) sans inscription annuelle pour cette
   année (classe sans UE au moment de l'inscription) reçoit son inscription annuelle : il compte parmi les
   inscrits de l'année.
3. La fiche étudiant (filière, niveau, cycle) suit la dernière inscription annuelle.
"""

import frappe

from udshed.utils.inscriptions_annuelles import INSCRIPTION, inscrire_annee, synchroniser_etudiant


def execute():
	frappe.reload_doc("udshed", "doctype", "academic_reregistration")

	frappe.db.sql("""
		update `tabAcademic Reregistration` ar
		inner join `tabStudent` s on s.name = ar.student
		inner join `tabInscription Academique` ia on ia.matricule = s.matricule and ia.annee_academique = ar.academic_year
		set ar.origine_inscription = %s""", INSCRIPTION)
	frappe.db.sql("""update `tabAcademic Reregistration` set origine_inscription = 'Réinscription'
		where ifnull(origine_inscription, '') = ''""")

	manquantes = frappe.db.sql("""
		select s.name as student, ia.name as ia, ia.annee_academique, ia.filiere, ia.classe
		from `tabInscription Academique` ia
		inner join `tabStudent` s on s.matricule = ia.matricule
		where ifnull(ia.matricule, '') != '' and ifnull(ia.annee_academique, '') != ''
		  and not exists (select 1 from `tabAcademic Reregistration` ar
		                  where ar.student = s.name and ar.academic_year = ia.annee_academique)""", as_dict=True)
	for m in manquantes:
		frappe.db.savepoint("reprise_inscription")
		try:
			inscrire_annee(m.student, m.annee_academique, m.filiere, m.classe, INSCRIPTION)
		except Exception:
			frappe.db.rollback(save_point="reprise_inscription")
			frappe.clear_messages()
			print("Inscription annuelle non créée pour {0} ({1}) : classe {2} {3} introuvable".format(
				m.student, m.ia, m.filiere, m.classe))

	for student in frappe.get_all("Student", pluck="name"):
		synchroniser_etudiant(student)
