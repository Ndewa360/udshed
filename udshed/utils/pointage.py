"""Pointage des séances (Planning Item).

Règle
  - Une séance programmée est « Non fait ».
  - Chaque dimanche à 23 h (tâche planifiée), toutes les séances de la semaine
    (lundi → dimanche) encore « Non fait » passent à « Fait »,
    SAUF celles dont le statut a été fixé à la main (pointage_manuel) :
    une séance déclarée « Non fait » par un utilisateur le reste.
  - Les séances annulées ne sont jamais touchées.
  - Rattrapage : une semaine passée non traitée (serveur arrêté le dimanche)
    est traitée au passage suivant.

Statut « automatique » (choix « Planifiée » dans l'interface) : la séance
redevient gérée par le pointage du dimanche ; si sa semaine est déjà
écoulée, elle est directement « Fait ».
"""

from datetime import datetime, timedelta

import frappe
from frappe.utils import getdate

from udshed.licence.taches import hors_lecture_seule
from udshed.modules import si_module

STATUT_AUTO = "auto"
STATUTS = ("Non fait", "Fait", "Annulée")


def debut_semaine(jour=None):
	jour = getdate(jour)
	return jour - timedelta(days=jour.weekday())


def statut_automatique(jour_seance, aujourd_hui=None):
	"""Statut d'une séance laissée au pointage automatique."""
	return "Fait" if getdate(jour_seance) < debut_semaine(aujourd_hui) else "Non fait"


def pointer_semaine(aujourd_hui=None):
	"""Passe à « Fait » les séances des semaines révolues restées « Non fait »,
	sans statut fixé à la main.

	Une semaine (lundi → dimanche) n'est clôturée qu'une fois terminée : le
	dimanche (dernier jour de la semaine), la semaine courante est close ; les
	autres jours, seules les semaines précédentes le sont. Un lancement manuel
	en pleine semaine ne pointe donc jamais des séances futures comme « Fait ».

	Retourne le nombre de séances pointées.
	"""
	aujourd_hui = getdate(aujourd_hui)
	# Dimanche : la semaine courante (lundi → dimanche) est terminée, on la
	# clôture. Sinon (lundi → samedi), on ne traite que les semaines révolues.
	fin = debut_semaine(aujourd_hui) + timedelta(days=7 if aujourd_hui.weekday() == 6 else 0)
	filtre_manuel = (
		"AND IFNULL(pointage_manuel, 0) = 0"
		if frappe.db.has_column("Planning Item", "pointage_manuel")
		else ""
	)
	noms = frappe.db.sql_list(
		f"""
		SELECT name FROM `tabPlanning Item`
		WHERE IFNULL(status, 'Non fait') = 'Non fait' AND date < %s {filtre_manuel}
		""",
		(datetime.combine(fin, datetime.min.time()),),
	)
	if noms:
		# Via l'API ORM : `modified` et `modified_by` sont tracés (contrairement
		# à un UPDATE SQL brut). On ne rejoue pas le contrôleur : une bascule de
		# statut ne doit pas revalider les conflits de centaines de séances.
		frappe.db.set_value("Planning Item", {"name": ["in", noms]}, "status", "Fait")
	return len(noms)


@hors_lecture_seule
@si_module("planning")
def tache_dimanche():
	"""Tâche planifiée (dimanche 23 h, cf. hooks.scheduler_events)."""
	nombre = pointer_semaine()
	frappe.db.commit()
	frappe.logger("udshed").info(f"Pointage automatique : {nombre} séance(s) passée(s) à « Fait ».")
	return nombre
