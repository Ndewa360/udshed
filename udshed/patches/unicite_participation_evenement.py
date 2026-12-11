import frappe


def execute():
	if not frappe.db.table_exists("Participation Evenement"):
		return
	doublons = frappe.db.sql(
		"""
		select evenement, student
		from `tabParticipation Evenement`
		group by evenement, student
		having count(*) > 1
		""",
		as_dict=True,
	)
	for doublon in doublons:
		lignes = frappe.get_all(
			"Participation Evenement",
			filters={"evenement": doublon.evenement, "student": doublon.student},
			fields=["name", "statut", "date_inscription", "creation"],
		)
		lignes.sort(
			key=lambda ligne: (
				ligne.statut in ("Inscrit", "Présent"),
				str(ligne.date_inscription or ligne.creation or ""),
			),
			reverse=True,
		)
		autres = [ligne.name for ligne in lignes[1:]]
		if autres:
			frappe.db.delete("Participation Evenement", {"name": ["in", autres]})
	frappe.db.add_unique(
		"Participation Evenement",
		["evenement", "student"],
		constraint_name="unique_evenement_student",
	)
