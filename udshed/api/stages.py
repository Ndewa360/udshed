# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Écran « Stages de la classe » (responsable des stages ; planning si le réglage le permet).

classes()                                   classes gérées par l'utilisateur
tableau(annee, filiere, niveau)             période, étudiants, entreprise, convention, demandes de fiches
affecter(annee, student, entreprise, …)     crée / met à jour le stage de l'étudiant pour l'année
generer_fiches(annee, filiere, niveau, type_acte, students, demandeurs)   PDF unique à imprimer
declarer_pretes(annee, filiere, niveau, type_acte, students)              fiches signées : demandeurs prévenus
"""

import io
import json

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from udshed.utils import actes as moteur
from udshed.utils import stages


def _liste(valeur):
	if isinstance(valeur, str):
		valeur = json.loads(valeur) if valeur.strip().startswith("[") else [v for v in valeur.split(",") if v]
	return [v for v in (valeur or []) if v]


@frappe.whitelist()
def classes():
	return stages.classes_gerees()


@frappe.whitelist()
def tableau(academic_year, filiere, niveau):
	stages.exiger_gestion(filiere, niveau)
	periode = frappe.db.get_value("Periode Stage", {"academic_year": academic_year, "filiere": filiere, "niveau": niveau},
								  ["name", "libelle", "date_debut", "date_fin"], as_dict=True)
	etudiants = []
	for student in stages.etudiants_classe(academic_year, filiere, niveau):
		s = frappe.db.get_value("Student", student, ["name", "matricule", "nom", "prenom"], as_dict=True)
		if not s:
			continue
		st = frappe.db.get_value("Stage Etudiant", {"student": student, "academic_year": academic_year},
								 ["name", "statut", "sujet", "entreprise_partenaire", "entreprise", "convention_stage",
								  "date_debut", "date_fin", "encadrant_professionnel"], as_dict=True,
								 order_by="creation desc")
		demandes = {}
		for t in stages.TYPES_FICHES:
			a = frappe.db.get_value("Acte Academique", {"student": student, "type_acte": t,
														 "academic_year": academic_year},
									["name", "statut", "demande_par"], as_dict=True, order_by="creation desc")
			if a:
				demandes[t] = {"name": a.name, "statut": a.statut,
							   "par_etudiant": a.demande_par == frappe.db.get_value("Student", student, "utilisateur")}
		convention_ok = bool(st and st.convention_stage and frappe.db.get_value(
			"Convention Stage", st.convention_stage, "statut") == "Signée")
		etudiants.append({**s, "stage": st, "convention_ok": convention_ok, "demandes": demandes})
	modeles = {t: moteur.modele_par_defaut(t) for t in stages.TYPES_FICHES}
	entreprises = frappe.get_all("Entreprise Partenaire", filters={"actif": 1}, fields=["name", "ville"],
								 order_by="name asc")
	return {"periode": periode, "etudiants": etudiants, "modeles": modeles, "entreprises": entreprises}


@frappe.whitelist(methods=["POST"])
def affecter(academic_year, student, entreprise=None, sujet=None, tuteur=None, tuteur_telephone=None,
			 type_travail="Stage", date_debut=None, date_fin=None):
	"""Indique dans quelle entreprise l'étudiant fait son stage cette année (crée le stage au besoin)."""
	filiere, niveau = _classe(student)
	stages.exiger_gestion(filiere, niveau)
	nom = frappe.db.get_value("Stage Etudiant", {"student": student, "academic_year": academic_year}, "name",
							  order_by="creation desc")
	doc = frappe.get_doc("Stage Etudiant", nom) if nom else frappe.new_doc("Stage Etudiant")
	if not nom:
		doc.update({"student": student, "academic_year": academic_year, "filiere": filiere, "niveau": niveau,
					"type_travail": type_travail or "Stage", "statut": "En cours"})
	doc.update({k: v for k, v in {"entreprise_partenaire": entreprise, "sujet": sujet, "encadrant_professionnel": tuteur,
								  "tuteur_telephone": tuteur_telephone, "date_debut": date_debut,
								  "date_fin": date_fin}.items() if v})
	if not doc.sujet:
		doc.sujet = _("Stage en entreprise")
	if entreprise and doc.convention_stage and frappe.db.get_value(
			"Convention Stage", doc.convention_stage, "entreprise") != entreprise:
		doc.convention_stage = None
	doc.save(ignore_permissions=True)
	alerte = None
	if entreprise and not doc.convention_stage:
		alerte = _("Aucune convention signée et en vigueur avec {0} : enregistrez-la dans « Conventions de stage ».").format(
			entreprise)
	return {"name": doc.name, "convention": doc.convention_stage, "alerte": alerte}


def _classe(student):
	s = frappe.db.get_value("Student", student, ["filiere", "niveau_actuel"], as_dict=True) or {}
	return s.get("filiere"), stages.niveau_de(s.get("filiere"), s.get("niveau_actuel"))


def _acte_pour(student, modele, academic_year):
	"""Acte de l'année à imprimer : la demande en cours de l'étudiant, sinon une nouvelle fiche numérotée."""
	from udshed.api.actes import _nouveau_code

	nom = frappe.db.get_value("Acte Academique", {"student": student, "modele": modele.name, "academic_year": academic_year,
												  "statut": ["in", ["Demandé", "Prêt à retirer"]]}, "name",
							  order_by="creation desc")
	if nom:
		return frappe.get_doc("Acte Academique", nom)
	acte = frappe.get_doc({
		"doctype": "Acte Academique", "student": student, "modele": modele.name, "academic_year": academic_year,
		"statut": "Demandé", "demande_par": frappe.session.user, "demande_le": now_datetime(),
		"motif_demande": _("Fiche préparée par le responsable des stages pour la classe."),
		"code_verification": _nouveau_code(),
	})
	acte.insert(ignore_permissions=True)
	return acte


@frappe.whitelist()
def generer_fiches(academic_year, filiere, niveau, type_acte, students=None, demandeurs=0):
	"""Un seul PDF avec la fiche de chaque étudiant choisi (ou des seuls demandeurs), à imprimer et signer."""
	from pypdf import PdfReader, PdfWriter

	stages.exiger_gestion(filiere, niveau)
	if type_acte not in stages.TYPES_FICHES:
		frappe.throw(_("Type de fiche inconnu."))
	nom_modele = moteur.modele_par_defaut(type_acte)
	if not nom_modele:
		frappe.throw(_("Aucun modèle actif pour « {0} » (Configuration › Modèles de documents).").format(type_acte))
	modele = frappe.get_doc("Modele Acte", nom_modele)
	classe = set(stages.etudiants_classe(academic_year, filiere, niveau))
	choisis = [s for s in _liste(students) if s in classe] or sorted(classe)
	if cint(demandeurs):
		choisis = [s for s in choisis if frappe.db.exists("Acte Academique", {
			"student": s, "type_acte": type_acte, "academic_year": academic_year, "statut": "Demandé",
			"demande_par": frappe.db.get_value("Student", s, "utilisateur")})]
	if not choisis:
		frappe.throw(_("Aucun étudiant à imprimer."))
	sortie = PdfWriter()
	for student in choisis:
		acte = _acte_pour(student, modele, academic_year)
		for page in PdfReader(io.BytesIO(moteur.pdf(modele, student, acte))).pages:
			sortie.add_page(page)
	tampon = io.BytesIO()
	sortie.write(tampon)
	frappe.db.commit()
	frappe.response["filename"] = f"{type_acte}-{filiere}-{stages.libelle_niveau(niveau)}.pdf".replace(" ", "_")
	frappe.response["filecontent"] = tampon.getvalue()
	frappe.response["type"] = "download"
	frappe.response["content_type"] = "application/pdf"


@frappe.whitelist(methods=["POST"])
def declarer_pretes(academic_year, filiere, niveau, type_acte, students=None):
	"""Fiches imprimées et signées : prêtes à retirer. Les étudiants qui les avaient demandées sont prévenus."""
	from udshed.api.actes import _figer, _notifier_etudiant

	stages.exiger_gestion(filiere, niveau)
	classe = set(stages.etudiants_classe(academic_year, filiere, niveau))
	choisis = [s for s in _liste(students) if s in classe] or sorted(classe)
	n = prevenus = 0
	for nom in frappe.get_all("Acte Academique", filters={"student": ["in", choisis or ["∅"]], "type_acte": type_acte,
														  "academic_year": academic_year, "statut": "Demandé"},
							  pluck="name"):
		doc = frappe.get_doc("Acte Academique", nom)
		doc.db_set({"statut": "Prêt à retirer", "traite_par": frappe.session.user, "traite_le": now_datetime()})
		doc.reload()
		doc.db_set("donnees", _figer(doc))
		n += 1
		if doc.demande_par == frappe.db.get_value("Student", doc.student, "utilisateur"):
			_notifier_etudiant(doc, _("Votre {0} est signée : vous pouvez la retirer auprès du responsable des stages.")
							   .format(type_acte.lower()))
			prevenus += 1
	return {"pretes": n, "prevenus": prevenus}
