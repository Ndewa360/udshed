"""PV, résultats, fiches d'examen, documents de concours, fiches de scolarité, reçus et planning
deviennent des modèles de documents (éditeur de modèles) : modèles par défaut créés s'ils manquent.
L'essai « Modele Impression » (paramètres + gabarit HTML) est retiré au profit de ce mécanisme unique."""

import frappe


def execute():
	for dt in ("Modele Impression", "Modele Impression Signataire"):
		if frappe.db.exists("DocType", dt):
			frappe.delete_doc("DocType", dt, force=True, ignore_permissions=True)

	from udshed.utils.actes import creer_modeles_defaut

	creer_modeles_defaut()
