"""Formules de calcul par défaut (installation et mise à jour).

Sans formule active, aucune note finale n'est calculée. Pour qu'un site ne reste jamais dans cet état, deux
formules sont créées pour chaque cycle qui n'en a pas déjà une pour la même combinaison :
  - matières « Sans TP » : CC 40 % + Examen 60 % ;
  - matières « Examen seul » : Examen 100 %.
Elles sont modifiables (Configuration › Formules de calcul des notes). Les matières « Avec TP » et « Stage »
demandent une formule propre à l'établissement : rien n'est inventé pour elles.
"""

import frappe

from udshed.grade_calculation import CC, CYCLES, EXAM, SEUILS_DEFAUT, combinaison_detectee, get_seuil_validation

DEFAUTS = [
	([CC, EXAM], [40, 60]),
	([EXAM], [100]),
]


def creer():
	creees = []
	for cycle in CYCLES:
		for composantes, pourcentages in DEFAUTS:
			combinaison = combinaison_detectee(composantes)
			if frappe.db.exists("Grade Formula", {"cycle": cycle, "combinaison": combinaison}):
				continue
			doc = frappe.new_doc("Grade Formula")
			doc.cycle = cycle
			doc.active = 1
			try:
				doc.seuil_validation = get_seuil_validation(cycle)
			except Exception:
				doc.seuil_validation = SEUILS_DEFAUT.get(cycle, 50)
			doc.methode_arrondi = "Au plus proche"
			doc.methode_calcul_cc = ""  # méthode des Paramètres
			for label, pct in zip(composantes, pourcentages):
				doc.append("components", {"composante": label, "pourcentage": pct})
			doc.insert(ignore_permissions=True)
			creees.append(doc.name)
	return creees
