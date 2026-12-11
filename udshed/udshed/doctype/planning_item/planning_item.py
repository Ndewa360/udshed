# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from udshed.utils.jours_planning import exiger_jour_planifiable
from udshed.utils.planning_conflits import verifier_conflits
from udshed.utils.types_seance import STAGE, normaliser_planning, sans_enseignant


class PlanningItem(Document):
	def _controler_type_et_salle(self):
		"""Invariants du type de séance et de la salle, quel que soit le chemin d'écriture.

		Le type « Stage » appartient aux UE marquées « Est un stage », et une séance
		en ligne (ou sans enseignant : TPE, stage) ne réserve aucune salle.
		"""
		if self.cours:
			est_stage = bool(frappe.db.get_value("Teaching Unit", self.cours, "est_un_stage"))
			if est_stage:
				self.type = STAGE
			elif self.type and normaliser_planning(self.type) == STAGE:
				frappe.throw(_("Seul un cours marqué « Est un stage » peut avoir une séance de type « Stage »."))
		if self.mode == "En ligne" or sans_enseignant(self.type):
			self.batiment = None
			self.salle = None
		if not self.enseignant and self.cours and not sans_enseignant(self.type):
			# Par défaut l'intervenant de l'UE ; la séance peut le remplacer (remplaçant,
			# vacataire) sans réécrire l'historique des autres séances du cours.
			self.enseignant = frappe.db.get_value(
				"Course Teacher Item",
				{"parent": self.cours, "parenttype": "Teaching Unit"},
				"enseignant",
			)
		if sans_enseignant(self.type):
			self.enseignant = None

	def validate(self):
		self._controler_type_et_salle()
		# Une séance déjà enregistrée un dimanche reste modifiable (statut, annulation…).
		if self.date and (self.is_new() or self.has_value_changed("date")):
			exiger_jour_planifiable(self.date)
		# Garde-fou central : quel que soit le chemin d'écriture (page planning,
		# formulaire Desk, duplication de semaine…), une classe, un enseignant
		# ou une salle ne peut pas être sur deux séances au même créneau.
		if self.cours and self.date and self.period:
			verifier_conflits(
				self.cours,
				self.date,
				self.period,
				salle=self.salle,
				exclure=None if self.is_new() else self.name,
				type_seance=self.type,
				enseignant=self.enseignant,
				pendant_stage=bool(self.get("pendant_stage")),
			)

		# Pointage : un statut changé à la main (Desk ou page planning) est
		# « fixé manuellement » ; le pointage automatique du dimanche ne le
		# modifiera plus. Le pointage automatique lui-même passe ce drapeau.
		if self.is_new():
			if not self.status:
				self.status = "Non fait"
			return
		if self.has_value_changed("status") and not self.flags.pointage_automatique:
			self.pointage_manuel = 1
		elif (
			self.has_value_changed("date") and not self.pointage_manuel
			and self.status != "Annulée" and self.date
		):
			# Séance déplacée sans statut fixé à la main : son statut suit sa
			# nouvelle date (une séance repoussée à plus tard redevient « Non fait »).
			from udshed.utils.pointage import statut_automatique

			self.status = statut_automatique(self.date)
