"""Année académique partout et stages par classe.

- rôle « Responsable des stages » ;
- modèles par défaut des fiches de stage (mise en stage, notation) ;
- année académique des paiements, soutenances et anonymats existants (reprise de leur document lié) ;
- règles de notification : l'e-mail part désormais tout de suite (le résumé quotidien devient un choix
  de chaque utilisateur, aucune préférence existante n'est modifiée) ;
- page « Stages de la classe » et barre « Stages et soutenances » (synchronisées par la migration).
"""

import frappe


def execute():
	if not frappe.db.exists("Role", "Responsable des stages"):
		frappe.get_doc({"doctype": "Role", "role_name": "Responsable des stages", "desk_access": 1}).insert(
			ignore_permissions=True)

	from udshed.utils.actes import creer_modeles_defaut

	creer_modeles_defaut()

	for doctype, lien, table_lien in (("Paiement Etudiant", "echeance", "Echeance Etudiant"),
									  ("Soutenance", "stage", "Stage Etudiant"),
									  ("Examen Anonymat", "session_examen", "Session Examen")):
		if not frappe.db.has_column(doctype, "academic_year"):
			continue
		frappe.db.sql(f"""
			UPDATE `tab{doctype}` d
			INNER JOIN `tab{table_lien}` l ON l.name = d.`{lien}`
			SET d.academic_year = l.academic_year
			WHERE IFNULL(d.academic_year, '') = ''
		""")

	from udshed.notifications import synchroniser_catalogue

	synchroniser_catalogue()
