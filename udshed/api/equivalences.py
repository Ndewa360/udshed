# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Écran des équivalences entre grilles (Equivalence UE).

ues_de_la_filiere          recherche d'UE (champs Link) limitée à une filière
ues_a_faire_correspondre   UE de l'année précédente qui n'ont aucune UE pour les reprendre dans la
                           grille de l'année cible (ni même code, ni remplacement déclaré) : ce sont
                           celles qu'il faut faire correspondre, sinon les dettes restent sur l'ancienne
                           grille. Indique combien d'étudiants ont une dette sur chacune.
"""

import frappe
from frappe import _


def _ues_filiere(filiere, academic_year=None):
	tus = frappe.get_all("Course Field of study level item", filters={"filiere": filiere, "parenttype": "Teaching Unit"},
						 pluck="parent")
	if not tus:
		return []
	filtres = {"name": ["in", tus], "unite_de_valeur": ["is", "set"]}
	if academic_year:
		filtres["academic_year"] = academic_year
	return sorted(set(frappe.get_all("Teaching Unit", filters=filtres, pluck="unite_de_valeur")))


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def ues_de_la_filiere(doctype, txt, searchfield, start, page_len, filters, **kwargs):
	filiere = (filters or {}).get("filiere") if isinstance(filters, dict) else None
	noms = _ues_filiere(filiere) if filiere else None
	conditions = {"name": ["in", noms or ["∅"]]} if filiere else {}
	ou = [["code", "like", f"%{txt}%"], ["intitule", "like", f"%{txt}%"]] if txt else None
	lignes = frappe.get_all("Teaching Unit Value", filters=conditions, or_filters=ou,
							fields=["name", "code", "intitule", "academic_year"], order_by="academic_year desc, code asc",
							start=start, page_length=page_len)
	return [(l.name, l.code, l.intitule or "", l.academic_year) for l in lignes]


def _annee_precedente(annee):
	try:
		debut, fin = (int(x) for x in str(annee).split("-"))
		return f"{debut - 1}-{fin - 1}"
	except (TypeError, ValueError):
		return None


@frappe.whitelist()
def ues_a_faire_correspondre(filiere, annee_cible):
	from udshed.utils.acquis import ue_equivalente

	if not frappe.has_permission("Equivalence UE", "create"):
		frappe.throw(_("Réservé à la scolarité et à la coordination."), frappe.PermissionError)
	annee_source = _annee_precedente(annee_cible)
	res = []
	for ue in _ues_filiere(filiere, annee_source):
		if ue_equivalente(ue, annee_cible, filiere):
			continue
		info = frappe.db.get_value("Teaching Unit Value", ue, ["code", "intitule"], as_dict=True) or {}
		dettes = frappe.db.count("Resultat UE", {"teaching_unit_value": ue, "statut": ["!=", "Validé"]})
		res.append({"ue": ue, "code": info.get("code"), "intitule": info.get("intitule"), "etudiants_en_dette": dettes})
	return {"annee_source": annee_source, "annee_cible": annee_cible, "ues": res,
			"nouvelles": [{"ue": u, "code": frappe.db.get_value("Teaching Unit Value", u, "code"),
						   "intitule": frappe.db.get_value("Teaching Unit Value", u, "intitule")}
						  for u in _ues_filiere(filiere, annee_cible)]}


@frappe.whitelist(methods=["POST"])
def declarer(filiere, ancienne_ue, nouvelle_ue, motif=None):
	doc = frappe.get_doc({"doctype": "Equivalence UE", "filiere": filiere, "type_equivalence": "UE",
						  "ancienne_ue": ancienne_ue, "nouvelle_ue": nouvelle_ue, "motif": motif})
	doc.insert()
	return doc.name
