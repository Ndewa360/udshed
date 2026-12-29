# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Écran « Matières liées » de la grille : UE liées entre classes et correspondance une à une de leurs matières.

Deux UE liées (même code, intitulé propre à chaque classe) impliquent une bijection entre leurs matières ; elle est
proposée (même code, même intitulé, ordre de la grille) et se corrige ici. Aucun intitulé n'est renommé.
Voir udshed/utils/liaisons.py.
"""

import frappe
from frappe import _

from udshed.api import planning_permission
from udshed.utils import liaisons


def _ue_classe(ue_code, academic_year, faculty, filiere, niveau, semestre):
	planning_permission.assert_can_manage_grid(academic_year, faculty, filiere, niveau, semestre)
	nom = liaisons.ue_de_la_classe(ue_code, academic_year, filiere, niveau)
	if not nom:
		frappe.throw(_("Cette UE n'appartient pas à la grille de cette classe."))
	return nom


@frappe.whitelist()
def etat_ue(ue_code, academic_year, faculty, filiere, niveau, semestre):
	"""UE liées, correspondance actuelle et proposée, et UE des autres classes qu'on peut lier à celle-ci."""
	nom = _ue_classe(ue_code, academic_year, faculty, filiere, niveau, semestre)
	groupe = frappe.db.get_value("Teaching Unit Value", nom, liaisons.CHAMP_UE)
	classe = (filiere, str(niveau))
	semestre_ue = frappe.db.get_value("Teaching Unit Value", nom, "semestre")
	liables = []
	for u in frappe.get_all("Teaching Unit Value", filters={"academic_year": academic_year, "name": ["!=", nom],
															"code": ["!=", liaisons.SANS_UE]},
							fields=["name", "code", "intitule", "semestre", liaisons.CHAMP_UE], order_by="code asc"):
		if groupe and u.get(liaisons.CHAMP_UE) == groupe:
			continue
		classes = liaisons.classes_ue(u.name)
		# Autre semestre : accepté seulement au sein d'un même niveau.
		if semestre_ue and u.semestre and u.semestre != semestre_ue and \
				len(liaisons.niveaux_des_classes(classes | {classe})) > 1:
			continue
		if classes and classe not in classes:
			liables.append({"name": u.name, "code": u.code, "intitule": u.intitule,
							"classes": [liaisons._libelle(f, n) for f, n in sorted(classes)]})
	res = {"ue": nom, "groupe": groupe, "liables": liables}
	if groupe:
		res.update(liaisons.etat_groupe(groupe))
		res["proposition"] = liaisons.proposer_paires(groupe)
	return res


@frappe.whitelist(methods=["POST"])
def lier(ue_code, academic_year, faculty, filiere, niveau, semestre, autre_ue):
	"""Lie l'UE de la classe à l'UE d'une autre classe ; leurs matières sont appairées (corrigeable)."""
	nom = _ue_classe(ue_code, academic_year, faculty, filiere, niveau, semestre)
	if (filiere, str(niveau)) in liaisons.classes_ue(autre_ue):
		frappe.throw(_("Une classe ne peut pas lier deux de ses propres UE."))
	semestres = {frappe.db.get_value("Teaching Unit Value", u, "semestre") for u in (nom, autre_ue)} - {None, ""}
	niveaux = liaisons.niveaux_des_classes(liaisons.classes_ue(autre_ue) | {(filiere, str(niveau))})
	if len(semestres) > 1 and len(niveaux) > 1:
		frappe.throw(_("Des UE de semestres différents ne peuvent être liées que si elles sont du même niveau "
					   "(ici : {0}).").format(", ".join(sorted(niveaux))), title=_("Niveaux différents"))
	groupe = liaisons.lier_ues([nom, autre_ue])
	return liaisons.etat_groupe(groupe)


@frappe.whitelist(methods=["POST"])
def delier(ue_code, academic_year, faculty, filiere, niveau, semestre):
	nom = _ue_classe(ue_code, academic_year, faculty, filiere, niveau, semestre)
	liaisons.delier_ue(nom)
	return {"ue": nom, "groupe": None}


@frappe.whitelist(methods=["POST"])
def enregistrer_paires(ue_code, academic_year, faculty, filiere, niveau, semestre, lignes):
	"""Correspondance choisie : [{ue: matière}], une ligne par groupe de matières liées entre elles."""
	nom = _ue_classe(ue_code, academic_year, faculty, filiere, niveau, semestre)
	groupe = frappe.db.get_value("Teaching Unit Value", nom, liaisons.CHAMP_UE)
	if not groupe:
		frappe.throw(_("Cette UE n'est liée à aucune autre UE."))
	lignes = frappe.parse_json(lignes) if isinstance(lignes, str) else lignes
	lignes = [{ue: tu for ue, tu in (l or {}).items() if tu} for l in lignes or []]
	return liaisons.appliquer_paires(groupe, [l for l in lignes if l])
