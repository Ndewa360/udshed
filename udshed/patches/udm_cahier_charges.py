"""Lot « cahier des charges UdM » : rôles du Rectorat et de la Présidence, valeurs par défaut des
réglages (destinataires des requêtes, moyens de paiement, pièces exigées) et modèles des nouveaux
documents (cahier de texte, feuilles de présence, surveillance, ticket, moratoire, discipline)."""

import frappe
from frappe.utils import cint

ROLES = ("Recteur", "Vice-Recteur", "Président")


def execute():
	for role in ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(ignore_permissions=True)

	from udshed.api.requetes import DEFAUTS as DESTINATAIRES
	from udshed.utils.dossier_enseignant import DEFAUTS as PIECES_ENS
	from udshed.utils.pieces_candidature import DEFAUTS as PIECES_CAND
	from udshed.utils.tickets import MOYENS

	s = frappe.get_single("Udshed Setting")
	if not s.get("destinataires_requetes"):
		for type_requete, destinataire in DESTINATAIRES.items():
			s.append("destinataires_requetes", {"type_requete": type_requete, "destinataire": destinataire})
	if not s.get("moyens_paiement"):
		for moyen in MOYENS:
			s.append("moyens_paiement", {"moyen": moyen, "actif": 1, "instructions": ""})
	if not s.get("pieces_candidature"):
		for piece, niveaux, obligatoire, champ in PIECES_CAND:
			s.append("pieces_candidature", {"piece": piece, "niveaux": niveaux, "obligatoire": obligatoire,
											"champ_formulaire": champ})
	if not s.get("pieces_enseignant"):
		for piece, obligatoire, annuelle, vacataires in PIECES_ENS:
			s.append("pieces_enseignant", {"type_piece": piece, "obligatoire": obligatoire, "annuelle": annuelle,
										   "vacataires_seulement": vacataires})
	for champ, valeur in (("validite_ticket_jours", 7), ("surveillants_par_salle", 2), ("rappel_cahier_texte_jours", 2)):
		if not cint(s.get(champ)):
			s.set(champ, valeur)
	# Contrôles activés par défaut (champs nouveaux d'un DocType Single : pas de valeur par défaut en base).
	for champ in ("exiger_pieces_candidature", "exiger_convention_vacataire"):
		if not frappe.db.sql("select 1 from `tabSingles` where doctype = 'Udshed Setting' and field = %s", champ):
			s.set(champ, 1)
	s.flags.ignore_mandatory = True
	s.flags.ignore_permissions = True
	s.save()

	from udshed.utils.actes import creer_modeles_defaut

	creer_modeles_defaut()
