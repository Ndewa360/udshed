# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Saisie groupée des notes d'une matière enseignée à plusieurs classes (tronc commun ou matières liées).

Un seul écran liste les étudiants de toutes les classes de la matière, regroupés par classe. Chaque note est
enregistrée dans la matière de la classe de l'étudiant, par les fonctions de la saisie classique
(udshed.api.saisie_notes) : mêmes contrôles (enseignant de la matière, période de saisie, anonymat, session,
programmation) et même calcul. Les crédits, résultats, délibérations et PV restent propres à chaque classe.
"""

import frappe
from frappe import _

from udshed.api import saisie_notes

EVALUATIONS = {"cc": "CC", "examen": "Examen", "rattrapage": "Rattrapage"}


def _libelle_filiere(filiere):
	return frappe.db.get_value("Field of study", filiere, "name_of_field") or filiere


def classes_de_la_matiere(teaching_unit):
	"""Classes de la matière : celles du cours (tronc commun) et celles des cours liés. Une entrée par classe."""
	from udshed.utils import grille
	from udshed.utils.planning_conflits import groupe_du_cours

	res = []
	for tu in sorted(groupe_du_cours(teaching_unit)):
		info = frappe.db.get_value("Teaching Unit", tu, ["name", "course", "intitule_cours", "semestre", "type_ue",
														 "academic_year"], as_dict=True)
		if not info:
			continue
		for filiere, niveau_id in sorted(grille.classes_du_cours(tu)):
			res.append({
				"teaching_unit": tu, "code": info.course, "intitule": info.intitule_cours, "semestre": info.semestre,
				"academic_year": info.academic_year, "avec_tp": (info.type_ue or "") == "Avec TP",
				"filiere": filiere, "filiere_label": _libelle_filiere(filiere), "niveau": grille.libelle_niveau(niveau_id),
			})
	return res


@frappe.whitelist()
def matieres(academic_year, semestre=None):
	"""Matières de l'utilisateur enseignées à plusieurs classes (une entrée par groupe)."""
	from udshed.utils import acces
	from udshed.utils.planning_conflits import groupe_du_cours

	lisibles = acces.matieres_lisibles()
	filtres = {"academic_year": academic_year}
	if semestre:
		filtres["semestre"] = semestre
	if lisibles is not None:
		filtres["name"] = ["in", sorted(lisibles) or [""]]
	propres = acces.matieres_enseignant()
	vus, res = set(), []
	for tu in frappe.get_all("Teaching Unit", filters=filtres, fields=["name", "course", "intitule_cours", "semestre"],
							 order_by="intitule_cours asc"):
		groupe = frozenset(groupe_du_cours(tu.name))
		if groupe in vus:
			continue
		classes = classes_de_la_matiere(tu.name)
		if len(classes) < 2:
			continue
		vus.add(groupe)
		# Représentant : une matière que l'utilisateur enseigne, si possible.
		representant = next((t for t in sorted(groupe) if t in propres), tu.name)
		res.append({"teaching_unit": representant, "code": tu.course, "intitule": tu.intitule_cours,
					"semestre": tu.semestre, "classes": [f"{c['filiere_label']} — {c['niveau']}" for c in classes]})
	return res


def _message(e):
	return frappe.utils.strip_html(str(e)) or e.__class__.__name__


@frappe.whitelist()
def charger(teaching_unit, evaluation="examen"):
	"""Données de saisie de chaque classe de la matière (lecture seule pour une classe non modifiable)."""
	from udshed.utils import acces

	if evaluation not in EVALUATIONS:
		frappe.throw(_("Évaluation inconnue : {0}").format(evaluation))
	acces.exiger_lecture_matiere(teaching_unit)
	blocs = []
	for c in classes_de_la_matiere(teaching_unit):
		bloc = {**c, "lignes": [], "rattrapage": {}, "modifiable": False, "ouverte": False, "message": "", "erreur": ""}
		nb_messages = len(frappe.local.message_log or [])
		try:
			data = saisie_notes.charger_data(c["academic_year"], c["filiere"], c["niveau"], c["semestre"],
											 c["teaching_unit"], EVALUATIONS[evaluation])
			etat = (data.get("saisie") or {}).get(evaluation) or {}
			# Mêmes colonnes que l'écran de saisie (CC1, CC2…, CCTP, TP / EXAM, EXAMTP, rapport…).
			colonnes = (data.get("colonnes") or {}).get("cc" if evaluation == "cc" else "examen") or []
			if evaluation == "rattrapage":
				colonnes = [{"field": "rattrapage", "label": _("Rattrapage"), "type": "rattrapage"}]
			bloc.update(lignes=data.get("lignes") or [], modifiable=bool(data.get("modifiable")), colonnes=colonnes,
						ouverte=bool(etat.get("ouverte", True)), message=etat.get("message") or "",
						rattrapage={l["student"]: (l.get("rattrapage") or {}).get("valeur") for l in data.get("lignes") or []})
		except (frappe.PermissionError, frappe.ValidationError) as e:
			bloc["erreur"] = _message(e)
		finally:
			if frappe.local.message_log is not None:
				del frappe.local.message_log[nb_messages:]
		blocs.append(bloc)
	return {"evaluation": evaluation, "blocs": blocs}


@frappe.whitelist(methods=["POST"])
def enregistrer(teaching_unit, evaluation, blocs):
	"""Enregistre les notes de chaque classe dans sa propre matière. Une classe refusée (période close, code
	d'anonymat…) n'empêche pas l'enregistrement des autres ; le bilan indique le sort de chaque classe."""
	if evaluation not in EVALUATIONS:
		frappe.throw(_("Évaluation inconnue : {0}").format(evaluation))
	blocs = frappe.parse_json(blocs) if isinstance(blocs, str) else (blocs or [])
	classes = {(c["teaching_unit"], c["filiere"], c["niveau"]): c for c in classes_de_la_matiere(teaching_unit)}
	bilan = []
	for b in blocs:
		cle = (b.get("teaching_unit"), b.get("filiere"), b.get("niveau"))
		c = classes.get(cle)
		if not c:
			frappe.throw(_("La classe {0} {1} ne fait pas partie de cette matière.").format(b.get("filiere"), b.get("niveau")))
		rows = b.get("rows") or []
		if not rows:
			continue
		point = "saisie_groupee"
		nb_messages = len(frappe.local.message_log or [])
		frappe.db.savepoint(point)
		try:
			if evaluation == "rattrapage":
				r = saisie_notes.enregistrer_rattrapage(c["academic_year"], c["filiere"], c["niveau"], c["semestre"],
														 c["teaching_unit"], rows)
			else:
				r = saisie_notes.enregistrer_evaluations(c["academic_year"], c["filiere"], c["niveau"], c["semestre"],
														  c["teaching_unit"], rows, type_dexamen=EVALUATIONS[evaluation])
			bilan.append({"classe": f"{c['filiere_label']} — {c['niveau']}", "enregistrees": r.get("saved", 0)})
		except (frappe.PermissionError, frappe.ValidationError) as e:
			frappe.db.rollback(save_point=point)
			bilan.append({"classe": f"{c['filiere_label']} — {c['niveau']}", "enregistrees": 0, "erreur": _message(e)})
		finally:
			if frappe.local.message_log is not None:
				del frappe.local.message_log[nb_messages:]
	return {"bilan": bilan}
