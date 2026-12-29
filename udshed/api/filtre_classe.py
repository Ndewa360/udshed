"""Filtre « Classe » commun aux pages Planning, Grille d'enseignement, Fiches de cours et Saisie des notes :
une classe (filière + niveau) choisie dans un seul champ avec recherche, à la place de Faculté, Filière et Niveau.

La liste dépend du rôle et de la page :
- administrateur : toutes les classes ;
- coordonnateur / gestionnaire de planning : ses classes ;
- personnel en consultation (scolarité, décanat, DAA…) : les classes de son périmètre ;
- enseignant (fiches de cours, saisie des notes) : les classes de ses matières de l'année (cours liés compris).

Les droits restent vérifiés par chaque page côté serveur : cette liste ne fait que proposer les classes utiles."""

import frappe

import udshed.api.planning_permission as planning_permission

USAGES = ("planning", "grille", "cours", "notes")


def _niveaux_des_matieres(matieres, academic_year=None):
	if not matieres:
		return set()
	filtres = {"parent": ["in", list(matieres)], "parenttype": "Teaching Unit"}
	if academic_year:
		filtres["parent"] = ["in", frappe.get_all("Teaching Unit", filters={
			"name": ["in", list(matieres)], "academic_year": academic_year}, pluck="name") or [""]]
	return {str(n) for n in frappe.get_all("Course Field of study level item", filters=filtres, pluck="niveau") if n}


def niveaux_autorises(usage="planning", academic_year=None, user=None):
	"""None = toutes les classes ; sinon l'ensemble des lignes de niveau (Field of study Level) proposées."""
	from udshed.utils import acces, perimetre

	scope = planning_permission.get_scope(user)
	if scope["is_admin"]:
		return None
	niveaux = set()
	if scope["can_plan"] or scope.get("lecteur"):
		niveaux |= {str(n) for n in scope["niveaux"]}
	if usage in ("cours", "notes"):
		lisibles = acces.matieres_lisibles(user)
		if lisibles is None:
			filieres = perimetre.filieres(user)
			if filieres is None:
				return None
			niveaux |= {str(n) for n in frappe.get_all("Field of study Level", filters={
				"parent": ["in", filieres or [""]], "parenttype": "Field of study"}, pluck="name")}
		else:
			niveaux |= _niveaux_des_matieres(lisibles, academic_year)
	return niveaux


@frappe.whitelist()
def classes(usage="planning", academic_year=None):
	"""[{value: ligne de niveau, label: « Filière — Niveau », description, filiere, faculty, niveau_label}]"""
	if usage not in USAGES:
		frappe.throw(frappe._("Usage inconnu : {0}").format(usage), frappe.ValidationError)
	niveaux = niveaux_autorises(usage, academic_year)
	if niveaux is not None and not niveaux:
		return []
	condition, params = "", {}
	if niveaux is not None:
		condition, params = "and fsl.name in %(niveaux)s", {"niveaux": tuple(niveaux)}
	lignes = frappe.db.sql(f"""
		select fsl.name as value, fsl.level, fs.name as filiere, fs.name_of_field, fs.field_of_study_code as code,
			fs.faculte as faculty
		from `tabField of study Level` fsl
		join `tabField of study` fs on fs.name = fsl.parent
		where fsl.parenttype = 'Field of study' {condition}
		order by fs.name_of_field, fsl.idx""", params, as_dict=True)
	return [{
		"value": l.value,
		"label": "{0} — {1}".format(l.name_of_field or l.filiere, l.level or ""),
		"description": " · ".join(x for x in [l.code, l.faculty] if x),
		"filiere": l.filiere,
		"faculty": l.faculty,
		"niveau_label": l.level,
	} for l in lignes]
