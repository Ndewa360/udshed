# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class Evenement(Document):
	def validate(self):
		if self.date_fin and self.date_fin < self.date_debut:
			frappe.throw(_("La date de fin ne peut pas être avant la date de début."))
		if self.niveau and not self.filiere:
			frappe.throw(_("Choisissez d'abord une filière pour restreindre à un niveau."))
		if (self.capacite or 0) < 0:
			frappe.throw(_("La capacité ne peut pas être négative."))
		if self.capacite and not self.is_new() and self.has_value_changed("capacite"):
			actifs = frappe.db.count(
				"Participation Evenement",
				{"evenement": self.name, "statut": ["in", ["Inscrit", "Présent"]]},
			)
			if actifs > self.capacite:
				frappe.throw(_("La capacité ({0}) ne peut pas être inférieure aux {1} inscription(s) active(s).")
							 .format(self.capacite, actifs))

	def on_update(self):
		avant = self.get_doc_before_save()
		if not avant or avant.statut == "Annulé" or self.statut != "Annulé":
			return
		for nom in frappe.get_all(
			"Participation Evenement",
			filters={"evenement": self.name, "statut": "Inscrit"},
			pluck="name",
		):
			frappe.db.set_value("Participation Evenement", nom, "statut", "Désisté")
