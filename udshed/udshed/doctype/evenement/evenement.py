# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, getdate

from udshed.utils import evenements


class SeancesAConfirmer(frappe.ValidationError):
	"""Des séances occupent l'espace de l'événement et leur suppression n'a pas été confirmée."""


class Evenement(Document):
	def validate(self):
		self.normaliser()
		self._controler_dates()
		self._controler_public()
		self._controler_intervenants()
		self._controler_salles()
		self._controler_disponibilite()
		self._controler_capacite()
		if not self.is_new() and self.get_doc_before_save():
			evenements.exiger_perimetre(self.get_doc_before_save())
		evenements.exiger_perimetre(self)
		self._controler_seances()

	def normaliser(self):
		"""Règles liées au type : un jour férié occupe toujours la journée entière et bloque le planning."""
		self.portee = self.portee or evenements.TOUS
		if self.type_evenement == evenements.FERIE:
			self.journee_entiere = 1
			self.occupe_planning = 1
			self.inscription_requise = 0
			self.set("intervenants", [])
		if cint(self.journee_entiere):
			self.heure_debut = self.heure_fin = None
		if self.portee != evenements.CHOIX:
			self.set("publics", [])
		if self.portee == evenements.SALLES:
			self.inscription_requise = 0

	def _controler_dates(self):
		if self.date_fin and getdate(self.date_fin) < getdate(self.date_debut):
			frappe.throw(_("La date de fin ne peut pas être avant la date de début."))
		if cint(self.journee_entiere):
			return
		debut, fin = evenements.minutes(self.heure_debut), evenements.minutes(self.heure_fin)
		if debut is None or fin is None:
			frappe.throw(_("Indiquez l'heure de début et l'heure de fin, ou cochez « Journée entière »."))
		if fin <= debut:
			frappe.throw(_("L'heure de fin doit être après l'heure de début."))

	def _controler_public(self):
		if self.type_evenement == evenements.FERIE and self.portee == evenements.SALLES:
			frappe.throw(_("Un jour férié concerne des classes ou tout l'établissement, pas seulement des salles."))
		if self.portee != evenements.CHOIX:
			return
		if not self.publics:
			frappe.throw(_("Ajoutez au moins une faculté, une filière ou une classe concernée."))
		for r in self.publics:
			if not (r.faculte or r.filiere):
				frappe.throw(_("Public concerné, ligne {0} : choisissez une faculté ou une filière.").format(r.idx))
			if r.niveau:
				parent = frappe.db.get_value("Field of study Level", r.niveau, "parent")
				if not r.filiere or parent != r.filiere:
					frappe.throw(_("Public concerné, ligne {0} : ce niveau n'appartient pas à la filière.").format(r.idx))
			if r.filiere:
				r.faculte = frappe.db.get_value("Field of study", r.filiere, "faculte")

	def _controler_salles(self):
		for r in self.salles:
			if r.salle:
				parent = frappe.db.get_value("Room", r.salle, "parent")
				if r.batiment and parent != r.batiment:
					frappe.throw(_("Salles, ligne {0} : cette salle n'est pas dans ce bâtiment.").format(r.idx))
				r.batiment = parent
			elif not r.batiment:
				frappe.throw(_("Salles, ligne {0} : choisissez une salle, ou un bâtiment entier.").format(r.idx))
		if self.portee == evenements.SALLES and not self.salles:
			frappe.throw(_("Choisissez au moins une salle ou un bâtiment à réserver."))

	def _controler_intervenants(self):
		vus = set()
		for r in self.intervenants:
			r.nom = " ".join((r.nom or "").split())
			if r.enseignant:
				r.nom = None  # son nom vient de sa fiche
			elif not r.nom:
				frappe.throw(_("Intervenants, ligne {0} : choisissez un enseignant ou saisissez un nom.").format(r.idx))
			cle = r.enseignant or r.nom.lower()
			if cle in vus:
				frappe.throw(_("Intervenants, ligne {0} : cette personne est déjà dans la liste.").format(r.idx))
			vus.add(cle)

	def _controler_disponibilite(self):
		"""Deux événements simultanés ne partagent ni une salle, ni un enseignant intervenant."""
		mes_salles, mes_profs = evenements.salles_occupees(self), evenements.enseignants_occupes(self)
		if self.statut == "Annulé" or not (mes_salles or mes_profs):
			return
		for autre in evenements.charger(self.date_debut, self.date_fin):
			if autre.name == self.name or not (
				cint(self.journee_entiere) or evenements.chevauche(autre, self.heure_debut, self.heure_fin)):
				continue
			communes = mes_salles & evenements.salles_occupees(autre)
			if communes:
				frappe.throw(_("Salle déjà réservée par l'événement « {0} » ({1}, {2}) : {3}.").format(
					autre.titre, evenements.jjmmaaaa(autre.date_debut), evenements.libelle_horaire(autre),
					", ".join(sorted(communes))), title=_("Salle indisponible"))
			pris = mes_profs & evenements.enseignants_occupes(autre)
			if pris:
				frappe.throw(_("Déjà intervenant de l'événement « {0} » ({1}, {2}) : {3}.").format(
					autre.titre, evenements.jjmmaaaa(autre.date_debut), evenements.libelle_horaire(autre),
					", ".join(sorted(pris))), title=_("Enseignant indisponible"))

	def _controler_capacite(self):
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

	def _controler_seances(self):
		"""À chaque enregistrement : les séances déjà programmées sur l'espace de l'événement ne sont supprimées
		que si l'utilisateur a confirmé CETTE liste ; une séance ajoutée entre-temps redemande confirmation."""
		try:
			confirmees = {str(n) for n in frappe.parse_json(self.seances_confirmees or "[]")}
		except (TypeError, ValueError):
			confirmees = set()
		self.seances_confirmees = None
		a_supprimer, _conservees = evenements.seances_touchees(self)
		evenements.exiger_seances_gerables(a_supprimer)
		if {s["name"] for s in a_supprimer} - confirmees:
			frappe.throw(
				_("Des cours sont déjà programmés sur cette plage. L'événement n'est pas enregistré tant que leur "
				  "suppression n'est pas confirmée :") + evenements.recapitulatif(a_supprimer),
				SeancesAConfirmer, title=_("Confirmation nécessaire"))
		self.flags.seances_a_supprimer = [s["name"] for s in a_supprimer]

	def on_update(self):
		evenements.supprimer_seances(self.flags.pop("seances_a_supprimer", None) or [], self)
		avant = self.get_doc_before_save()
		if not avant or avant.statut == "Annulé" or self.statut != "Annulé":
			return
		for nom in frappe.get_all(
			"Participation Evenement",
			filters={"evenement": self.name, "statut": "Inscrit"},
			pluck="name",
		):
			frappe.db.set_value("Participation Evenement", nom, "statut", "Désisté")
