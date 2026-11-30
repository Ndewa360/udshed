# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Droits académiques par rôle (matrice validée avec l'établissement).

Enseignant simple (rôle Teacher sans autre rôle) :
- ne voit et ne saisit que les notes, copies, fiches de cours et corrections des MATIÈRES QUI LUI SONT
  AFFECTÉES (Course Teacher Item, cours liés d'une séance commune compris) ;
- ne voit pas l'admission, l'inscription, la réinscription, l'anonymat, les actes, les diplômes, ni les
  PV / relevés des autres classes ; voit les requêtes qui lui sont transférées par le doyen / vice-doyen
  et les conseils de discipline dont il est membre.

Coordonnateur : en plus de ses propres matières, LECTURE des notes, PV et résultats des classes qu'il
coordonne (fiche filière, niveau → coordonnateur), modification des fiches de cours de ces classes,
préparation des sessions d'examen. Le rôle est retiré automatiquement quand il ne coordonne plus rien.

Saisie / modification d'une note : UNIQUEMENT l'enseignant de la matière (et l'administrateur système).
La scolarité, la coordination et la direction lisent ; une note se corrige ensuite par une « Correction
Note » approuvée par le doyen / vice-doyen (périmètre de sa faculté).
"""

import frappe
from frappe import _

DAA = "Directeur des Affaires Académiques"
ROLE_ENSEIGNANT, ROLE_COORDONNATEUR = "Teacher", "Coordonateur"
# Rôles qui LISENT les notes, PV et résultats (dans leur périmètre de filières : utils/perimetre.py).
ROLES_LECTURE_NOTES = {"System Manager", "Registration Manager", "Agent de scolarité", "Doyen", "Vice-Doyen", DAA,
					   "Responsable Diplomation"}
# Approbation des corrections de notes (et application des réclamations transférées à l'enseignant).
ROLES_APPROBATION_CORRECTION = {"System Manager", "Doyen", "Vice-Doyen"}


def _roles(user=None):
	return set(frappe.get_roles(user or frappe.session.user))


def est_admin(user=None):
	user = user or frappe.session.user
	return user == "Administrator" or "System Manager" in _roles(user)


def teacher_de(user=None):
	user = user or frappe.session.user
	if not user or user == "Guest":
		return None
	return frappe.db.get_value("Teacher", {"user": user}, "name") or frappe.db.get_value("Teacher", {"email": user}, "name")


# ---------------------------------------------------------------------- #
#  Matières de l'enseignant, classes du coordonnateur
# ---------------------------------------------------------------------- #
def matieres_enseignant(user=None):
	"""Cours de l'année (Teaching Unit) dont l'utilisateur est enseignant, cours liés d'un même groupe compris."""
	teacher = teacher_de(user)
	if not teacher:
		return set()
	directs = set(frappe.get_all("Course Teacher Item", filters={"enseignant": teacher, "parenttype": "Teaching Unit"},
								 pluck="parent"))
	if not directs:
		return set()
	groupes = set(frappe.get_all("Teaching Unit", filters={"name": ["in", list(directs)],
														   "groupe_cours_commun": ["is", "set"]},
								 pluck="groupe_cours_commun")) if frappe.db.has_column("Teaching Unit",
																					  "groupe_cours_commun") else set()
	if groupes:
		directs |= set(frappe.get_all("Teaching Unit", filters={"groupe_cours_commun": ["in", list(groupes)]},
									  pluck="name"))
	return directs


def classes_coordonnees(user=None):
	"""[(filiere, name de la ligne de niveau)] dont l'utilisateur est coordonnateur (fiche filière)."""
	teacher = teacher_de(user)
	if not teacher:
		return []
	return [(r.parent, r.name) for r in frappe.get_all("Field of study Level", filters={
		"coordonateur": teacher, "parenttype": "Field of study"}, fields=["parent", "name"])]


def filieres_coordonnees(user=None):
	return sorted({f for f, _n in classes_coordonnees(user)})


def matieres_coordonnees(user=None):
	"""Cours de l'année des classes coordonnées."""
	classes = classes_coordonnees(user)
	if not classes:
		return set()
	res = set()
	for filiere, niveau in classes:
		res.update(frappe.get_all("Course Field of study level item", filters={
			"filiere": filiere, "niveau": niveau, "parenttype": "Teaching Unit"}, pluck="parent"))
	return res


def est_coordonnateur(user=None):
	return ROLE_COORDONNATEUR in _roles(user) and bool(classes_coordonnees(user))


# ---------------------------------------------------------------------- #
#  Portée de lecture (notes, copies, fiches de cours, corrections)
# ---------------------------------------------------------------------- #
def lecture_libre(user=None):
	"""Vrai si l'utilisateur lit les notes sans limite de matière (son périmètre de filières s'applique)."""
	user = user or frappe.session.user
	return user == "Administrator" or bool(_roles(user) & ROLES_LECTURE_NOTES)


def matieres_lisibles(user=None):
	"""None = toutes (dans le périmètre de filières) ; sinon l'ensemble des cours lisibles."""
	if lecture_libre(user):
		return None
	res = matieres_enseignant(user)
	if ROLE_COORDONNATEUR in _roles(user):
		res |= matieres_coordonnees(user)
	return res


def peut_lire_matiere(teaching_unit, user=None):
	lisibles = matieres_lisibles(user)
	if lisibles is None:
		from udshed.utils import perimetre

		filieres = set(frappe.get_all("Course Field of study level item",
									  filters={"parent": teaching_unit, "parenttype": "Teaching Unit"}, pluck="filiere"))
		return not filieres or any(perimetre.autorisee(f, user) for f in filieres)
	return teaching_unit in lisibles


def peut_saisir_matiere(teaching_unit, user=None):
	"""Saisir / modifier les notes : l'enseignant de la matière, ou l'administrateur système."""
	if est_admin(user):
		return True
	return bool(teaching_unit) and teaching_unit in matieres_enseignant(user)


def peut_modifier_fiche_cours(teaching_unit, user=None):
	"""Fiche du cours de l'année : coordonnateur de la classe, gestionnaire du planning, administrateur."""
	user = user or frappe.session.user
	if est_admin(user):
		return True
	if not (_roles(user) & {"Planning Manager", ROLE_COORDONNATEUR}):
		return False
	from udshed.api.planning_permission import get_scope

	return teaching_unit in set(get_scope(user).get("teaching_units") or [])


def exiger_lecture_matiere(teaching_unit, user=None):
	if not peut_lire_matiere(teaching_unit, user):
		frappe.throw(_("Vous n'êtes pas autorisé(e) à consulter les notes de la matière <b>{0}</b> : elle ne vous est "
					   "pas affectée.").format(_intitule(teaching_unit)), frappe.PermissionError)


def exiger_saisie_matiere(teaching_unit, user=None):
	if not peut_saisir_matiere(teaching_unit, user):
		frappe.throw(_("Seul l'enseignant chargé de la matière <b>{0}</b> saisit et modifie ses notes. Une note déjà "
					   "saisie se corrige par une demande de correction.").format(_intitule(teaching_unit)),
					 frappe.PermissionError)


def _intitule(teaching_unit):
	return frappe.db.get_value("Teaching Unit", teaching_unit, "intitule_cours") or teaching_unit


def condition_matieres(table, champ="teaching_unit", user=None):
	"""Condition SQL des listes : "" sans limite, sinon les cours lisibles."""
	lisibles = matieres_lisibles(user)
	if lisibles is None:
		return ""
	if not lisibles:
		return "1=0"
	return f"`tab{table}`.`{champ}` in ({', '.join(frappe.db.escape(t) for t in sorted(lisibles))})"


# ---------------------------------------------------------------------- #
#  Corrections de notes
# ---------------------------------------------------------------------- #
def peut_approuver_correction(user=None, teaching_unit=None):
	user = user or frappe.session.user
	if est_admin(user):
		return True
	if not (_roles(user) & ROLES_APPROBATION_CORRECTION):
		return False
	if not teaching_unit:
		return True
	from udshed.utils import perimetre

	filieres = set(frappe.get_all("Course Field of study level item",
								  filters={"parent": teaching_unit, "parenttype": "Teaching Unit"}, pluck="filiere"))
	return not filieres or any(perimetre.autorisee(f, user) for f in filieres)


def exiger_demande_correction(teaching_unit, user=None):
	"""Demander une correction : l'enseignant de la matière ; le doyen / vice-doyen (qui l'applique aussitôt)."""
	if peut_saisir_matiere(teaching_unit, user) or peut_approuver_correction(user, teaching_unit):
		return
	frappe.throw(_("Seul l'enseignant de la matière <b>{0}</b> (ou le doyen / vice-doyen) peut demander la correction "
				   "d'une note.").format(_intitule(teaching_unit)), frappe.PermissionError)


# ---------------------------------------------------------------------- #
#  Rôle Coordonateur : suit la fiche filière
# ---------------------------------------------------------------------- #
def synchroniser_coordonnateurs():
	"""Ajoute le rôle aux enseignants désignés coordonnateurs, le retire à ceux qui ne coordonnent plus rien
	(uniquement pour les comptes liés à une fiche enseignant : un rôle donné à la main à un autre compte reste)."""
	designes = set(frappe.get_all("Field of study Level", filters={"coordonateur": ["is", "set"], "parenttype": "Field of study"},
								  pluck="coordonateur"))
	users_designes = {frappe.db.get_value("Teacher", t, "user") for t in designes} - {None, ""}
	for user in users_designes:
		if frappe.db.exists("User", user) and not frappe.db.exists("Has Role", {"parent": user, "role": ROLE_COORDONNATEUR,
																			   "parenttype": "User"}):
			_changer_role(user, ajouter=True)
	enseignants = set(frappe.get_all("Teacher", filters={"user": ["is", "set"]}, pluck="user"))
	for user in frappe.get_all("Has Role", filters={"role": ROLE_COORDONNATEUR, "parenttype": "User"}, pluck="parent"):
		if user in enseignants and user not in users_designes:
			_changer_role(user, ajouter=False)


def _changer_role(user, ajouter):
	"""Conséquence de la fiche filière : faite quel que soit l'utilisateur qui l'enregistre."""
	doc = frappe.get_doc("User", user)
	if ajouter:
		doc.append("roles", {"role": ROLE_COORDONNATEUR})
	else:
		doc.set("roles", [r for r in doc.roles if r.role != ROLE_COORDONNATEUR])
	doc.flags.ignore_permissions = True
	doc.save(ignore_permissions=True)
