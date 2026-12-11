# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Jours affichés par le planning (source unique, côté serveur).

Par défaut la semaine va du lundi au samedi ; le réglage
`Udshed Setting.inclure_dimanche_planning` ajoute le dimanche. Tous les
consommateurs (requête SQL, PDF, modèle de document, duplication, interface)
passent par ce module pour rester cohérents.
"""

import frappe
from frappe import _

SEMAINE = (
	("Monday", "Lundi"),
	("Tuesday", "Mardi"),
	("Wednesday", "Mercredi"),
	("Thursday", "Jeudi"),
	("Friday", "Vendredi"),
	("Saturday", "Samedi"),
	("Sunday", "Dimanche"),
)


def inclure_dimanche():
	return bool(frappe.db.get_single_value("Udshed Setting", "inclure_dimanche_planning"))


def nombre():
	return 7 if inclure_dimanche() else 6


def semaine():
	return SEMAINE[:nombre()]


def noms():
	return [en for en, _fr in semaine()]


def libelles():
	return [fr for _en, fr in semaine()]


def fin_semaine(lundi):
	"""Dernier jour affiché de la semaine qui commence `lundi`."""
	return frappe.utils.add_days(lundi, nombre() - 1)


def exiger_jour_planifiable(date):
	"""Refuse une séance le dimanche quand il n'est pas affiché : elle occuperait la classe, l'enseignant
	et la salle sans apparaître ni au calendrier, ni sur le PDF."""
	if frappe.utils.getdate(date).weekday() >= nombre():
		frappe.throw(_("Le dimanche n'est pas un jour planifiable. Pour l'autoriser, cochez « Inclure le dimanche "
					   "dans le planning » dans les Réglages Udshed."))


def seances_dimanche_a_venir():
	"""Nombre de séances non annulées programmées un dimanche, à partir d'aujourd'hui."""
	dates = frappe.get_all("Planning Item", filters={"date": [">=", frappe.utils.nowdate()], "status": ["!=", "Annulée"]},
						   pluck="date")
	return sum(1 for d in dates if frappe.utils.getdate(d).weekday() == 6)


def boot(bootinfo):
	"""Expose la configuration au desk (`frappe.boot.udshed_planning_jours`)."""
	if frappe.session.user in ("Guest", None):
		return
	bootinfo.udshed_planning_jours = {
		"noms": noms(),
		"libelles": libelles(),
		"nombre": nombre(),
	}
