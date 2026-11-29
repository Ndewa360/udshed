"""Acquis antérieurs : mention dans les attestations de réussite existantes, niveau demandé des candidatures."""

import frappe

PHRASE = "La présente attestation lui est délivrée en attendant la remise du diplôme original."
AJOUT = "{% if acquis.phrase %}{{ acquis.phrase }}\\n\\n{% endif %}"


def execute():
	frappe.reload_doc("udshed", "doctype", "session_inscription_candidate")
	frappe.reload_doc("udshed", "doctype", "inscription_academique")
	# Niveau demandé = niveau du dossier pour les candidatures déjà déposées.
	frappe.db.sql("""update `tabSession Inscription Candidate` set niveau_demande = niveau
		where ifnull(niveau_demande, '') = '' and ifnull(niveau, '') != ''""")

	# Attestations de réussite non personnalisées sur ce point : la mention des acquis antérieurs est ajoutée
	# (elle reste vide pour un étudiant qui a suivi tout son cycle dans l'établissement).
	for m in frappe.get_all("Modele Acte", filters={"type_acte": "Attestation de réussite"}, fields=["name", "layout"]):
		layout = m.layout or ""
		if "acquis.phrase" in layout or PHRASE not in layout:
			continue
		frappe.db.set_value("Modele Acte", m.name, "layout", layout.replace(PHRASE, AJOUT + PHRASE, 1),
							update_modified=False)
