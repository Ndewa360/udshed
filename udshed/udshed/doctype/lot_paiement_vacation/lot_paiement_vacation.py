# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class LotPaiementVacation(Document):
	def validate(self):
		from udshed.utils import paiement_vacations

		paiement_vacations.valider_lot(self)

	def on_trash(self):
		import frappe
		from frappe import _

		if frappe.db.exists("Etat Vacation", {"lot": self.name, "statut": ["!=", "Annulé"]}):
			frappe.throw(_("Ce lot contient des états de vacation : annulez-les d'abord."))
		for nom in frappe.get_all("Etat Vacation", filters={"lot": self.name}, pluck="name"):
			frappe.delete_doc("Etat Vacation", nom, ignore_permissions=True, force=True)
