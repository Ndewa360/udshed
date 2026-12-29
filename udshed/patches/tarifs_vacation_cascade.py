# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Tarifs des vacations : les « Barèmes de vacation » deviennent la cascade configuration générale (Paramètres) >
faculté > filière > niveau (utils/bareme_vacations.py).

Reprise, pour chaque portée, du barème actif de l'année courante (sinon sans année, sinon le plus récent) :
  - général : taux « Tous » par grade et prestations → Paramètres (les grades déjà renseignés gardent leur taux) ;
  - faculté → fiche de la faculté ; filière (et son niveau ou son cycle) → fiche de la filière ;
  - une ligne « tous les grades » est reprise pour chaque grade ; un barème restreint à un cycle de faculté, ou une
    ligne CM/TD/TP du barème général, n'a pas d'équivalent : il est noté dans le journal d'erreurs.
Montants des prestations (ancien champ du catalogue) → configuration générale. Les doctypes « Bareme Vacation »
sont ensuite supprimés.
"""

import frappe
from frappe.utils import flt

from udshed.utils import bareme_vacations as bv

ANCIENS = ("Bareme Vacation Taux", "Bareme Vacation Prestation", "Bareme Vacation")


def execute():
	frappe.reload_doc("udshed", "doctype", "tarif_vacation")
	frappe.reload_doc("udshed", "doctype", "tarif_prestation_vacation")
	nonrepris = []
	reglages = frappe.get_single("Udshed Setting")
	_prestations_du_catalogue(reglages)
	if frappe.db.table_exists("Bareme Vacation"):
		_reprendre_baremes(reglages, nonrepris)
	reglages.flags.ignore_mandatory = True
	reglages.flags.ignore_permissions = True
	reglages.save()
	bv.creer_prestations_defaut()
	if nonrepris:
		frappe.log_error(title="Tarifs des vacations : règles non reprises", message="\n".join(nonrepris))
	for doctype in ANCIENS:
		if frappe.db.exists("DocType", doctype):
			frappe.delete_doc("DocType", doctype, force=1, ignore_permissions=True, ignore_missing=True)


def _prestations_du_catalogue(reglages):
	if not frappe.db.has_column("Prestation Vacation", "montant_defaut"):
		return
	presentes = {r.prestation for r in reglages.get("prestations_vacation") or []}
	for p in frappe.db.sql("SELECT name, montant_defaut FROM `tabPrestation Vacation`", as_dict=True):
		if p.name not in presentes:
			reglages.append("prestations_vacation", {"prestation": p.name, "montant": flt(p.montant_defaut)})


def _lignes_taux(bareme, nonrepris, avec_types=True):
	lignes = []
	for r in frappe.db.sql("""SELECT grade, type_seance, prix_heure FROM `tabBareme Vacation Taux`
							   WHERE parent = %s ORDER BY idx""", bareme.name, as_dict=True):
		type_seance = r.type_seance or "Tous"
		if type_seance != "Tous" and not avec_types:
			nonrepris.append(f"{bareme.libelle or bareme.name} : ligne {r.grade or 'tous les grades'} {type_seance}")
			continue
		for grade in ([r.grade] if r.grade else bv._grades_options()):
			lignes.append({"grade": grade, "type_seance": type_seance, "prix_heure": flt(r.prix_heure)})
	return lignes


def _lignes_prestations(bareme):
	return [{"prestation": r.prestation, "montant": flt(r.montant)} for r in frappe.db.sql(
		"""SELECT prestation, montant FROM `tabBareme Vacation Prestation` WHERE parent = %s ORDER BY idx""",
		bareme.name, as_dict=True) if r.prestation]


def _ajouter(doc, champ, lignes, cle):
	"""Ajoute les lignes absentes (une ligne précise déjà présente l'emporte)."""
	vues = {cle(r) for r in doc.get(champ) or []}
	for ligne in lignes:
		if cle(frappe._dict(ligne)) not in vues:
			vues.add(cle(frappe._dict(ligne)))
			doc.append(champ, ligne)


def _reprendre_baremes(reglages, nonrepris):
	courante = frappe.db.get_single_value("Udshed Setting", "current_year")
	baremes = frappe.db.sql("""SELECT name, libelle, portee, academic_year, faculte, filiere, niveau, cycle, creation
							   FROM `tabBareme Vacation` WHERE actif = 1""", as_dict=True)
	par_portee = {}
	for b in baremes:
		rang = (0 if b.academic_year == courante else 1 if not b.academic_year else 2, -b.creation.timestamp())
		cle = (b.portee, b.faculte, b.filiere, b.niveau, b.cycle)
		if cle not in par_portee or rang < par_portee[cle][0]:
			par_portee[cle] = (rang, b)
	cle_taux = lambda r: (r.get("niveau") or "", r.grade, r.type_seance or "Tous")  # noqa: E731
	cle_prest = lambda r: (r.get("niveau") or "", r.prestation)  # noqa: E731
	# Le plus précis d'abord : il l'emporte en cas de doublon.
	for _rang, b in sorted(par_portee.values(), key=lambda x: (0 if x[1].niveau else 1 if x[1].cycle else 2)):
		if b.portee == "Général":
			if b.cycle:
				nonrepris.append(f"{b.libelle or b.name} : barème général restreint au cycle {b.cycle}")
				continue
			connus = {r.grade for r in reglages.get("configuration_des_paiements_par_grade") or []}
			for ligne in _lignes_taux(b, nonrepris, avec_types=False):
				if ligne["grade"] not in connus:
					connus.add(ligne["grade"])
					reglages.append("configuration_des_paiements_par_grade",
									{"grade": ligne["grade"], "prix_heure": ligne["prix_heure"]})
			existantes = {r.prestation: r for r in reglages.get("prestations_vacation") or []}
			for p in _lignes_prestations(b):
				if p["prestation"] in existantes:
					existantes[p["prestation"]].montant = p["montant"]
				else:
					reglages.append("prestations_vacation", p)
			continue
		if b.portee == "Faculté":
			if b.cycle or not b.faculte or not frappe.db.exists("Faculty", b.faculte):
				nonrepris.append(f"{b.libelle or b.name} : barème de faculté restreint au cycle {b.cycle}"
								 if b.cycle else f"{b.libelle or b.name} : faculté introuvable")
				continue
			doc = frappe.get_doc("Faculty", b.faculte)
			niveaux = [None]
		else:
			if not b.filiere or not frappe.db.exists("Field of study", b.filiere):
				nonrepris.append(f"{b.libelle or b.name} : filière introuvable")
				continue
			doc = frappe.get_doc("Field of study", b.filiere)
			if b.niveau:
				niveaux = [r.level for r in doc.field_of_study_level if r.name == b.niveau and r.level]
			elif b.cycle:
				niveaux = sorted({r.level for r in doc.field_of_study_level if r.cycle == b.cycle and r.level})
			else:
				niveaux = [None]
			if not niveaux:
				nonrepris.append(f"{b.libelle or b.name} : niveau introuvable dans la filière")
				continue
		doc.tarifs_vacation = bv.SPECIFIER
		taux, prestations = _lignes_taux(b, nonrepris), _lignes_prestations(b)
		for niveau in niveaux:
			_ajouter(doc, "taux_vacation", [{**t, "niveau": niveau} for t in taux], cle_taux)
			_ajouter(doc, "prestations_vacation", [{**p, "niveau": niveau} for p in prestations], cle_prest)
		doc.flags.ignore_permissions = True
		doc.flags.ignore_mandatory = True
		doc.save()
