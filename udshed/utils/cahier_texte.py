# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Cahier de texte, compte rendu de cours et feuilles de présence.

Cahier de texte : pour chaque séance du planning, l'enseignant (ou le décanat, la scolarité) saisit le
contenu traité et les travaux donnés ; l'enseignant ajoute un compte rendu (déroulement, difficultés).
La coordination vise le cahier. Le cahier d'un cours (toutes ses séances) se télécharge en PDF
(modèle « Cahier de texte »). Un enseignant qui n'a pas rempli le cahier d'une séance passée est
relancé après le délai des réglages.

Feuilles de présence : liste des étudiants d'une séance, d'un cours ou d'une classe, avec une colonne
de signature (modèles « Feuille de présence (cours) » et « Feuille de présence (CC) », éditables).
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate, now_datetime, nowdate

from udshed.notifications import emettre
from udshed.modules import si_module

ROLES_SAISIE = {"System Manager", "Coordonateur", "Agent de scolarité", "Registration Manager", "Doyen", "Vice-Doyen",
				"Planning Manager"}
ROLES_VISA = {"System Manager", "Coordonateur", "Agent de scolarité", "Registration Manager", "Doyen", "Vice-Doyen"}
TYPES_EVALUATION = ("Controlle Continue (CC)", "Examen de session normal", "Examen de rattrapage")


def _peut_saisir(teaching_unit, user=None):
	from udshed.notifications.attentes import enseignants_du_cours

	user = user or frappe.session.user
	if user == "Administrator" or set(frappe.get_roles(user)) & ROLES_SAISIE:
		return True
	return user in enseignants_du_cours(teaching_unit)


def _seance(planning_item):
	item = frappe.db.get_value("Planning Item", planning_item,
							   ["name", "cours", "type", "date", "period", "salle", "batiment", "status", "academic_year",
								"cahier_contenu", "cahier_travaux", "compte_rendu", "cahier_rempli_par", "cahier_rempli_le",
								"cahier_vise_par", "cahier_vise_le"], as_dict=True)
	if not item:
		frappe.throw(_("Séance introuvable."))
	return item


def _horaire(period):
	if not period:
		return ""
	p = frappe.db.get_value("Planning Period", period, ["libelle", "heure_de_debut", "heure_de_fin"], as_dict=True) or {}
	hh = lambda t: str(t or "")[:5]  # noqa: E731
	return " ".join(x for x in [p.get("libelle"), f"{hh(p.get('heure_de_debut'))} - {hh(p.get('heure_de_fin'))}"] if x)


@frappe.whitelist()
def seance(planning_item):
	item = _seance(planning_item)
	if not _peut_saisir(item.cours):
		frappe.throw(_("Seul un enseignant du cours, la coordination ou le décanat a accès à ce cahier."), frappe.PermissionError)
	return {**item, "intitule": frappe.db.get_value("Teaching Unit", item.cours, "intitule_cours"),
			"horaire": _horaire(item.period),
			"rempli_par_nom": frappe.utils.get_fullname(item.cahier_rempli_par) if item.cahier_rempli_par else "",
			"vise_par_nom": frappe.utils.get_fullname(item.cahier_vise_par) if item.cahier_vise_par else "",
			"peut_viser": bool(set(frappe.get_roles()) & ROLES_VISA) or frappe.session.user == "Administrator"}


@frappe.whitelist(methods=["POST"])
def enregistrer(planning_item, contenu=None, travaux=None, compte_rendu=None):
	item = _seance(planning_item)
	if not _peut_saisir(item.cours):
		frappe.throw(_("Seul un enseignant du cours, la coordination ou le décanat remplit ce cahier."), frappe.PermissionError)
	if item.status == "Annulée":
		frappe.throw(_("Cette séance est annulée."))
	if getdate(item.date) > getdate(add_days(nowdate(), 1)):
		frappe.throw(_("Le cahier de texte se remplit le jour de la séance ou après."))
	if not (contenu or "").strip():
		frappe.throw(_("Décrivez le contenu de la séance."))
	# Écriture directe : un cahier ne doit pas relancer les contrôles et notifications du planning.
	frappe.db.set_value("Planning Item", planning_item, {
		"cahier_contenu": contenu.strip(), "cahier_travaux": (travaux or "").strip(),
		"compte_rendu": (compte_rendu or "").strip(), "cahier_rempli_par": frappe.session.user,
		"cahier_rempli_le": now_datetime(), "cahier_vise_par": None, "cahier_vise_le": None})
	return seance(planning_item)


@frappe.whitelist()
def viser(planning_item):
	item = _seance(planning_item)
	if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & ROLES_VISA):
		frappe.throw(_("Le visa est donné par la coordination ou le décanat."), frappe.PermissionError)
	if not item.cahier_contenu:
		frappe.throw(_("Le cahier de cette séance n'est pas rempli."))
	frappe.db.set_value("Planning Item", planning_item, {"cahier_vise_par": frappe.session.user,
														 "cahier_vise_le": now_datetime()})
	return True


def lignes_cahier(teaching_unit, debut=None, fin=None):
	filtres = {"cours": teaching_unit, "status": ["!=", "Annulée"]}
	if debut and fin:
		filtres["date"] = ["between", [f"{getdate(debut)} 00:00:00", f"{getdate(fin)} 23:59:59"]]
	enseignants = ", ".join(frappe.get_all("Course Teacher Item", filters={"parent": teaching_unit}, pluck="enseignant",
										   distinct=True))
	res = []
	for i, s in enumerate(frappe.get_all("Planning Item", filters=filtres,
										  fields=["name", "date", "period", "type", "cahier_contenu", "cahier_travaux",
												  "compte_rendu", "cahier_rempli_par", "cahier_vise_par"],
										  order_by="date asc")):
		res.append({"num": i + 1, "date": frappe.utils.format_date(s.date), "horaire": _horaire(s.period),
					"type": s.type or "", "contenu": s.cahier_contenu or "", "travaux": s.cahier_travaux or "",
					"compte_rendu": s.compte_rendu or "",
					"enseignant": frappe.utils.get_fullname(s.cahier_rempli_par) if s.cahier_rempli_par else enseignants,
					"visa": _("Visé") if s.cahier_vise_par else ""})
	return res


@frappe.whitelist()
def telecharger(teaching_unit, debut=None, fin=None):
	from udshed.utils import documents

	if not _peut_saisir(teaching_unit):
		frappe.throw(_("Accès refusé."), frappe.PermissionError)
	tu = frappe.db.get_value("Teaching Unit", teaching_unit, ["intitule_cours", "course", "academic_year", "semestre"],
							 as_dict=True)
	classe = frappe.db.get_value("Course Field of study level item", {"parent": teaching_unit}, ["filiere", "niveau"],
								 as_dict=True) or {}
	lignes = lignes_cahier(teaching_unit, debut, fin)
	ctx = {
		"classe": documents.libelle_classe(classe.get("filiere"),
										   frappe.db.get_value("Field of study Level", classe.get("niveau"), "level")),
		"annee": tu.academic_year, "semestre": tu.semestre or "",
		"matiere": frappe._dict(intitule=tu.intitule_cours, code=tu.course),
		"enseignants": ", ".join(sorted({l["enseignant"] for l in lignes if l["enseignant"]})),
		"periode": _("du {0} au {1}").format(frappe.utils.format_date(debut), frappe.utils.format_date(fin)) if debut and fin else "",
		"stats": frappe._dict(seances=len(lignes), remplies=sum(1 for l in lignes if l["contenu"]),
							  visees=sum(1 for l in lignes if l["visa"])),
		"tableaux": {"seances": {"colonnes": documents.TYPES["Cahier de texte"]["tableaux"]["seances"][1], "lignes": lignes}},
	}
	documents.imprimer("Cahier de texte", ctx, f"Cahier-de-texte-{tu.course}.pdf")


@si_module("planning")
def rappeler_cahiers(jour=None):
	"""Relance l'enseignant d'une séance passée dont le cahier n'est pas rempli (délai des réglages)."""
	from udshed.notifications.attentes import enseignants_du_cours

	delai = cint(frappe.db.get_single_value("Udshed Setting", "rappel_cahier_texte_jours"))
	if not delai:
		return 0
	jour = getdate(jour or nowdate())
	limite = add_days(jour, -delai)
	n = 0
	for s in frappe.get_all("Planning Item", filters={
			"date": ["between", [f"{add_days(limite, -7)} 00:00:00", f"{limite} 23:59:59"]], "status": ["!=", "Annulée"],
			"type": ["not like", "%TPE%"], "cahier_contenu": ["is", "not set"]}, fields=["name", "cours", "date"]):
		intitule = frappe.db.get_value("Teaching Unit", s.cours, "intitule_cours") or s.cours
		n += emettre("cahier_texte_manquant", enseignants_du_cours(s.cours),
					 _("Cahier de texte à remplir : {0} du {1}").format(intitule, frappe.utils.format_date(s.date)),
					 _("Renseignez le contenu de la séance depuis « Appel et cahier de texte »."),
					 lien="/app/appel-en-seance", reference=("Planning Item", s.name), cle=s.name)
	return n


# ---------------------------------------------------------------------- #
#  Feuilles de présence
# ---------------------------------------------------------------------- #
def _etudiants(students):
	lignes = []
	for s in students:
		e = frappe.db.get_value("Student", s, ["matricule", "nom", "prenom"], as_dict=True) or {}
		lignes.append({"matricule": e.get("matricule") or s,
					   "nom": " ".join(x for x in [e.get("nom"), e.get("prenom")] if x) or s})
	lignes.sort(key=lambda l: l["nom"].lower())
	for i, l in enumerate(lignes):
		l["num"] = i + 1
	return lignes


def _feuille(type_doc, classe, matiere, seance, students, annee, semestre=""):
	from udshed.utils import documents

	lignes = _etudiants(students)
	return type_doc, {
		"classe": classe, "annee": annee, "semestre": semestre, "matiere": matiere, "seance": seance,
		"stats": frappe._dict(inscrits=len(lignes)),
		"tableaux": {"etudiants": {"colonnes": documents.TYPES[type_doc]["tableaux"]["etudiants"][1], "lignes": lignes}},
	}


@frappe.whitelist()
def feuille_presence(planning_item=None, teaching_unit=None, filiere=None, niveau=None, type_feuille=None, date=None):
	"""Feuille de présence d'une séance, d'un cours ou d'une classe (filière + niveau)."""
	from udshed.notifications.evenements import etudiants_de_la_classe, etudiants_du_cours
	from udshed.utils import documents
	from udshed.utils.session_academique import annee_session

	item = _seance(planning_item) if planning_item else None
	teaching_unit = teaching_unit or (item.cours if item else None)
	if teaching_unit:
		if not _peut_saisir(teaching_unit):
			frappe.throw(_("Accès refusé."), frappe.PermissionError)
		tu = frappe.db.get_value("Teaching Unit", teaching_unit, ["intitule_cours", "course", "academic_year", "semestre"],
								 as_dict=True)
		c = frappe.db.get_value("Course Field of study level item", {"parent": teaching_unit}, ["filiere", "niveau"],
								as_dict=True) or {}
		filiere, niveau = filiere or c.get("filiere"), niveau or c.get("niveau")
		students, annee, semestre = etudiants_du_cours(teaching_unit), tu.academic_year, tu.semestre or ""
		matiere = frappe._dict(intitule=tu.intitule_cours, code=tu.course)
	else:
		if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & ROLES_SAISIE):
			frappe.throw(_("Accès refusé."), frappe.PermissionError)
		if not (filiere and niveau):
			frappe.throw(_("Choisissez un cours, ou une filière et un niveau."))
		from udshed.utils import perimetre

		perimetre.exiger_filiere(filiere)
		annee, semestre, matiere = annee_session(), "", frappe._dict(intitule="", code="")
		students = etudiants_de_la_classe(annee, filiere, frappe.db.get_value("Field of study Level", niveau, "level") or niveau)
	type_seance = item.type if item else ""
	evaluation = type_feuille == "CC" or (not type_feuille and type_seance in TYPES_EVALUATION)
	type_doc = "Feuille de présence (CC)" if evaluation else "Feuille de présence (cours)"
	salle = ""
	if item and item.salle:
		salle = " — ".join(x for x in [frappe.db.get_value("Building", item.batiment, "batiment") if item.batiment else "",
									   frappe.db.get_value("Room", item.salle, "code") or item.salle] if x)
	seance = frappe._dict(date=frappe.utils.format_date(item.date if item else (date or nowdate())),
						  horaire=_horaire(item.period) if item else "", type=type_seance or (_("Contrôle continu") if evaluation else ""),
						  salle=salle,
						  enseignant=", ".join(frappe.db.get_value("Teacher", t, "full_name") or t for t in frappe.get_all(
							  "Course Teacher Item", filters={"parent": teaching_unit}, pluck="enseignant", distinct=True))
						  if teaching_unit else "")
	classe = documents.libelle_classe(filiere, frappe.db.get_value("Field of study Level", niveau, "level") if niveau else "")
	type_doc, ctx = _feuille(type_doc, classe, matiere, seance, students, annee, semestre)
	nom = "Feuille-presence-{0}.pdf".format((matiere.code or classe.code or "classe").replace(" ", "-"))
	documents.imprimer(type_doc, ctx, nom)
