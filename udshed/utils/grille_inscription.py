# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Matières d'une inscription annuelle — règle UNIQUE pour tous les chemins.

Utilisée par le portail de réinscription (aperçu et enregistrement), la réinscription par la scolarité,
l'import, l'inscription en 1re année, le changement de classe et la propagation d'une matière ajoutée ou
retirée de la grille d'une classe.

1. Dettes (source « dette », cochées et verrouillées) :
   - unités non validées de la classe suivie l'année précédente dans la même filière (redoublant : le niveau
     repris), reportées sur la matière équivalente de l'année (udshed.api.reregistration._dettes_reportees) ;
   - matières des UE non reconnues d'une reconnaissance partielle d'acquis antérieurs.
2. Matières de la classe (source « niveau_actuel ») : cochées par défaut ; l'étudiant peut en décocher au
   portail (limite de crédits par semestre). Redoublant : ses unités validées restent acquises (non reprises),
   les autres sont cochées et verrouillées.

Une inscription sans aucune ligne de matière (ancien format) vaut « toute la classe » : elle n'est jamais
complétée partiellement par la propagation, ce qui la restreindrait.
"""

import frappe
from frappe import _
from frappe.utils import cint

CHAMPS_LIGNE = ("teaching_unit", "intitule", "semestre", "statut", "inscrire", "est_obligatoire", "motif", "credits",
				"source", "verrouille")


def classe_precedente(student, annee):
	"""Classe suivie AVANT `annee` : {filiere, niveau, academic_year} — dernière inscription annuelle, à défaut
	l'Inscription Academique (1re inscription sans inscription annuelle, données reprises)."""
	p = frappe.db.get_value("Academic Reregistration",
							{"student": student, "academic_year": ["<", annee], "statut": "Validée"},
							["filiere", "niveau", "academic_year"], as_dict=True, order_by="academic_year desc")
	if p:
		return p
	matricules = list({student, frappe.db.get_value("Student", student, "matricule") or student})
	return frappe.db.get_value("Inscription Academique",
							   {"matricule": ["in", matricules], "annee_academique": ["<", annee]},
							   ["filiere", "classe as niveau", "annee_academique as academic_year"], as_dict=True,
							   order_by="annee_academique desc")


def est_redoublement(student, annee, filiere, niveau_label, precedente=None):
	p = precedente if precedente is not None else classe_precedente(student, annee)
	return bool(p and p.filiere == filiere and (p.niveau or "").lower() == (niveau_label or "").lower())


def _source_dettes(student, annee, filiere, niveau_label, precedente):
	"""(niveau, année) dont les unités non validées sont reportées, ou (None, None)."""
	from udshed.api.reregistration import _annee_resultats_etudiant
	from udshed.utils.niveaux import niveau_precedent

	if precedente:
		# Classe réellement suivie ; dans une autre filière ses dettes ne s'appliquent pas.
		return (precedente.niveau, precedente.academic_year) if precedente.filiere == filiere else (None, None)
	# Pas d'inscription annuelle antérieure (historique repris par résultats seuls).
	label = niveau_precedent(filiere, niveau_label)
	annee_res = _annee_resultats_etudiant(student, label) if label else None
	return (label, annee_res) if annee_res and annee_res != annee else (None, None)


def ues_de_la_classe(filiere, niveau_label, annee):
	"""Matières de la classe pour l'année : [{name, optionnelle, semestre, intitule_cours}]."""
	from udshed.api.inscription import _resolve_niveau_grid

	niveau = _resolve_niveau_grid(filiere, niveau_label)
	if not niveau:
		return []
	return frappe.db.sql("""
		select distinct tu.name, tu.optionnelle, tu.semestre, tu.intitule_cours from `tabTeaching Unit` tu
		inner join `tabCourse Field of study level item` c on c.parent = tu.name
		where tu.academic_year = %s and c.filiere = %s and c.niveau = %s
		order by tu.semestre, tu.intitule_cours""", (annee, filiere, niveau), as_dict=True)


def ligne_classe(tu, filiere, niveau_label, niveau_name, redoublement, inscrire=1):
	from udshed.api.reregistration import _credit_from_grid

	return {
		"teaching_unit": tu.name, "intitule": tu.intitule_cours or tu.name, "semestre": tu.semestre or "",
		"statut": "Inscrit", "source": "niveau_actuel",
		"inscrire": 1 if redoublement else cint(inscrire),
		"est_obligatoire": 1 if redoublement else (0 if cint(tu.optionnelle) else 1),
		"verrouille": 1 if redoublement else 0,
		"credits": _credit_from_grid(filiere, niveau_name, tu.name) if niveau_name else 0,
		"motif": _("Matière du niveau {0}{1}").format(
			niveau_label, _(" — redoublement : unité non acquise à reprendre") if redoublement else ""),
	}


def calculer(student, filiere, niveau_label, annee, choix=None, semestre=None):
	"""Lignes de matières de l'inscription annuelle.

	`choix` : {teaching_unit: 0/1} cochés/décochés par l'étudiant (matières non verrouillées seulement).
	`semestre` : « Semestre 1 » / « Semestre 2 » pour ne garder que ce semestre (portail).
	Retourne (lignes, dettes_sans_equivalent, redoublement)."""
	from udshed.api.reregistration import _dettes_reportees, _resolve_level_name
	from udshed.utils.acquis import est_acquise, matieres_acquises
	from udshed.utils.acquis_anterieurs import MARQUE_DETTE, dettes_de_reconnaissance

	choix = choix or {}
	precedente = classe_precedente(student, annee)
	redoublement = est_redoublement(student, annee, filiere, niveau_label, precedente)
	lignes, vues, sans_equivalent = [], set(), []

	def ajouter_dette(d, motif):
		if d["teaching_unit"] in vues:
			return
		vues.add(d["teaching_unit"])
		lignes.append({"teaching_unit": d["teaching_unit"], "intitule": d.get("intitule") or d["teaching_unit"],
					   "semestre": d.get("semestre") if d.get("semestre") in ("Semestre 1", "Semestre 2") else "",
					   "statut": "Inscrit", "inscrire": 1, "est_obligatoire": 1, "source": "dette", "verrouille": 1,
					   "motif": motif, "credits": d.get("credits") or 0})

	niveau_dettes, annee_dettes = _source_dettes(student, annee, filiere, niveau_label, precedente)
	niveau_dettes_name = _resolve_level_name(filiere, niveau_dettes) if niveau_dettes else None
	if niveau_dettes_name:
		for d in _dettes_reportees(student, filiere, niveau_dettes, niveau_dettes_name, annee_dettes, annee,
								   sans_equivalent):
			ajouter_dette(d, d["motif"])
	for m in dettes_de_reconnaissance(student, filiere, annee):
		ajouter_dette(m, MARQUE_DETTE.format(m["niveau"]))

	niveau_name = _resolve_level_name(filiere, niveau_label)
	acquises = matieres_acquises(student, sauf_annee=annee) if redoublement else set()
	for tu in ues_de_la_classe(filiere, niveau_label, annee):
		if tu.name in vues or (redoublement and est_acquise(tu.name, acquises)):
			continue
		vues.add(tu.name)
		lignes.append(ligne_classe(tu, filiere, niveau_label, niveau_name, redoublement, choix.get(tu.name, 1)))

	if semestre in ("Semestre 1", "Semestre 2"):
		lignes = [l for l in lignes if l["source"] == "dette" or l["semestre"] == semestre]
	return lignes, sans_equivalent, redoublement


# ---------------------------------------------------------------------- #
#  Propagation : matière ajoutée à / retirée de la grille d'une classe
# ---------------------------------------------------------------------- #
def _classes(doc):
	return {(r.filiere, str(r.niveau)) for r in doc.get("course_levels") or []
			if r.filiere and r.niveau} if doc else set()


def _inscriptions_de_la_classe(filiere, niveau_name, annee):
	label = frappe.db.get_value("Field of study Level", niveau_name, "level")
	if not label:
		return label, []
	return label, frappe.get_all("Academic Reregistration", filters={
		"academic_year": annee, "filiere": filiere, "niveau": label, "statut": "Validée"}, pluck="name")


def _enregistrer(reg):
	reg.flags.ignore_validate = True  # mise à jour administrative : la grille de la classe a changé
	reg.flags.ignore_mandatory = True
	reg.save(ignore_permissions=True)


def propager_grille(doc, method=None):
	"""Teaching Unit enregistrée : ses classes ajoutées reçoivent la matière dans les inscriptions de l'année, ses
	classes retirées la perdent (sauf si une note existe déjà : gardée et signalée)."""
	if frappe.flags.in_migrate or frappe.flags.in_install or not doc.academic_year:
		return
	avant = doc.get_doc_before_save()
	apres, anciennes = _classes(doc), _classes(avant)
	if avant and avant.academic_year != doc.academic_year:
		anciennes = set()  # changement d'année : rien à retirer de l'autre année ici
	ajoutees, retirees = apres - anciennes, anciennes - apres
	if not (ajoutees or retirees):
		return
	from udshed.utils.acquis import est_acquise, matieres_acquises

	tu = frappe._dict(name=doc.name, optionnelle=doc.get("optionnelle"), semestre=doc.semestre,
					  intitule_cours=doc.intitule_cours)
	n_ajout = 0
	for filiere, niveau_name in ajoutees:
		label, regs = _inscriptions_de_la_classe(filiere, niveau_name, doc.academic_year)
		for nom in regs:
			reg = frappe.get_doc("Academic Reregistration", nom)
			lignes = reg.get("cours_inscrits") or []
			if not lignes or any(c.teaching_unit == doc.name for c in lignes):
				continue  # ancien format (toute la classe) ou déjà inscrit
			if reg.semestre in ("Semestre 1", "Semestre 2") and doc.semestre != reg.semestre:
				continue  # inscription limitée à l'autre semestre
			redouble = est_redoublement(reg.student, reg.academic_year, filiere, label)
			if redouble and est_acquise(doc.name, matieres_acquises(reg.student, sauf_annee=reg.academic_year)):
				continue
			reg.append("cours_inscrits", ligne_classe(tu, filiere, label, niveau_name, redouble))
			_enregistrer(reg)
			n_ajout += 1

	gardes = []
	for filiere, niveau_name in retirees:
		label, regs = _inscriptions_de_la_classe(filiere, niveau_name, doc.academic_year)
		for nom in regs:
			reg = frappe.get_doc("Academic Reregistration", nom)
			lignes = [c for c in reg.get("cours_inscrits") or []
					  if c.teaching_unit == doc.name and c.source != "dette"]
			if not lignes:
				continue
			if frappe.db.exists("Session Examen Note", {"student": reg.student, "teaching_unit": doc.name}):
				gardes.append(frappe.db.get_value("Student", reg.student, "matricule") or reg.student)
				continue
			reg.set("cours_inscrits", [c for c in reg.cours_inscrits if c not in lignes])
			_enregistrer(reg)

	if n_ajout:
		frappe.msgprint(_("Matière ajoutée aux inscriptions de {0} étudiant(s) de la classe.").format(n_ajout),
						indicator="blue", alert=True)
	if gardes:
		frappe.msgprint(_("Matière retirée de la classe, mais gardée pour {0} étudiant(s) qui ont déjà une note : "
						  "{1}.").format(len(gardes), ", ".join(gardes)), indicator="orange")


# ---------------------------------------------------------------------- #
#  Mise en conformité des inscriptions existantes (patch, commande)
# ---------------------------------------------------------------------- #
def completer_inscription(reg):
	"""Ajoute à une inscription existante ce que la règle prévoit et qui manque (dettes, matières de la classe).
	Ne retire jamais rien. Retourne le nombre de lignes ajoutées."""
	if not reg.get("cours_inscrits") or not (reg.filiere and reg.niveau):
		return 0
	lignes, _sans, _r = calculer(reg.student, reg.filiere, reg.niveau, reg.academic_year,
								 semestre=reg.semestre if reg.semestre != "Les deux" else None)
	# Une matière déjà présente (même décochée par l'étudiant) n'est pas touchée.
	presentes = {c.teaching_unit for c in reg.cours_inscrits}
	manquantes = [l for l in lignes if l["teaching_unit"] not in presentes]
	for l in manquantes:
		reg.append("cours_inscrits", l)
	if manquantes:
		_enregistrer(reg)
	return len(manquantes)


def completer_inscriptions(annee=None):
	"""Toutes les inscriptions validées (d'une année) : lignes manquantes ajoutées. {inscriptions, lignes}."""
	filtres = {"statut": "Validée"}
	if annee:
		filtres["academic_year"] = annee
	bilan = {"inscriptions": 0, "lignes": 0}
	for nom in frappe.get_all("Academic Reregistration", filters=filtres, pluck="name"):
		n = completer_inscription(frappe.get_doc("Academic Reregistration", nom))
		if n:
			bilan["inscriptions"] += 1
			bilan["lignes"] += n
	return bilan
