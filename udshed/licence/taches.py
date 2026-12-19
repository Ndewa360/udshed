# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Tâche quotidienne de la licence : date de première absence et rappels aux responsables.

Jalons, en jours par rapport à l'échéance : J-30, J-7, J0 (expiration ou grâce), J+15, J+30
(lecture seule). Chaque jalon part une seule fois (clé unique) ; un site arrêté plusieurs jours
reçoit le dernier jalon franchi.
"""

import frappe

import udshed.licence as licence

JALONS = (-30, -7, 0, 15, 30)
ROLES_DESTINATAIRES = ("System Manager",)


def responsables():
	return frappe.get_all("Has Role", filters={"role": ("in", ROLES_DESTINATAIRES), "parenttype": "User"},
						  pluck="parent", distinct=True)


def jalon_atteint(e):
	if e.jours_restants is None or e.statut == "valide":
		return None
	ecoule = -e.jours_restants  # jours depuis l'échéance (négatif avant)
	atteints = [j for j in JALONS if j <= ecoule]
	return atteints[-1] if atteints else None


def quotidien():
	licence.assurer_premiere_absence()
	licence.invalider()
	e = licence.etat()
	jalon = jalon_atteint(e)
	if jalon is None:
		return
	from udshed.notifications import emettre

	sujet = {
		"rappel": "Licence Udshed : échéance proche",
		"grace": "Licence Udshed : délai de grâce en cours",
		"lecture_seule": "Licence Udshed : application en lecture seule",
	}.get(e.statut, "Licence Udshed")
	if e.cause == "revoquee" and e.statut == "grace":
		sujet = "Licence Udshed révoquée : délai de grâce en cours"
	frappe.flags.udshed_ecriture_autorisee = True
	try:
		emettre("licence_echeance", responsables(), sujet, e.message, reference=(licence.DOCTYPE, licence.DOCTYPE),
				lien="/app/licence-udshed", cle=f"licence:{e.numero or e.cause}:{e.echeance}:{jalon}", now=True)
	finally:
		frappe.flags.udshed_ecriture_autorisee = False


def hors_lecture_seule(fn):
	"""Décorateur des tâches planifiées d'Udshed : rien ne s'exécute en lecture seule (sinon chaque
	tâche échouerait sur la garde et remplirait le journal d'erreurs)."""
	import functools

	@functools.wraps(fn)
	def tache(*args, **kwargs):
		try:
			if licence.lecture_seule():
				return None
		except Exception:
			frappe.log_error(title="udshed: état de la licence (tâche)")
		return fn(*args, **kwargs)

	return tache
