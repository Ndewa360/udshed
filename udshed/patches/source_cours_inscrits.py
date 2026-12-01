"""Lignes de cours des inscriptions marquées « dette » à tort.

Le champ « source » (dette / niveau_actuel) n'avait pas d'option vide : une ligne créée sans source
(import des inscriptions, inscription annuelle) prenait « dette ». Une vraie dette est toujours
verrouillée (verrouille = 1) : toute ligne « dette » non verrouillée redevient « niveau_actuel ».

Les notes déjà saisies pour un étudiant dans une classe qui n'est pas la sienne ne sont pas modifiées :
elles sont signalées dans le journal des erreurs (« udshed: notes hors classe à vérifier »).
"""

import frappe


def execute():
	frappe.reload_doc("udshed", "doctype", "reregistration_course_item")
	frappe.db.sql("""update `tabReregistration Course Item` set source = 'niveau_actuel'
		where source = 'dette' and ifnull(verrouille, 0) = 0""")

	from udshed.utils.diagnostic_classes import notes_hors_classe

	lignes = notes_hors_classe()
	if lignes:
		texte = "\n".join(
			f"{l.academic_year} | {l.teaching_unit} | {l.matricule or l.student} | note en {l.filiere_note}, "
			f"étudiant en {l.filiere_etudiant} {l.niveau_etudiant} | {l.note} ({l.statut})" for l in lignes)
		frappe.log_error(title="udshed: notes hors classe à vérifier",
						 message=f"{len(lignes)} note(s) saisie(s) dans une classe qui n'est pas celle de l'étudiant :\n"
								 + texte)
