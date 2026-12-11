# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

CHAMPS_IDENTITE = ("school_name", "school_logo")


class UdshedSetting(Document):
	def validate(self):
		from udshed.utils import matricule

		self.format_matricule = (self.format_matricule or matricule.FORMAT_DEFAUT).strip().upper()
		matricule.valider_format(self.format_matricule)
		self.lettre_matricule_fixe = (self.lettre_matricule_fixe or "").strip().upper()
		if self.lettre_matricule_fixe and not self.lettre_matricule_fixe.isalpha():
			frappe.throw(_("La lettre fixe des matricules ne doit contenir que des lettres."))

	def on_update(self):
		if any(self.has_value_changed(champ) for champ in CHAMPS_IDENTITE):
			synchroniser_identite_site()
		self._signaler_dimanches_masques()

	def _signaler_dimanches_masques(self):
		"""Dimanche retiré du planning : prévenir si des séances à venir deviennent invisibles."""
		if self.inclure_dimanche_planning or not self.has_value_changed("inclure_dimanche_planning"):
			return
		from udshed.utils.jours_planning import seances_dimanche_a_venir

		nb = seances_dimanche_a_venir()
		if nb:
			frappe.msgprint(_("{0} séance(s) à venir sont programmées un dimanche : elles ne seront plus affichées dans le "
							  "planning. Déplacez-les ou annulez-les.").format(nb), indicator="orange")


def synchroniser_identite_site():
	"""Nom et logo de l'établissement repris par Frappe (page de connexion,
	barre du desk, titre des pages) : une seule identité configurée."""
	s = frappe.get_single("Udshed Setting")
	nom = (s.school_name or "").strip()
	logo = (s.school_logo or "").strip()
	# Un logo en fichier privé n'est pas lisible sur la page de connexion.
	logo_public = logo if logo and not logo.startswith("/private/") else ""

	ws = frappe.get_single("Website Settings")
	modifie = False
	if nom and ws.app_name != nom:
		ws.app_name = nom
		modifie = True
	if logo_public and ws.app_logo != logo_public:
		ws.app_logo = logo_public
		modifie = True
	if modifie:
		ws.flags.ignore_permissions = True
		ws.save()
	if logo_public and frappe.db.get_single_value("Navbar Settings", "app_logo") != logo_public:
		frappe.db.set_single_value("Navbar Settings", "app_logo", logo_public)
	frappe.clear_cache()
