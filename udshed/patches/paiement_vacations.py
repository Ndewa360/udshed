# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Paiement des vacations : modèles (attestation de paiement, état de paiement), prestations de base,
textes par défaut mis à jour s'ils n'ont pas été retouchés (période et filière de l'attestation
d'enseignement, net après acompte de la fiche de règlement)."""

import json

import frappe

ANCIENS = {
	"Attestation d'enseignement": (
		"{{ annee }}, les enseignements suivants :",
		"{{ annee }} ({{ periode.libelle }}{% if periode.filiere %}, filière {{ periode.filiere }}{% endif %}), "
		"les enseignements suivants :"),
	"Fiche de règlement des vacations": (
		"NET À PAYER : {{ vacations.net }}\n",
		"{% if paiement.etat %}Acompte déduit : {{ vacations.acompte }}\nNET À PAYER : {{ vacations.net_a_payer }} "
		"(état N° {{ paiement.etat }})\n{% else %}NET À PAYER : {{ vacations.net }}\n{% endif %}"),
}


def execute():
	from udshed.utils.actes import creer_modeles_defaut
	from udshed.utils.bareme_vacations import creer_prestations_defaut

	creer_modeles_defaut()
	creer_prestations_defaut()
	for titre, (ancien, nouveau) in ANCIENS.items():
		if not frappe.db.exists("Modele Acte", titre):
			continue
		layout = frappe.db.get_value("Modele Acte", titre, "layout") or ""
		try:
			elements = json.loads(layout).get("elements") or []
		except ValueError:
			continue
		modifie = False
		for el in elements:
			for cle in ("contenu", "texte_apres"):
				if ancien in (el.get(cle) or "") and nouveau not in el.get(cle):
					el[cle] = el[cle].replace(ancien, nouveau)
					modifie = True
		if modifie:
			frappe.db.set_value("Modele Acte", titre, "layout", json.dumps({**json.loads(layout), "elements": elements},
																		   ensure_ascii=False), update_modified=False)
	if not frappe.db.get_single_value("Udshed Setting", "verification_coordonnateur_vacations"):
		frappe.db.set_single_value("Udshed Setting", "verification_coordonnateur_vacations", 1)
