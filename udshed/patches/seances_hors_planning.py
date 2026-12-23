# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Après la mise à jour : signale les classes dont des séances sont restées sur les créneaux d'un
ancien planning horaire (changement de planning fait avant que le réalignement existe)."""

import frappe


def execute():
	from udshed.modules import module_actif
	from udshed.utils import realignement

	if not frappe.db.exists("DocType", "Planning Item") or not module_actif("planning"):
		return
	lignes = realignement.diagnostic()
	for ligne in lignes:
		print(f"Séances hors planning — {ligne['classe']} (planning « {ligne['calendrier']} ») : "
			  f"{ligne['a_venir']} à venir, {ligne['passees']} passée(s)")
	realignement.prevenir(lignes)
