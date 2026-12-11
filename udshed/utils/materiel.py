# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Matériel pédagogique (vidéoprojecteurs, rallonges, sonorisation…) et son usage au planning.

- Fiche « Materiel Pedagogique » : catégorie, code d'inventaire, quantité, état, emplacement et
  suivi (pannes, réparations, prêts, réforme).
- Au planning, on choisit le matériel utilisé par une séance. Un matériel hors service ou inactif
  n'est pas réservable, et deux séances du même créneau ne peuvent pas utiliser plus d'unités qu'il
  n'en existe.
"""

import frappe
from frappe import _
from frappe.utils import cint, getdate


def valider(doc):
	if cint(doc.quantite) < 0:
		frappe.throw(_("La quantité ne peut pas être négative."))
	for r in doc.get("suivi") or []:
		if not r.par:
			r.par = frappe.session.user
	# Seule une ligne de suivi AJOUTÉE change l'état (panne → à réparer, réparation → bon, réforme/perte → hors service).
	avant = doc.get_doc_before_save()
	nouvelles = (doc.get("suivi") or [])[len(avant.get("suivi") or []) if avant else 0:]
	dernier = nouvelles[-1] if nouvelles else None
	if dernier and dernier.evenement == "Panne" and doc.etat == "Bon":
		doc.etat = "À réparer"
	elif dernier and dernier.evenement in ("Réforme", "Perte"):
		doc.etat, doc.actif = "Hors service", 0
	elif dernier and dernier.evenement == "Réparation" and doc.etat == "À réparer":
		doc.etat = "Bon"


def _utilise(materiel, jour, period, sauf=None):
	"""Unités de ce matériel déjà réservées par d'autres séances du même créneau."""
	from udshed.utils.planning_conflits import periodes_qui_se_chevauchent

	jour = getdate(jour)
	periodes = periodes_qui_se_chevauchent(period)
	cles = {f"p{i}": p for i, p in enumerate(periodes or [""])}
	params = {"materiel": materiel, "jour": jour, "sauf": str(sauf or ""), **cles}
	placeholders = ", ".join(f"%({cle})s" for cle in cles)
	lignes = frappe.db.sql(f"""
		select coalesce(sum(m.quantite), 0)
		from `tabPlanning Materiel` m
		inner join `tabPlanning Item` p on p.name = m.parent and m.parenttype = 'Planning Item'
		where m.materiel = %(materiel)s and p.period in ({placeholders}) and p.status != 'Annulée'
			and date(p.date) = %(jour)s and p.name != %(sauf)s
	""", params)
	return cint(lignes[0][0]) if lignes else 0


def controler_seance(doc, method=None):
	"""Hook « validate » d'une séance : matériel réservable et disponible sur le créneau."""
	if not doc.get("materiels") or doc.status == "Annulée":
		return
	vus = set()
	for r in doc.materiels:
		if r.materiel in vus:
			frappe.throw(_("Le matériel {0} figure deux fois sur la séance.").format(r.designation or r.materiel))
		vus.add(r.materiel)
		m = frappe.db.get_value("Materiel Pedagogique", r.materiel, ["designation", "quantite", "etat", "actif"], as_dict=True)
		if not m:
			frappe.throw(_("Matériel introuvable : {0}").format(r.materiel))
		if not cint(m.actif) or m.etat != "Bon":
			frappe.throw(_("{0} n'est pas utilisable ({1}).").format(m.designation, m.etat if cint(m.actif) else _("inactif")))
		pris = _utilise(r.materiel, doc.date, doc.period, None if doc.is_new() else doc.name)
		if pris + (cint(r.quantite) or 1) > cint(m.quantite):
			frappe.throw(_("{0} : {1} unité(s) déjà réservée(s) sur ce créneau, {2} au total.").format(
				m.designation, pris, cint(m.quantite)), title=_("Matériel indisponible"))


def disponibles(jour, period, sauf=None):
	"""[{value, label, description, restant}] : matériel réservable, avec les unités restantes sur le créneau."""
	res = []
	for m in frappe.get_all("Materiel Pedagogique", filters={"actif": 1, "etat": "Bon"},
							fields=["name", "designation", "categorie", "quantite"], order_by="categorie, designation"):
		restant = cint(m.quantite) - _utilise(m.name, jour, period, sauf)
		res.append({"value": m.name, "label": m.designation,
					"description": _("{0} — {1} disponible(s)").format(m.categorie, max(restant, 0)), "restant": restant})
	return res


def noms_par_seance(seances):
	"""{séance: "Vidéoprojecteur, Rallonge"} pour l'affichage du planning."""
	if not seances:
		return {}
	res = {}
	for r in frappe.get_all("Planning Materiel", filters={"parenttype": "Planning Item", "parent": ["in", list(seances)]},
							fields=["parent", "designation", "materiel", "quantite"]):
		nom = r.designation or r.materiel
		res.setdefault(r.parent, []).append(nom if cint(r.quantite) <= 1 else f"{nom} ×{cint(r.quantite)}")
	return {k: ", ".join(v) for k, v in res.items()}
