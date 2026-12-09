# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Normalise les libellés de type de séance vers le vocabulaire canonique du champ.

Deux vocabulaires coexistent (voir udshed/utils/types_seance.py) :
  - `Planning Item.type` : « Traveaux Pratiques (TP) », « Traveaux Dirigés (TD) »…
  - `Course Teacher Item.type_de_cours` (grille) : « Travaux Pratique (TP) »,
    « Travaux Dirigés (TD) ».

Des données anciennes ou importées peuvent contenir la variante de l'autre
vocabulaire ; on les ramène au libellé officiel du champ concerné. Idempotent.
"""

import frappe

from udshed.utils.types_seance import ALIASES_GRILLE, ALIASES_PLANNING


def _normaliser(table, colonne, aliases):
	for ancien, nouveau in aliases.items():
		if ancien != nouveau:
			frappe.db.sql(
				f"UPDATE `{table}` SET `{colonne}` = %s WHERE `{colonne}` = %s",
				(nouveau, ancien),
			)


def execute():
	_normaliser("tabPlanning Item", "type", ALIASES_PLANNING)
	_normaliser("tabCourse Teacher Item", "type_de_cours", ALIASES_GRILLE)
	frappe.db.commit()
