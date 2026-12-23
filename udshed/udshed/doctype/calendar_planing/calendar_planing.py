# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Planning horaire : ses créneaux (Planning Period). Un créneau encore utilisé par des séances ne
se supprime pas : les séances perdraient leurs heures (voir udshed/utils/realignement.py)."""

import frappe
from frappe import _
from frappe.model.document import Document


class CalendarPlaning(Document):
	def validate(self):
		if self.is_new():
			return
		avant = frappe.get_all("Planning Period", filters={"parent": self.name, "parenttype": self.doctype},
							   fields=["name", "libelle", "heure_de_debut", "heure_de_fin"])
		gardes = {r.name for r in self.heure_planification if r.name}
		retires = [r for r in avant if r.name not in gardes]
		self._refuser_si_utilises(retires, _("Ces créneaux sont encore utilisés par des séances"))

	def on_trash(self):
		creneaux = frappe.get_all("Planning Period", filters={"parent": self.name, "parenttype": self.doctype},
								  fields=["name", "libelle", "heure_de_debut", "heure_de_fin"])
		self._refuser_si_utilises(creneaux, _("Ce planning horaire est encore utilisé par des séances"))
		niveaux = frappe.get_all("Field of study Level", filters={"calendrier": self.name}, pluck="parent")
		if niveaux:
			frappe.throw(_("Ce planning horaire est celui de niveaux de : {0}. Changez d'abord leur planning.")
						 .format(", ".join(sorted(set(niveaux)))), title=_("Planning horaire"))

	def _refuser_si_utilises(self, creneaux, debut):
		from udshed.utils.realignement import _creneau, seances_du_creneau

		usages = seances_du_creneau([c.name for c in creneaux])
		utilises = [c for c in creneaux if usages.get(c.name)]
		if not utilises:
			return
		detail = ", ".join(f"{_creneau(c)['heures']}{' (' + c.libelle + ')' if c.libelle else ''} : "
						   f"{usages[c.name]} séance(s)" for c in utilises)
		frappe.throw(_("{0} : {1}. Réalignez d'abord les séances des niveaux concernés (Gestion des niveaux > "
					   "Réaligner), ou gardez ces créneaux.").format(debut, detail), title=_("Planning horaire"))
