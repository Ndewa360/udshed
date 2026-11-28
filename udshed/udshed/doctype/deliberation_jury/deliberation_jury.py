# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Délibération du jury de fin d'année d'une classe (voir udshed/utils/deliberation.py)."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from udshed.utils import deliberation

ROLES_JURY = {"System Manager", "Registration Manager", "Coordonateur"}


def _exiger_jury():
	if not (set(frappe.get_roles()) & ROLES_JURY):
		frappe.throw(_("Action réservée au jury (coordonnateur, responsable des admissions)."), frappe.PermissionError)


def _empreinte(doc):
	"""Barème et UE non bloquantes, pour détecter une modification."""
	regles = [(r.libelle, r.ue_classe, r.ue_precedent, int(r.ue_total_max or 0), r.ue_concernees, flt(r.seuil_pct),
			   int(r.toutes_requises or 0), int(r.actif or 0)) for r in doc.get("regles") or []]
	return (regles, sorted(r.unite for r in doc.get("ue_non_bloquantes") or []), doc.get("portee"),
			doc.get("filiere"), doc.get("niveau"), doc.get("niveau_libelle"), doc.get("faculte"),
			sorted(r.filiere for r in doc.get("filieres_groupe") or []))


class DeliberationJury(Document):
	def validate(self):
		if deliberation.est_groupe(self):
			if not self.niveau_libelle:
				frappe.throw(_("Choisissez le niveau du groupe (ex. Licence 1)."))
			self.filiere = self.niveau = None
			if self.faculte:
				hors = [r.filiere for r in self.filieres_groupe or []
						if frappe.db.get_value("Field of study", r.filiere, "faculte") != self.faculte]
				if hors:
					frappe.throw(_("Ces filières n'appartiennent pas à la faculté choisie : {0}.").format(", ".join(hors)))
			if not deliberation.classes_de(self):
				frappe.throw(_("Aucune classe de niveau {0} dans les filières choisies.").format(self.niveau_libelle))
		else:
			self.portee = deliberation.PORTEE_CLASSE
			if not (self.filiere and self.niveau):
				frappe.throw(_("Choisissez la filière et le niveau de la classe."))
			self.niveau_libelle = self.faculte = None
			self.set("filieres_groupe", [])
		parent = frappe.db.get_value("Field of study Level", self.niveau, "parent") if self.niveau else None
		if parent and parent != self.filiere:
			frappe.throw(_("Le niveau choisi n'appartient pas à la filière {0}.").format(self.filiere))
		if self.points_jury_max is not None and not (0 <= flt(self.points_jury_max) <= 5):
			frappe.throw(_("Les points de jury doivent être compris entre 0 et 5 (sur 20)."))
		if self.seuil_abaisse and not (0 < flt(self.seuil_abaisse) < 20):
			frappe.throw(_("Le seuil abaissé doit être compris entre 0 et 20."))
		if self.pourcentage_credits_min and not (0 < flt(self.pourcentage_credits_min) <= 100):
			frappe.throw(_("Le pourcentage minimum de crédits doit être compris entre 0 et 100."))
		for d in self.decisions or []:
			if d.type_decision == deliberation.VALIDATION_UNITE and not (d.unite or d.matiere):
				frappe.throw(_("Ligne {0} : indiquez l'unité (ou la matière) validée par le jury.").format(d.idx))
			if not (d.motif or "").strip():
				frappe.throw(_("Ligne {0} : le motif de la décision est obligatoire.").format(d.idx))
		for r in self.get("regles") or []:
			for champ, libelle in (("ue_classe", _("UE non validées de la classe")),
								   ("ue_precedent", _("UE non validées du niveau précédent"))):
				try:
					deliberation.plage(r.get(champ))
				except ValueError:
					frappe.throw(_("Cas {0} « {1} » : {2} « {3} » invalide (exemples : 0, 1, 1-2, 2+, *).").format(
						r.idx, r.libelle, libelle, r.get(champ)))
			if not (0 < flt(r.seuil_pct) <= 100):
				frappe.throw(_("Cas {0} « {1} » : le seuil doit être compris entre 0 et 100 %.").format(r.idx, r.libelle))
		avant = self.get_doc_before_save()
		if avant and avant.statut == "Appliquée":
			# Une délibération appliquée se modifie après annulation (traçabilité).
			for champ in ("points_jury_max", "seuil_abaisse", "pourcentage_credits_min", "dette_max_credits"):
				if flt(avant.get(champ)) != flt(self.get(champ)):
					frappe.throw(_("Délibération appliquée : annulez l'application avant de modifier ses règles."))
			if _empreinte(avant) != _empreinte(self):
				frappe.throw(_("Délibération appliquée : annulez l'application avant de modifier le barème."))

	@frappe.whitelist()
	def simuler(self):
		_exiger_jury()
		return deliberation.simuler(self)

	@frappe.whitelist()
	def appliquer(self):
		_exiger_jury()
		if self.statut == "Appliquée":
			frappe.throw(_("Cette délibération est déjà appliquée."))
		return deliberation.appliquer(self)

	@frappe.whitelist()
	def annuler_application(self):
		_exiger_jury()
		if self.statut != "Appliquée":
			frappe.throw(_("Cette délibération n'est pas appliquée."))
		return deliberation.annuler(self)
