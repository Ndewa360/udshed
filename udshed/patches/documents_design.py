"""Design d'origine des documents de liste (couleurs, cartes du planning par type de cours, pastilles…).

- Les modèles par défaut encore intacts (disposition identique à celle créée initialement, reconnue
  par son empreinte) reçoivent la nouvelle disposition et le style par défaut.
- Les modèles déjà retouchés gardent leur disposition ; ils reçoivent seulement le style par défaut
  si leur champ « Style du document (CSS) » est vide.
"""

import hashlib
import json

import frappe

# Empreintes (md5 de la disposition) des modèles par défaut créés le 2026-11-29.
ANCIENNES = {
	"Procès-verbal de matière": "fbd332485747373ebb3b1bdea5f65bab",
	"Procès-verbal d'UE": "06b768b9213053ace99f6bf144a7a77b",
	"Procès-verbal récapitulatif": "63eeb33e5afb209b04c69a617cf06175",
	"Résultats académiques": "449f23f6a0da422e9f1b140c3185a123",
	"Résultat individuel": "c8ec4ef0ea22b6b08f20fe3541f827b0",
	"Fiche de report": "6977514edec5ef568472b8433c74b565",
	"Feuille de saisie des notes": "6977514edec5ef568472b8433c74b565",
	"Notes de contrôle continu": "6977514edec5ef568472b8433c74b565",
	"Fiche d'anonymat": "3fdc8e63a74618b13dde59dca36230f9",
	"PV de classement du concours": "c9a7ae6a533e52347b2b4949474c7302",
	"PV de délibération du concours": "3e767b127012e9b0945d946e0bbcd420",
	"Liste d'émargement du concours": "49ea04c7481367906937aaff4284ab83",
	"Reçu de paiement": "440dc916b6ce04e3b5f6e16aeec82310",
	"Planning hebdomadaire": "021f90aaa9d6e866c477d4b653900a39",
	"Fiche de candidature": "875c630d2546c260cd210bbef1ee8626",
	"Fiche de réinscription": "ee999ad8d59b43b9b8e95a41ff5b3204",
	"Fiche d'inscription": "f1629d93d7704e09e6c29c2eea83e06c",
}


def execute():
	from udshed.utils.actes import creer_modeles_defaut
	from udshed.utils.documents_defauts import modeles

	creer_modeles_defaut()
	defauts = {m["titre"]: m for m in modeles()}
	for titre, m in defauts.items():
		if not frappe.db.exists("Modele Acte", titre):
			continue
		layout, css = frappe.db.get_value("Modele Acte", titre, ["layout", "css"])
		empreinte = hashlib.md5((layout or "").encode("utf-8")).hexdigest()
		valeurs = {}
		if empreinte == ANCIENNES.get(titre):
			valeurs["layout"] = json.dumps({"elements": m["elements"]}, ensure_ascii=False)
			valeurs["css"] = m["css"]
		elif not (css or "").strip():
			valeurs["css"] = m["css"]
		if valeurs:
			frappe.db.set_value("Modele Acte", titre, valeurs, update_modified=False)
